"""Harbor entry point. Each trial owns its client, tool state and logs."""

import asyncio
import hashlib
import json
import os
import random
import time
from email.utils import parsedate_to_datetime

from harbor.agents.base import AgentCapabilities, BaseAgent
from harbor.agents.terminus_2.terminus_2 import Terminus2
from openai import APIConnectionError, APIError, APIStatusError

from . import VERSION
from .context import TOKEN_LIMIT, History, model_messages, route
from .gateway import client_for, redact
from .review import CRITIC_SYSTEM, VERDICT_SCHEMA, critic_model, parse_verdict
from .tools import Tools, bounded
from .trajectory import Trace
from .workspace import input_roots


class IncompleteTrial(RuntimeError):
    """The loop stopped before a successful finish."""


CRITIC_MIN_REMAINING = 70
CRITIC_REPAIR_RESERVE = 55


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
    return (
        max(1, delay)
        if delay > 0
        else min(45, 15 * 3**attempt) + random.uniform(0.5, 3.5)
    )


def fallback_model(models, current):
    for name in ("/v-swift", "/v-flash"):
        for model in models:
            if model.endswith(name) and model != current:
                return model
    return ""


def web_get(name, arguments):
    if name != "web":
        return False
    try:
        return json.loads(arguments).get("method", "GET") == "GET"
    except (TypeError, ValueError):
        return False


def recent_image(history):
    groups = history.groups[-(6 if history.compact else 12) :]
    return any(isinstance(m.get("content"), list) for g in groups for m in g)


def pick(models, step, errors, mode, chars):
    available = {m.split("/")[-1]: m for m in models}
    if errors >= 2 or (
        step == 0 and (mode in ("web", "http_gui", "x11") or chars >= 1200)
    ):
        return available.get("v-pro", models[0]), True
    return available.get("v-pro", available.get("v-swift", models[0])), False


async def completion(client, models, history, tools, trace, deadline, step, failures):
    model, think = pick(models, step, failures, history.mode, len(history.instruction))
    if history.fallback and not recent_image(history):
        model = history.fallback
        think = False
    if history.replan and model.endswith("/v-pro"):
        think = True
    for attempt in range(5):
        delay = 2**attempt
        remaining = deadline - time.monotonic()
        if remaining < 12:
            return None
        if remaining < 90 or history.limit - step <= 4:
            think = False
        limit = min(85 if think else 60, remaining - 6)
        opts = {}
        if think and model.endswith("/v-pro"):
            opts["reasoning_effort"] = "medium"
        try:
            async with asyncio.timeout(limit + 1):
                res = await client.chat.completions.create(
                    model=model,
                    messages=model_messages(
                        history.messages(remaining, trace.stats["tokens"])
                    ),
                    tools=tools.schemas,
                    tool_choice="required",
                    parallel_tool_calls=False,
                    temperature=1 if think else 0.15,
                    top_p=0.95 if think else 0.8,
                    max_tokens=8192 if think else 6000,
                    stream=False,
                    timeout=limit,
                    **opts,
                )
            trace.record(res, model)
            return res.choices[0]
        except APIStatusError as e:
            reason = f"http_{e.status_code}"
            message = str(e).lower()
            if attempt >= 4:
                if deadline - time.monotonic() < 13:
                    return None
                raise
            if e.status_code == 400 and any(
                s in message for s in ("context", "ngữ cảnh", "too long")
            ):
                history.compact = True
                think = False
                # Keep the vision model for image turns.
                if history.mode in ("web", "files") and not any(
                    isinstance(m.get("content"), list)
                    for g in history.groups
                    for m in g
                ):
                    model = next((m for m in models if m.endswith("/v-flash")), model)
            else:
                transient = e.status_code in (429, 500, 502, 503, 504)
                quota = e.status_code == 429 and any(
                    s in message for s in ("quota", "hạn mức", "insufficient")
                )
                invalid = e.status_code == 500 and any(
                    s in message for s in ("parameter", "invalid_request")
                )
                if not transient or quota or invalid:
                    if deadline - time.monotonic() < 13:
                        return None
                    raise
                if e.status_code == 429:
                    alt = ""
                    if (
                        history.mode == "web"
                        and not history.fallback
                        and remaining < 300
                        and getattr(tools, "write_attempts", 0) > 0
                        and not recent_image(history)
                    ):
                        alt = fallback_model(models, model)
                    if alt:
                        history.fallback = alt
                        model = alt
                        think = False
                        delay = 1
                        trace.stats["fallbacks"] = trace.stats.get("fallbacks", 0) + 1
                    else:
                        delay = rate_limit_delay(e.response.headers, attempt)
                        if attempt and trace.stats["tokens"] > 65000:
                            history.compact = True
                else:
                    think = False
                    if attempt and trace.stats["tokens"] > 65000:
                        history.compact = True
            if deadline - time.monotonic() < 12 + delay:
                return None
        except (TimeoutError, APIConnectionError) as e:
            reason = type(e).__name__
            if deadline - time.monotonic() < 12 + delay:
                return None
            if attempt >= 2:
                raise
        trace.stats["retries"] += 1
        counts = trace.stats.setdefault("retry_reasons", {})
        counts[reason] = counts.get(reason, 0) + 1
        trace.stats["retry_wait_seconds"] = round(
            trace.stats.get("retry_wait_seconds", 0) + delay, 3
        )
        await asyncio.sleep(delay)
    return None


