"""Read-only analysis of QTECH trials. No answer keys or verifier code needed."""

import argparse
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

from harbor.models.trajectories.trajectory import Trajectory


def read(path):
    try:
        data = json.loads(path.read_text("utf-8"))
        if isinstance(data, dict):
            return data
    except (OSError, ValueError):
        pass
    return {}


def inspect_trial(folder):
    res = read(folder / "result.json")
    name = (res.get("task_name") or folder.name.split("__")[0]).split("/")[-1]
    metrics = read(folder / "agent" / "metrics.json")
    stats = (res.get("verifier_result") or {}).get("rewards") or {}
    # Only consume rewards published in the standard Harbor result.
    value = stats.get("reward") if isinstance(stats, dict) else None
    if value is None and isinstance(stats, dict) and len(stats) == 1:
        value = next(iter(stats.values()))
    if type(value) not in (int, float) or not math.isfinite(value):
        value = None
    trace = read(folder / "agent" / "trajectory.json")
    trace_ok = False
    try:
        steps = Trajectory.model_validate(trace).steps
        received = [
            (s.extra or {}).get("response_id") for s in steps if s.source == "agent"
        ]
        trace_ok = bool(
            received
            and all(isinstance(x, str) and x.strip() for x in received)
            and len(set(received)) == len(received) == metrics.get("calls")
        )
    except ValueError:
        pass
    return {
        "task": name,
        "version": (trace.get("agent") or {}).get("version"),
        "reward": value,
        "trace_ok": trace_ok,
        "state": (res.get("exception_info") or {}).get("exception_type")
        or metrics.get("state", "incomplete"),
        "tokens": metrics.get("tokens"),
        "missing_usage": metrics.get("missing_usage"),
        "seconds": metrics.get("seconds"),
        "mode": metrics.get("mode"),
        "stop_reason": metrics.get("state"),
        "retries": metrics.get("retries"),
        "retry_reasons": metrics.get("retry_reasons", {}),
        "retry_wait_seconds": metrics.get("retry_wait_seconds", 0),
        "repeats": metrics.get("repeats"),
        "repeat_blocks": metrics.get("repeat_blocks"),
        "tool_errors": metrics.get("tool_errors"),
        "finish_rejections": metrics.get("finish_rejections"),
        "critic_rounds": metrics.get("critic_rounds"),
        "critic_calls": metrics.get("critic_calls"),
        "critic_rejects": metrics.get("critic_rejects"),
        "critic_errors": metrics.get("critic_errors"),
        "survey_chars": metrics.get("survey_chars"),
        "checks": metrics.get("checks"),
    }


def aggregate(rows):
    groups = defaultdict(list)
    for r in rows:
        groups[(r["task"], r.get("version"))].append(r)
    graded = [r for r in rows if isinstance(r["reward"], (int, float))]
    triples = [
        rs
        for rs in groups.values()
        if len(rs) == 3 and all(r["reward"] is not None for r in rs)
    ]
    summary = {
        "trials": len(rows),
        "tasks": len({r["task"] for r in rows}),
        "graded": len(graded),
        "full_reward": sum(r["reward"] == 1 for r in graded),
        "finished": sum(r["state"] == "finished" for r in rows),
        "trace_errors": sum(not r["trace_ok"] for r in rows),
        "usage_incomplete": sum(
            r["missing_usage"] != 0 or r["tokens"] is None for r in rows
        ),
        "triples": len(triples),
        "passed_3_of_3": sum(all(r["reward"] == 1 for r in rs) for rs in triples),
        "retries": sum(r.get("retries") or 0 for r in rows),
        "retry_wait_seconds": round(
            sum(r.get("retry_wait_seconds", 0) for r in rows), 2
        ),
        "step_limits": sum(r.get("stop_reason") == "step_limit" for r in rows),
        "token_limits": sum(r.get("stop_reason") == "token_limit" for r in rows),
        "finish_rejections": sum(r.get("finish_rejections") or 0 for r in rows),
        "critic_rounds": sum(r.get("critic_rounds") or 0 for r in rows),
        "critic_calls": sum(r.get("critic_calls") or 0 for r in rows),
        "critic_rejects": sum(r.get("critic_rejects") or 0 for r in rows),
        "critic_errors": sum(r.get("critic_errors") or 0 for r in rows),
        "repeat_blocks": sum(r.get("repeat_blocks") or 0 for r in rows),
        "survey_chars": sum(r.get("survey_chars") or 0 for r in rows),
        "checks": sum(r.get("checks") or 0 for r in rows),
    }
    # Diagnostics only. Public trials have no reward and no derivable accuracy.
    if graded and len(graded) == len(rows):
        summary["mean_reward"] = round(statistics.mean(r["reward"] for r in graded), 6)
    if triples and len(triples) == len(groups):
        summary["stable_full_reward_rate"] = summary["passed_3_of_3"] / len(triples)
    for key in ("seconds", "tokens"):
        values = sorted(r[key] for r in rows if r[key] is not None)
        if values:
            summary[key] = {
                "n": len(values),
                "total": round(sum(values), 2),
                "median": statistics.median(values),
                "p95": values[math.ceil(0.95 * len(values)) - 1],
            }
    if (
        graded
        and len(graded) == len(rows)
        and summary["full_reward"]
        and not summary["usage_incomplete"]
        and all(r["tokens"] is not None for r in rows)
    ):
        summary["tokens_per_full_reward"] = round(
            sum(r["tokens"] for r in rows) / summary["full_reward"]
        )
        summary["mean_tokens_on_full_reward"] = round(
            statistics.mean(r["tokens"] for r in rows if r["reward"] == 1)
        )
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("jobs", type=Path, nargs="+")
    parser.add_argument(
        "--examples", action="store_true", help="Require 6 examples x 3 perfect trials"
    )
    args = parser.parse_args()
    folders = []
    for path in args.jobs:
        if not (path / "config.json").is_file():
            parser.error(f"Missing job config in {path}")
        folders.extend(t for t in path.iterdir() if t.is_dir() and "__" in t.name)
    if not folders or len({f.resolve() for f in folders}) != len(folders):
        parser.error("Empty job or duplicate trials")
    rows = [inspect_trial(f) for f in sorted(folders)]
    result = aggregate(rows)
    print(json.dumps({"trials": rows, "summary": result}, ensure_ascii=False, indent=2))
    if args.examples:
        from check_kit import KIT

        expected = set(read(KIT / "CHECKSUMS.json")["examples"])
        if (
            len(args.jobs) != 1
            or len(rows) != 18
            or result["passed_3_of_3"] != 6
            or result["trace_errors"]
            or result["usage_incomplete"]
            or result["finished"] != 18
            or {r["task"] for r in rows} != expected
        ):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
