"""Record real model messages, never the client config, images or environment output."""

import json
import re
import time
import uuid
from datetime import UTC, datetime

from harbor.models.agent.context import ModelUsage

from . import VERSION
from .gateway import redact


def atomic(path, obj, key):
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    if key:
        raw = raw.replace(json.dumps(key, ensure_ascii=False)[1:-1], "[redacted]")
    raw = redact(raw, None)
    raw = re.sub(r"data:image/[\w.+-]+;base64,[A-Za-z0-9+/=]+", "[image]", raw)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(raw, encoding="utf-8")
    # Windows can briefly lock a destination while a reader is opening it.
    for attempt in range(7):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if attempt == 6:
                raise
            time.sleep(0.02 * 2**attempt)


class Trace:
    def __init__(self, folder, ctx, instruction, key):
        self.start = time.monotonic()
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self.key = key
        self.ctx = ctx
        ctx.n_input_tokens = ctx.n_output_tokens = ctx.n_cache_tokens = 0
        ctx.model_usage = {}
        self.steps = [{"step_id": 1, "source": "user", "message": instruction}]
        self.data = {
            "schema_version": "ATIF-v1.8",
            "trajectory_id": str(uuid.uuid4()),
            "agent": {"name": "qtech", "version": VERSION},
            "steps": self.steps,
        }
        self.stats = {
            "state": "started",
            "calls": 0,
            "retries": 0,
            "tool_errors": 0,
            "finish_rejections": 0,
            "missing_usage": 0,
            "critic_calls": 0,
            "critic_rejects": 0,
            "critic_errors": 0,
            "critic_rounds": 0,
            "repeat_blocks": 0,
            "survey_chars": 0,
        }
        self.flush()

    def flush(self):
        ctx = self.ctx
        self.stats.update(
            seconds=round(time.monotonic() - self.start, 3),
            tokens=ctx.n_input_tokens + ctx.n_output_tokens,
            models={
                k: v.model_dump(exclude_none=True) for k, v in ctx.model_usage.items()
            },
        )
        atomic(self.folder / "trajectory.json", self.data, self.key)
        atomic(self.folder / "metrics.json", self.stats, self.key)

    def record(self, res, model, kind=None):
        choice = res.choices[0] if res.choices else None
        msg = choice.message if choice else None
        usage = res.usage
        if any(
            getattr(usage, field, None) is None
            for field in ("prompt_tokens", "completion_tokens")
        ):
            self.stats["missing_usage"] += 1
        inp = getattr(usage, "prompt_tokens", 0) or 0
        out = getattr(usage, "completion_tokens", 0) or 0
        cached = (
            getattr(getattr(usage, "prompt_tokens_details", None), "cached_tokens", 0)
            or 0
        )
        by_model = self.ctx.model_usage.setdefault(model, ModelUsage())
        for item in (self.ctx, by_model):
            item.n_input_tokens += inp
            item.n_output_tokens += out
            item.n_cache_tokens += cached
        step = {
            "step_id": len(self.steps) + 1,
            "source": "agent",
            "model_name": model,
            "timestamp": datetime.now(UTC).isoformat(),
            "message": getattr(msg, "content", None) or "",
            "metrics": {
                "prompt_tokens": inp,
                "completion_tokens": out,
                "cached_tokens": cached,
            },
            "extra": {
                "response_id": res.id,
                "finish_reason": getattr(choice, "finish_reason", None),
                **({"kind": kind} if kind else {}),
            },
        }
        for call in getattr(msg, "tool_calls", None) or []:
            try:
                args = json.loads(call.function.arguments)
                if not isinstance(args, dict):
                    raise TypeError
            except (ValueError, TypeError):
                args = {"invalid_arguments": str(call.function.arguments)}
            step.setdefault("tool_calls", []).append(
                {
                    "tool_call_id": call.id or "",
                    "function_name": call.function.name or "",
                    "arguments": args,
                }
            )
        self.steps.append(step)
        self.stats["calls"] += 1
        self.flush()
        if not res.id or not msg:
            raise ValueError("Gateway thiếu response_id hoặc message")

    def observe(self, call_id, status):
        target = self.steps[-1]
        for step in reversed(self.steps):
            if any(
                call.get("tool_call_id") == call_id
                for call in step.get("tool_calls") or []
            ):
                target = step
                break
        results = target.setdefault("observation", {"results": []})["results"]
        results.append({"source_call_id": call_id, "content": status})
        self.flush()