def review_state(history, tools, summary):
    page = getattr(tools, "last_page", "") or ""
    image = getattr(tools, "latest_image", None)
    image_url = image[0]["image_url"]["url"] if image else ""
    if history.mode != "web":
        page = ""
    if history.mode not in ("x11", "http_gui"):
        image_url = ""
    return hashlib.sha256(f"{summary}\x00{page}\x00{image_url}".encode()).hexdigest()


async def review_finish(client, models, history, tools, trace, deadline):
    """Fresh-context critic for a structurally valid finish; fail-open."""
    remaining = deadline - time.monotonic()
    if remaining < CRITIC_MIN_REMAINING:
        return None
    capped = trace.stats.get("critic_rounds", 0) >= 2
    last_rejection = getattr(tools, "last_critic_rejection", None)
    if capped and last_rejection is None:
        return None
    budget = int(remaining - CRITIC_REPAIR_RESERVE - 1)
    if budget < 4:
        return None
    try:
        summary = await tools.summarize(max(2, min(8, budget - 2)))
    except (OSError, RuntimeError, StopIteration, TypeError, ValueError):
        summary = ""
    state = review_state(history, tools, summary)
    if capped and last_rejection is not None and state == last_rejection.get("state"):
        return {
            "ok": False,
            "problems": list(last_rejection.get("problems") or []),
            "evidence": last_rejection.get("evidence") or "",
        }
    remaining = deadline - time.monotonic()
    parts = [
        redact(history.instruction, trace.key),
        "\nTrạng thái công cụ:\n" + redact(tools.status(), trace.key),
        "\nTóm tắt đầu ra thực tế (tất định):\n" + redact(summary, trace.key),
    ]
    if history.mode == "web" and tools.last_page:
        parts.append("\nTrang GET gần nhất:\n" + redact(tools.last_page, trace.key))
    if tools.evidence:
        parts.append(
            "\nBằng chứng người làm bài khai báo (chỉ là lời khai):\n"
            + redact(tools.evidence, trace.key)
        )
    text = "\n".join(parts).strip()
    image = tools.latest_image if history.mode in ("x11", "http_gui") else None
    content = [{"type": "text", "text": text}, *image[:1]] if image else text
    messages = [
        {"role": "system", "content": CRITIC_SYSTEM},
        {"role": "user", "content": content},
    ]
    model = critic_model(models, bool(image))
    limit = min(30, int(remaining - CRITIC_REPAIR_RESERVE - 1))
    if limit < 2:
        return None
    trace.stats["critic_rounds"] += 1
    try:
        async with asyncio.timeout(limit + 1):
            res = await client.chat.completions.create(
                model=model,
                messages=messages,
                tools=[VERDICT_SCHEMA],
                tool_choice="required",
                parallel_tool_calls=False,
                temperature=0,
                top_p=0.8,
                max_tokens=1400,
                stream=False,
                timeout=limit,
            )
        trace.record(res, model, kind="critic")
        trace.stats["critic_calls"] += 1
        choice = res.choices[0] if getattr(res, "choices", None) else None
        verdict = parse_verdict(choice)
    except (
        APIError,
        AttributeError,
        OSError,
        RuntimeError,
        StopIteration,
        TimeoutError,
        TypeError,
        ValueError,
    ):
        trace.stats["critic_errors"] += 1
        return None
    if verdict is None:
        trace.stats["critic_errors"] += 1
        return None
    if verdict["ok"]:
        tools.last_critic_rejection = None
    else:
        tools.last_critic_rejection = {
            "state": state,
            "problems": verdict["problems"],
            "evidence": verdict["evidence"],
        }
    return verdict


