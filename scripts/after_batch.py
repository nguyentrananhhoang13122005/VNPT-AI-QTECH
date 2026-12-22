"""Queue one immutable public run after a specific batch. Never submit or edit a job."""

import argparse
import json
import os
import shutil
import time
from datetime import datetime

import public_batch as runner
from check_kit import KIT, ROOT
from report import read
from track2 import cli, integrity

QUEUE = ROOT / ".local" / "queue"

# These are terminal states of the local wrapper, after any retry/resume or pack.
# A pack error alone does not invalidate the completion of all 100 trials.
TERMINAL = {
    "Đã kiểm tra ZIP, chưa nộp",
    "Kit báo lỗi hoặc job chứa khóa, dừng đóng gói",
    "Đóng gói thất bại, xem pack.log",
    "Batch chưa đủ điều kiện, xem run.log",
}


def decision(previous, status, job, expected):
    if status.get("batch") != previous:
        return "waiting"
    if status.get("stage") == "Gateway báo hết hạn mức, tạm dừng":
        return "quota"
    if (
        status.get("stage") not in TERMINAL
        or status.get("completed") != len(expected)
        or status.get("total") != len(expected)
        or status.get("pending") != []
        or status.get("missing") != []
    ):
        return "waiting"
    # Confirm the actual job independently of a potentially stale progress file.
    summary = runner.summary(job, expected)
    if (
        summary["missing"]
        or summary["pending"]
        or summary["completed"] != len(expected)
    ):
        return "waiting"
    for path in job.glob("*__*/result.json"):
        info = read(path).get("exception_info") or {}
        if any(
            s in str(info.get("exception_message", "")).lower()
            for s in (
                "insufficient quota",
                "quota exceeded",
                "hết hạn mức",
                "exceeded your current quota",
            )
        ):
            return "quota"
    return "ready"


def freeze(folder, source, previous, batch):
    folder.mkdir(parents=True, exist_ok=False)
    src = folder / "harness"
    src.mkdir()
    fingerprint = runner.digest(source)
    for path in source.glob("*.py"):
        shutil.copyfile(path, src / path.name)
    if runner.digest(src) != fingerprint or not (src / "agent.py").is_file():
        raise ValueError("Incomplete source snapshot")
    manifest = {"after": previous, "batch": batch, "source": fingerprint}
    runner.save(folder / "request.json", json.dumps(manifest))
    return manifest


def watch(folder, request, expected):
    batch = request["batch"]
    previous = request["after"]
    job = KIT / "jobs" / previous
    state_file = ROOT / ".local" / previous / "status.json"

    def update(state, **extra):
        progress = dict(
            request,
            state=state,
            pid=os.getpid(),
            updated=datetime.now().isoformat(timespec="seconds"),
            **extra,
        )
        runner.save(
            folder / "queue.json", json.dumps(progress, indent=2, ensure_ascii=False)
        )

    while True:
        if (folder / "cancel").exists():
            update("cancelled")
            return 0
        if (
            (ROOT / ".local" / batch).exists()
            or (KIT / "jobs" / batch).exists()
            or (KIT / f"batch_{batch}.zip").exists()
        ):
            update("already_exists")
            return 0
        status = read(state_file)
        state = decision(previous, status, job, expected)
        if state == "quota":
            update("quota")
            return 2
        if state == "ready":
            break
        update(
            "waiting",
            completed=status.get("completed"),
            total=status.get("total"),
            previous_stage=status.get("stage"),
        )
        time.sleep(30)

    snapshot = folder / "harness"
    if runner.digest(snapshot) != request["source"]:
        update("source_changed")
        return 2
    if (folder / "cancel").exists():
        update("cancelled")
        return 0
    update("starting")
    try:
        code = runner.main(
            [batch], snapshot=snapshot, required_digest=request["source"]
        )
    except (Exception, SystemExit) as exc:
        update("failed", error=type(exc).__name__)
        raise
    update("completed" if not code else "failed", code=code)
    return code


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("after")
    parser.add_argument("batch")
    parser.add_argument(
        "--prepare", action="store_true", help="Freeze the current source only"
    )
    args = parser.parse_args()
    if args.after == args.batch or not all(
        cli.ID.fullmatch(x) for x in (args.after, args.batch)
    ):
        parser.error("Use distinct valid batch names")
    folder = QUEUE / args.batch
    if args.prepare:
        if (
            read(ROOT / ".local" / args.after / "status.json").get("batch")
            != args.after
        ):
            parser.error("Missing predecessor")
        if (ROOT / ".local" / args.batch).exists() or (
            KIT / "jobs" / args.batch
        ).exists():
            parser.error("Batch already exists")
        print(freeze(folder, ROOT / "harness", args.after, args.batch))
        return 0
    request = read(folder / "request.json")
    if request.get("batch") != args.batch or request.get("after") != args.after:
        parser.error("Missing or mismatched queue request")
    expected = integrity.load(KIT)["public"]
    if len(expected) != 100:
        parser.error("Unexpected public task count")
    # The OS releases the advisory lock on exit, including process crashes.
    with (folder / "worker.lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt

                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            parser.error("Queue already has a worker")
        return watch(folder, request, expected)


if __name__ == "__main__":
    raise SystemExit(main())
