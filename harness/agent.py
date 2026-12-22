"""Harbor entry point. Each trial owns its client, tool state and logs."""

import asyncio
import os
import time
from email.utils import parsedate_to_datetime

from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2
from openai import APIConnectionError, APIStatusError

from . import VERSION
from .context import History, model_messages, route
from .gateway import client_for, redact
from .tools import Tools
from .trajectory import Trace


class IncompleteTrial(RuntimeError):
    """The loop stopped before a successful finish."""


def rate_limit_delay(headers, attempt):
    """Honor Retry-After and space out requests when the gateway omits it."""
    value = headers.get("retry-after", "")
    try:
        delay = float(value)
    except ValueError:
        try:
            delay = parsedate_to_datetime(value).timestamp() - time.time()
        except (TypeError, ValueError, OSError, OverflowError):
            delay = 0
    return max(1, delay) if delay > 0 else 15 * 3**attempt


def pick(models, step, errors, mode, chars):
    available = {m.split("/")[-1]: m for m in models}
    if errors >= 2 or (step == 0 and mode in ("web", "files") and chars >= 1200):
        return available.get("v-pro", models[0]), True
    if mode in ("x11", "http_gui", "files") or errors or step > 1:
        return available.get("v-pro", models[0]), False
    return available.get("v-swift", models[0]), False


async def completion(client, models, history, tools, trace, deadline, step, failures):
    model, think = pick(models, step, failures, history.mode, len(history.instruction))
    for attempt in range(3):
        delay = 2**attempt
        remaining = deadline - time.monotonic()
        if remaining < 12:
            return None
        limit = min(85 if think else 60, remaining - 6)
        opts = {}
        if think and model.endswith("/v-pro"):
            opts["reasoning_effort"] = "medium"
        try:
            async with asyncio.timeout(limit + 1):
                res = await client.chat.completions.create(
                    model=model,
                    messages=model_messages(history.messages(remaining, trace.stats["tokens"])),
                    tools=tools.schemas,
                    tool_choice="required",
                    parallel_tool_calls=False,
                    temperature=1 if think else 0.25,
                    top_p=0.95 if think else 0.8,
                    max_tokens=8192 if think else 6000,
                    stream=False,
                    timeout=limit,
                    **opts,
                )
            trace.record(res, model)
            return res.choices[0]
        except APIStatusError as e:
            message = str(e).lower()
            if attempt == 2:
                raise
            if e.status_code == 400 and any(
                s in message for s in ("context", "ngữ cảnh", "too long")
            ):
                history.compact = True
                think = False
                model = next((m for m in models if m.endswith("/v-flash")), models[0])
            else:
                transient = e.status_code in (429, 500, 502, 503, 504)
                quota = e.status_code == 429 and any(
                    s in message for s in ("quota", "hạn mức", "insufficient")
                )
                invalid = e.status_code == 500 and any(
                    s in message for s in ("parameter", "invalid_request")
                )
                if not transient or quota or invalid:
                    raise
                if e.status_code == 429:
                    delay = rate_limit_delay(e.response.headers, attempt)
            if deadline - time.monotonic() < 12 + delay:
                raise
        except (TimeoutError, APIConnectionError):
            if attempt == 2 or deadline - time.monotonic() < 12 + delay:
                raise
        trace.stats["retries"] += 1
        await asyncio.sleep(delay)
    return None


async def solve(client, models, instruction, environment, trace, deadline):
    history = History(instruction, route(instruction))
    tools = Tools(environment, history)
    gui = history.mode in ("http_gui", "x11")
    trace.stats.update(mode=history.mode, state="active")
    failures = 0
    for step in range(65 if gui else 48):
        if trace.stats["tokens"] >= 550000:
            return "token_limit"
        if trace.stats["tokens"] >= 350000 or deadline - time.monotonic() < 85:
            history.compact = True
        if failures >= 5:
            return "stalled"
        choice = await completion(
            client, models, history, tools, trace, deadline, step, failures
        )
        if choice is None or deadline - time.monotonic() < 5:
            return "deadline"
        msg = choice.message
        calls = msg.tool_calls or []
        if (
            choice.finish_reason == "length"
            or not calls
            or any(not c.id or not c.function.name for c in calls)
            or len({c.id for c in calls}) != len(calls)
        ):
            failures += 1
            history.groups.append(
                [
                    {
                        "role": "user",
                        "content": "Lượt vừa rồi bị cắt hoặc thiếu công cụ. Chia nhỏ thao tác và gọi một công cụ.",
                    }
                ]
            )
            continue
        group = [
            {
                "role": "assistant",
                "content": redact(msg.content, trace.key) if msg.content else None,
                "tool_calls": [
                    {
                        "id": c.id,
                        "type": "function",
                        "function": {
                            "name": c.function.name,
                            "arguments": redact(c.function.arguments, trace.key),
                        },
                    }
                    for c in calls
                ],
            }
        ]
        for call in calls:
            name = call.function.name
            if trace.key and trace.key in call.function.arguments:
                result, ok = "Không được đưa thông tin xác thực vào công cụ.", False
            elif len(calls) > 1:
                result, ok = (
                    "Chỉ được gọi một công cụ. Chưa thực thi thao tác nào.",
                    False,
                )
            else:
                result, ok = await tools.run(
                    name, call.function.arguments, deadline - time.monotonic()
                )
            if isinstance(result, str):
                result = redact(result, trace.key)
            group.append({"role": "tool", "tool_call_id": call.id, "content": result})
            if not ok:
                trace.stats["tool_errors"] += 1
            if name == "finish" and not ok:
                trace.stats["finish_rejections"] += 1
            trace.observe(call.id, "ok" if ok else "rejected")
            if name == "finish" and ok:
                return "finished"
        failures = 0 if ok else failures + 1
        history.groups.append(group)
    return "step_limit"


class BaselineAgent(BaseAgent):
    MODEL_CONNECTION = Terminus2.MODEL_CONNECTION
    capabilities = AgentCapabilities(base_url=True)

    @staticmethod
    def name():
        return "qtech"

    def version(self):
        return VERSION

    async def setup(self, environment):
        pass

    async def run(self, instruction, environment, context):
        connection = self.model_connection
        models = [
            s.strip() for s in os.environ["VNPTAI_MODELS"].split(",") if s.strip()
        ]
        if not models:
            raise ValueError("VNPTAI_MODELS trống")
        trace = Trace(self.logs_dir, context, instruction, connection.api_key)
        deadline = time.monotonic() + 550
        try:
            async with client_for(
                connection.resolved_base_url, models, connection.api_key
            ) as client:
                trace.stats["state"] = await solve(
                    client, models, instruction, environment, trace, deadline
                )
        except asyncio.CancelledError:
            trace.stats["state"] = "cancelled"
            raise
        except Exception as exc:
            if connection.api_key and connection.api_key in str(exc):
                exc.args = ("Chi tiết lỗi chứa dữ liệu xác thực đã được ẩn.",)
                if isinstance(exc, APIStatusError):
                    exc.message = exc.args[0]
            trace.stats.update(state="error", exception=type(exc).__name__)
            raise exc from None
        finally:
            trace.flush()
        if trace.stats["state"] != "finished":
            raise IncompleteTrial(trace.stats["state"])