async def solve(client, models, instruction, environment, trace, deadline):
    history = History(instruction, route(instruction))
    tools = Tools(environment, history)
    trace.stats.update(
        mode=history.mode,
        state="active",
        step_limit=history.limit,
        repeats=0,
        checks=0,
        tool_calls={},
    )
    if input_roots(instruction):
        history.reference = await references(tools, deadline, trace.key)
    trace.stats["survey_chars"] = len(history.reference)
    failures = 0
    check_due = True
    for step in range(history.limit):
        if trace.stats["tokens"] >= TOKEN_LIMIT:
            return "token_limit"
        remaining = deadline - time.monotonic()
        if trace.stats["tokens"] >= 300000 or remaining < 100:
            history.compact = True
        if trace.stats.get("retry_wait_seconds", 0) >= 10:
            history.status += (
                f"\nĐã mất {int(trace.stats['retry_wait_seconds'])} giây chờ giới hạn API. "
                "Gom work và in gọn, không đọc lại tệp/trang đã có; bắt đầu ghi ngay khi đủ dữ liệu."
            )
        if history.fallback and not recent_image(history):
            history.status += (
                "\nĐang dùng mô hình dự phòng để hoàn tất: chỉ xử lý phần còn thiếu, "
                "kiểm tra ngắn và gọi finish; không đọc lại dữ liệu hay tính lại từ đầu; "
                "không mở PDF bằng open(), dùng dữ liệu/note đã lưu."
            )
        if failures >= 7:
            return "stalled"
        history.status = redact(tools.status(), trace.key)
        if history.mode == "web" and step in (12, 24) and not tools.write_attempts:
            history.status += (
                "\nĐối chiếu đề và các nguồn đã đọc. Liệt kê phần thiếu trong note nếu cần. "
                "Gom dữ liệu, tính toán bằng work rồi hoàn tất đầu ra. Chỉ ghi vào ứng dụng khi đề yêu cầu."
            )
        if history.mode == "web" and step == 35 and not tools.write_attempts:
            history.status += (
                "\nĐã 35 bước chưa ghi. Nếu đề yêu cầu cập nhật ứng dụng và đã đủ quy tắc, "
                "danh sách thì chốt dữ liệu và bắt đầu ghi ngay; không đọc lại tệp hay trang đã có."
            )
        if history.mode == "web" and step in (50, 80) and not tools.write_attempts:
            history.status += (
                "\nĐã nhiều bước chưa ghi. Nếu đề yêu cầu cập nhật ứng dụng, hãy chốt dữ liệu, "
                "tính một lần bằng work rồi bắt đầu ghi ngay; không đọc lại dữ liệu đã có. "
                "Ghi từng mục một lần với verify_url để công cụ tự xác nhận."
            )
        if (
            check_due
            and tools.paths
            and remaining > 25
            and (
                history.limit - step <= 10
                or remaining < 115
                or trace.stats["tokens"] >= TOKEN_LIMIT - 160_000
            )
        ):
            # A read-only checkpoint leaves time to repair missing or malformed outputs.
            feedback = await tools.check_outputs(min(10, remaining - 15))
            history.status += "\n" + redact(feedback, trace.key)
            check_due = False
            trace.stats["checks"] += 1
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
            counts = trace.stats["tool_calls"]
            label = name if name in tools.specs else "unknown"
            counts[label] = counts.get(label, 0) + 1
            if trace.key and trace.key in call.function.arguments:
                result, ok = "Không được đưa thông tin xác thực vào công cụ.", False
            elif len(calls) > 1:
                result, ok = (
                    "Chỉ được gọi một công cụ. Chưa thực thi thao tác nào.",
                    False,
                )
            elif (
                history.mode == "web"
                and history.needs_write
                and step >= 35
                and not getattr(tools, "write_attempts", 0)
                and (
                    name in ("work", "view", "gallery", "pages")
                    or web_get(name, call.function.arguments)
                )
            ):
                result, ok = (
                    (
                        "Đã đủ bước khảo sát. Bắt buộc bắt đầu ghi thay đổi trên ứng dụng "
                        "bằng web (POST/PUT/PATCH) ngay; dùng dữ liệu đã đọc, chỉ work phần thật thiếu."
                    ),
                    False,
                )
            elif not history.guard(name, call.function.arguments):
                trace.stats["repeat_blocks"] += 1
                result, ok = (
                    history.block_message
                    or "Lặp lại thao tác y hệt nhiều lần. Xem lại màn hình/kết quả hiện tại rồi đổi cách làm hoặc dùng dữ liệu đã có.",
                    False,
                )
            else:
                result, ok = await tools.run(
                    name, call.function.arguments, deadline - time.monotonic()
                )
            if isinstance(result, str):
                result = redact(result, trace.key)
            if (
                name == "work"
                and history.mode == "web"
                and step >= 35
                and not getattr(tools, "write_attempts", 0)
                and isinstance(result, str)
            ):
                result = (
                    "NHẮC: chưa có thao tác ghi. Nếu đề yêu cầu cập nhật ứng dụng, "
                    "hãy bắt đầu ghi các mục đã chắc chắn bằng web ngay; chỉ work phần còn thiếu.\n"
                    + result
                )
            if name == "finish" and ok:
                verdict = await review_finish(
                    client, models, history, tools, trace, deadline
                )
                if verdict is not None and not verdict["ok"]:
                    trace.stats["critic_rejects"] += 1
                    detail = "; ".join(verdict["problems"][:4])
                    result = redact(
                        "Kiểm tra độc lập chưa đạt: "
                        + (detail or "Chưa đủ căn cứ xác minh."),
                        trace.key,
                    )
                    ok = False
            if len(calls) == 1:
                history.observe(
                    name, group[0]["tool_calls"][0]["function"]["arguments"], result, ok
                )
                trace.stats["repeats"] += int(history.repeated)
            group.append({"role": "tool", "tool_call_id": call.id, "content": result})
            if not ok:
                trace.stats["tool_errors"] += 1
            if name == "finish" and not ok:
                trace.stats["finish_rejections"] += 1
            trace.observe(call.id, "ok" if ok else "rejected")
            if name == "finish" and ok:
                return "finished"
        failures = 0 if ok and len(calls) == 1 else failures + 1
        history.groups.append(group)
        if failures in (3, 5) and len(calls) == 1:
            history.groups.append(
                [
                    {
                        "role": "user",
                        "content": "Đã lỗi liên tiếp. Đọc kỹ thông báo, đổi cách làm và dùng đúng tham số. Không đọc token hay tệp ẩn; không truyền URL cho work/view/pdf; với PDF web dùng web save. Nếu bế tắc, dùng dữ liệu đã đọc để hoàn tất phần còn lại.",
                    }
                ]
            )
    return "step_limit"


