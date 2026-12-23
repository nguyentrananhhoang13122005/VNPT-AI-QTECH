"""Offline QTECH pre-flight. No model, upload, oracle, or job execution."""

import argparse
import re
import subprocess
import sys

from check_kit import KIT, ROOT, check, check_kernel
from track2.cli import team_env

sys.path.insert(0, str(ROOT))
from harness.contracts import INSPECT
from harness.gateway import ALLOWED, check_gateway
from harness.tools import HTTP_GUI
from harness.workspace import WEB, WORK


def git(*args):
    return subprocess.run(
        ["git", *args], cwd=ROOT, check=True, capture_output=True
    ).stdout


def check_release():
    tracked = git("ls-files", "-z").decode("utf-8").split("\0")
    forbidden = re.compile(
        r"(^|/)(?:\.env(?:\.team)?$|api-keys[^/]*\.json$|jobs/|batch_[^/]*\.zip$)"
    )
    if any(forbidden.search(n) for n in tracked):
        raise ValueError(
            "Git đang theo dõi cấu hình bí mật hoặc kết quả. Dừng đóng gói."
        )
    git("check-ignore", "-q", "--", str((KIT / ".env.team").relative_to(ROOT)))
    ignore = (ROOT / ".dockerignore").read_text("utf8").splitlines()
    if ignore != [
        "**",
        "!harness/",
        "harness/**",
        "!harness/*.py",
        "!requirements.txt",
        "!Dockerfile",
    ]:
        raise ValueError("Cần rà lại phạm vi build Docker")
    for program in (WEB, WORK, HTTP_GUI, INSPECT):
        compile(program, "<task-helper>", "exec")
    for path in (ROOT / "harness").glob("*.py"):
        source = path.read_text(encoding="utf8")
        if re.search(r"\bd[1-6]\.[a-z0-9-]+\.s\d{4}\b", source):
            raise ValueError("Có mã đề cụ thể trong harness, cần rà thủ công")
    print(
        "Git bỏ qua .env.team, Docker chỉ nhận mã harness và tệp build. Không thấy mã đề trong harness."
    )


def check_team():
    key, url, models = team_env(KIT / ".env.team")
    check_gateway(url, models)
    if set(models) != ALLOWED:
        raise ValueError("Cấu hình đội chưa khai đủ ba model")
    sources = [
        ROOT / "README.md",
        ROOT / "Dockerfile",
        ROOT / "requirements.txt",
        ROOT / "requirements-dev.txt",
        ROOT / ".gitignore",
        ROOT / ".dockerignore",
        ROOT / ".gitattributes",
    ]
    for folder in ("harness", "tests", "scripts", "docs"):
        sources.extend(
            path
            for path in (ROOT / folder).rglob("*")
            if path.is_file() and path.suffix in (".py", ".md", ".ps1", ".json", ".txt")
        )
    secret = key.encode()
    if any(secret in p.read_bytes() for p in sources):
        raise ValueError("Phát hiện key trong tệp dự án. Dừng đóng gói.")
    print(
        f"Gateway và ba model trùng cấu hình BTC. Không thấy key hiện tại trong {len(sources)} tệp nguồn, tài liệu và cấu hình đã kiểm."
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--kernel",
        action="store_true",
        help="Dùng kiểm tra chính thức của Harbor, cần Docker đang chạy",
    )
    parser.add_argument(
        "--team",
        action="store_true",
        help="Kiểm tra cấu hình và loại trừ key trên máy đội",
    )
    args = parser.parse_args()
    check()
    check_release()
    if args.team:
        check_team()
    if args.kernel:
        check_kernel()
    print(
        "Đã qua các phép kiểm nêu trên. Vẫn cần kiểm thử trong Docker và duyệt thủ công trước khi nộp."
    )


if __name__ == "__main__":
    main()
