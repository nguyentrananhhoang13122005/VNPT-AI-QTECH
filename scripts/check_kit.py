"""Offline integrity check. Does not call docker, edit tasks or use the team key."""

import argparse
import hashlib
import importlib.metadata
import re
import sys
import tomllib
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from track2 import integrity

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "data-and-API-instructions" / "vnptai-track2-kit-public-100" / "kit"


# Combined digest of the original BTC files (public-100) outside the task trees.
CONTROL_SHA256 = "4d142e4cdd4309fed7b929c5deff1f0b83446d2dcdf00ed3b1eee053ff87a3cd"


def check_controls(kit):
    cli = sorted((kit / "track2").glob("*.py"))
    controls = [
        kit / n
        for n in (
            "track2.json",
            "RELEASE",
            "CHECKSUMS.json",
            "IMAGES.txt",
            "pyproject.toml",
        )
    ]
    if (
        hashlib.sha256(b"".join(p.read_bytes() for p in controls + cli)).hexdigest()
        != CONTROL_SHA256
    ):
        raise ValueError("Cấu hình hoặc CLI đã khác kit public-100 gốc")
    installed = Path(integrity.__file__).parent
    if any((installed / p.name).read_bytes() != p.read_bytes() for p in cli):
        raise ValueError("Cần cài lại track2 từ kit gốc")
    if importlib.metadata.version("harbor") != "0.27.0":
        raise ValueError("Kit yêu cầu Harbor 0.27.0")
    print("Bản gốc public-100 khớp cấu hình, CLI và phiên bản Harbor")


def check_kernel():
    from harbor.environments.docker.docker import DockerEnvironment

    if not DockerEnvironment._egress_control_kernel_support():
        raise SystemExit(
            "Docker chưa chạy hoặc kernel chưa hỗ trợ lọc mạng của Harbor. Dừng trước khi tạo job."
        )
    print("Harbor hỗ trợ kiểm soát kết nối.")


def check(kit=KIT, *, source_root=ROOT):
    check_controls(kit)
    data = integrity.load(kit)
    if not data or data.get("release") != "public-100":
        raise ValueError("Sai release hoặc thiếu CHECKSUMS.json")
    for group, n in (("public", 100), ("examples", 6)):
        issues = integrity.split_problems(kit / "tasks" / group, data[group])
        if issues or len(data[group]) != n:
            raise ValueError(
                f"{group}: {len(issues)} lỗi. Kiểm tra CRLF, dùng kit nguyên bản.\n"
                + "\n".join(issues[:5])
            )
        print(f"{group}: {n}/{n} khớp checksum")
    sys.path.insert(0, str(source_root))
    from harness.context import route
    from harness.contracts import constraints, expected_files
    from harness.workspace import roots_for, web_origins

    counts = Counter()
    checked = 0
    outputs = Counter()
    families = set()
    for p in sorted((kit / "tasks").glob("*/*/instruction.md")):
        txt = p.read_text(encoding="utf8")
        meta = tomllib.loads(p.with_name("task.toml").read_text(encoding="utf8"))
        if (
            meta["agent"]["timeout_sec"] != 600
            or meta["environment"]["network_mode"] != "allowlist"
        ):
            raise ValueError(f"Lệch thời gian hoặc mạng ở {p.parent.name}")
        checked += 1
        mode = route(txt)
        services = {urlsplit(url).hostname for url in web_origins(txt)}
        if mode == "web" and not services:
            raise ValueError(f"Ứng dụng chưa hỗ trợ ở {p.parent.name}")
        if mode == "http_gui":
            services.add("gui.local")
        if not services.union({"pypi.org", "files.pythonhosted.org"}).issubset(
            meta["environment"]["allowed_hosts"]
        ):
            raise ValueError(f"Dịch vụ ngoài phạm vi {p.parent.name}")
        roots = set(re.findall(r"/app/[\w-]+", txt))
        if not roots.issubset(roots_for(txt)):
            raise ValueError(f"Chưa hỗ trợ thư mục trong {p.parent.name}")
        if p.parents[1].name != "public":
            continue
        paths = expected_files(txt)
        outputs.update(
            {
                "files": int(bool(paths)),
                "answer.json": int("/app/output/answer.json" in paths),
                "multiple": int(len(paths) > 1),
                "rules": int(bool(constraints(txt, paths))),
            }
        )
        counts[mode] += 1
        families.add(p.parent.name.rsplit(".", 1)[0])
        artifacts = meta["artifacts"]
        if bool(expected_files(txt)) != any(
            a["source"] == "/app/output" for a in artifacts
        ):
            raise ValueError(f"Output contract: {p.parent.name}")
        if (mode in ("x11", "http_gui")) != any(
            a.get("service") in ("gui", "desktop") for a in artifacts
        ):
            raise ValueError(f"GUI mismatch: {p.parent.name}")
    if checked != 106:
        raise ValueError("Chưa kiểm đủ 106 cấu hình")
    print("106/106 giới hạn 600 giây, allowlist, đường dẫn và dịch vụ khớp đề")
    print("Đầu ra public", dict(outputs))
    if (outputs["files"], outputs["answer.json"], outputs["multiple"]) != (92, 71, 16):
        raise ValueError("Cần rà lại đường dẫn đầu ra")
    print(len(families), "dạng bài", dict(counts))
    if len(families) != 37 or counts != {
        "files": 38,
        "web": 39,
        "http_gui": 11,
        "x11": 12,
    }:
        raise ValueError("Cần cập nhật thống kê hoặc router")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--kit", type=Path, default=KIT)
    parser.add_argument(
        "--kernel", action="store_true", help="Kiểm tra tính năng Docker mà Harbor cần"
    )
    args = parser.parse_args()
    check(args.kit)
    if args.kernel:
        check_kernel()