async def references(tools, deadline, key):
    """Keep the input inventory and first policy pages available across long trials."""
    roots = input_roots(tools.history.instruction)
    if not roots:
        return ""
    source = (
        "roots="
        + repr(roots)
        + r"""
docs=[]
for root in roots:
    try:
        items=files(root)
        print(root, len(items), 'tệp', [p[len(root)+1:] for p in items[:12]])
        docs.extend(p for p in items if p.lower().endswith('.pdf'))
    except Exception as e:
        print(root, 'lỗi', kind(e), str(e)[:120])
def rank(p):
    name=p.rsplit('/',1)[-1].lower()
    return (0 if 'quy_' in name else 1 if 'chinh_sach' in name else 2, p)
for p in sorted(docs, key=rank)[:3]:
    try:
        content=re.sub('[ \t]+',' ', pdf(p)).strip()
        print(p, content[:1600], '[còn nội dung, dùng pdf để đọc hết]' if len(content)>1600 else '')
    except Exception as e:
        print(p, 'không trích được PDF', kind(e), '[dùng view để xem bản quét]')
"""
    )
    left = min(24, deadline - time.monotonic())
    if left < 8:
        return ""
    output, ok = await tools.run("work", json.dumps({"source": source}), left)
    tools.work_ok = False
    return bounded(redact(output, key), 5500) if ok else ""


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
        deadline = time.monotonic() + 575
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
