"""Single Track 2 public batch. Keep snapshots and progress outside the Harbor job."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime

from check_kit import KIT, ROOT, check, check_kernel
from report import aggregate, inspect_trial, read
from track2 import cli, integrity, pack


def save(path, value):
    temp = path.with_suffix(".part")
    temp.write_text(value, encoding="utf8")
    for n in range(6):
        try:
            temp.replace(path)
            return
        except PermissionError:
            if n == 5:
                raise
            time.sleep(0.1)


def digest(folder):
    h = hashlib.sha256()
    for file in sorted(folder.glob("*.py")):
        h.update(file.name.encode())
        h.update(file.read_bytes())
    return h.hexdigest()


def summary(job, expected):
    rows = []
    pending = []
    counts = Counter()
    for trial in sorted(job.glob("*__*")):
        if not trial.is_dir():
            continue
        name = trial.name.rpartition("__")[0]
        result = read(trial / "result.json")
        if not result or not result.get("finished_at"):
            pending.append(name)
            continue
        info = result.get("exception_info") or {}
        code = info.get("exception_type")
        if code:
            counts[code] += 1
        rows.append((name, code))
    missing = set(expected).difference(name for name, _ in rows)
    return {
        "completed": len(rows),
        "total": len(expected),
        "without_exception": sum(not error for _, error in rows),
        "pending": pending,
        "errors": dict(counts),
        "missing": sorted(missing),
    }


def validate_zip(path, batch):
    if path.stat().st_size > pack.MAX_ZIP_BYTES:
        raise ValueError("Archive exceeds the size limit")
    with zipfile.ZipFile(path) as archive:
        info = json.loads(archive.read("manifest.json"))
        if info.get("batch_id") != batch or info.get("release") != "public-100":
            raise ValueError("Incorrect batch or release")
        entries = [e.filename for e in archive.infolist() if not e.is_dir()]
        if len(entries) != len(set(entries)) or set(entries) != {
            "manifest.json",
            *info["files"],
        }:
            raise ValueError("Archive inventory differs from manifest")
        for name, expected in info["files"].items():
            with archive.open(name) as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise ValueError("Invalid archive entry")
    return pack.sha256(path)


def main(argv=None, *, snapshot=None, required_digest=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("batch")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args(argv)
    batch = args.batch
    if not cli.ID.fullmatch(batch):
        parser.error("Invalid batch ID")
    job = KIT / "jobs" / batch
    dest = KIT / f"batch_{batch}.zip"
    folder = ROOT / ".local" / batch
    if dest.exists():
        parser.error("ZIP already exists")
    if args.resume != (job / "config.json").is_file():
        parser.error("Use --resume only for an existing batch")
    if not args.resume and (job.exists() or folder.exists()):
        parser.error("ID already used")
    if snapshot is not None and (
        args.resume or not required_digest or digest(snapshot) != required_digest
    ):
        parser.error("Queued source changed")
    check(
        source_root=snapshot.parent if snapshot else (folder if args.resume else ROOT)
    )
    check_kernel()
    expected = integrity.load(KIT)["public"]
    if len(expected) != 100:
        raise ValueError("Public task count changed")
    if not args.resume:
        folder.mkdir(parents=True)
        src = folder / "harness"
        src.mkdir()
        for f in (snapshot or ROOT / "harness").glob("*.py"):
            shutil.copyfile(f, src / f.name)
        if required_digest and digest(src) != required_digest:
            raise ValueError("Queued source changed while copying")
        save(folder / "source.sha256", digest(src))
    fingerprint = (folder / "source.sha256").read_text().strip()
    if digest(folder / "harness") != fingerprint:
        raise ValueError("Batch source changed")
    env = {
        **os.environ,
        "PYTHONPATH": str(folder),
        "HARBOR_TELEMETRY": "0",
        "NO_COLOR": "1",
    }
    started = datetime.now().isoformat(timespec="seconds")
    key = cli.team_env(KIT / ".env.team")[0]

    def progress(stage, **extras):
        stats = summary(job, expected)
        data = {
            "batch": batch,
            "pid": os.getpid(),
            "stage": stage,
            "started": started,
            "updated": datetime.now().isoformat(timespec="seconds"),
            "source": fingerprint,
            **stats,
            **extras,
        }
        save(folder / "status.json", json.dumps(data, ensure_ascii=False, indent=2))
        lines = [
            f"# QTECH · {batch}",
            "",
            f"**{stage}** · Cập nhật {data['updated']}",
            "",
            f"- Đã có kết quả {stats['completed']}/100 bài",
            f"- Harbor không báo ngoại lệ ở {stats['without_exception']} bài",
            "- Đang xử lý " + (", ".join(stats["pending"]) or "—"),
            "- Lỗi "
            + (", ".join(f"{k} ({v})" for k, v in stats["errors"].items()) or "—"),
            "",
            "Số bài kết thúc không cho biết điểm. Ban tổ chức chấm sau khi nộp.",
        ]
        if extras.get("zip"):
            lines += [
                "",
                f"[Mở tệp ZIP gốc]({dest.as_posix()})",
                f"Dung lượng {dest.stat().st_size:,} byte",
                "SHA-256 " + extras["sha256"],
                f"Có {extras['warnings']} cảnh báo của bộ kit. Xem report.json và pack.log trước khi nộp.",
            ]
        save(folder / "tien-do.md", "\n".join(lines) + "\n")
        return stats

    def execute(stage, log, *command):
        progress(stage)
        if digest(folder / "harness") != fingerprint:
            raise ValueError("Batch source changed")
        with (folder / log).open("ab") as output:
            proc = subprocess.Popen(
                [sys.executable, "-m", "track2", *command],
                cwd=KIT,
                env=env,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
            while True:
                try:
                    code = proc.wait(timeout=20)
                    break
                except subprocess.TimeoutExpired:
                    try:
                        progress(stage)
                    except OSError as exc:
                        print(
                            "Progress update deferred", type(exc).__name__, flush=True
                        )
        print(datetime.now().isoformat(timespec="seconds"), stage, code, flush=True)
        return code

    if execute("Kiểm tra Docker và gateway", "doctor.log", "doctor"):
        progress("Kiểm tra thất bại, xem doctor.log")
        return 1
    if args.resume:
        code = execute("Tiếp tục batch", "run.log", "batch", "resume", batch)
    else:
        code = execute(
            "Chạy 100 bài public",
            "run.log",
            "batch",
            "run",
            "--batch-id",
            batch,
            "--agent-import-path",
            "harness.agent:BaselineAgent",
            "-n",
            "1",
        )

    for round_id in range(2):
        s = progress("Đối chiếu kết quả")
        if not (job / "config.json").is_file():
            break
        retry = set(s["errors"]).intersection((*cli.INFRA_ERRORS, "CancelledError"))
        if not (retry or cli.env_failures(job) or s["missing"]):
            break
        if any(
            (r := read(p)).get("exception_info")
            and any(
                w in str(r["exception_info"].get("exception_message", "")).lower()
                for w in (
                    "insufficient quota",
                    "quota exceeded",
                    "hết hạn mức",
                    "exceeded your current quota",
                )
            )
            for p in job.glob("*__*/result.json")
        ):
            progress("Gateway báo hết hạn mức, tạm dừng")
            return 2
        progress("Chờ trước khi tiếp tục các lượt đủ điều kiện")
        time.sleep(90 * (round_id + 1))
        code = execute(
            "Tiếp tục bằng CLI của ban tổ chức", "resume.log", "batch", "resume", batch
        )
    stats = progress("Kiểm tra điều kiện đóng gói")
    if code or stats["missing"] or stats["pending"] or stats["completed"] != 100:
        progress("Batch chưa đủ điều kiện, xem run.log")
        return 2
    errors, warnings = pack.check_job(job, sorted(expected), expected)
    trials = [inspect_trial(p) for p in sorted(job.glob("*__*")) if p.is_dir()]
    report = {
        "summary": aggregate(trials),
        "trials": trials,
        "kit_errors": errors,
        "kit_warnings": warnings,
    }
    save(
        folder / "report.json",
        json.dumps(report, ensure_ascii=False, indent=2).replace(key, "[redacted]"),
    )
    if errors or pack.find_secret(job, [key]):
        progress("Kit báo lỗi hoặc job chứa khóa, dừng đóng gói")
        return 3
    if execute(
        "Đóng gói ZIP gốc",
        "pack.log",
        "submit",
        "pack",
        batch,
        "--harness-version",
        "qtech-" + fingerprint[:16],
    ):
        progress("Đóng gói thất bại, xem pack.log")
        return 4
    sha = validate_zip(dest, batch)
    progress(
        "Đã kiểm tra ZIP, chưa nộp",
        zip=str(dest),
        sha256=sha,
        warnings=len(warnings),
        trace_errors=report["summary"]["trace_errors"],
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
