"""Synthetic checks for loop guard, survey, INSPECT and helpers."""

import asyncio
import json
import shlex
import subprocess
import sys
import time
import zipfile
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

from harbor.models.agent.context import AgentContext

from harness.agent import references, solve
from harness.context import History
from harness.contracts import INSPECT
from harness.tools import Tools
from harness.trajectory import Trace
from harness.workspace import input_roots, roots_for, web_origins, work_command

OK = NS(return_code=0, stdout="ok", stderr="")


def response(n, name, args):
    raw = args if isinstance(args, str) else json.dumps(args)
    call = NS(id=f"call{n}", function=NS(name=name, arguments=raw))
    return NS(
        id=f"r{n}",
        choices=[
            NS(
                finish_reason="tool_calls",
                message=NS(content=None, tool_calls=[call]),
            )
        ],
        usage=NS(prompt_tokens=20, completion_tokens=5),
    )


def client_with(*results):
    return NS(
        chat=NS(
            completions=NS(create=AsyncMock(side_effect=list(results))),
        )
    )


def test_dynamic_roots_and_origins():
    text = (
        "Đọc /app/chia_se/a.csv và /app/logs/x.log; ghi /app/output/result.csv; "
        "tránh /app/tests/demo. Xem http://crm.local:9000/a và http://shop.local:8080. "
        "Không dùng http://shop.local:8080.example.org/."
    )
    assert input_roots(text) == ["/app/chia_se", "/app/logs"]
    assert roots_for(text) == [
        "/app/output",
        "/tmp/qtech",
        "/app/files",
        "/app/chia_se",
        "/app/logs",
    ]
    assert web_origins(text) == ["http://crm.local:9000", "http://shop.local:8080"]
    assert input_roots(
        "Không đọc /app/secret; ví dụ /app/demo; đọc /app/chia_se/a.csv"
    ) == ["/app/chia_se"]
    assert input_roots("Không đọc /app/secret và đọc /app/chia_se/a.csv") == [
        "/app/chia_se"
    ]


def test_norm_helper(tmp_path):
    value = "  e\u0301\t ho\u0302\u0323i\n x "
    expected = "\u00e9 h\u1ed9i x"
    source = f"assert norm({value!r}) == {expected!r}"
    cmd = shlex.split(work_command(source, [str(tmp_path)]))
    subprocess.run([sys.executable, *cmd[1:]], check=True, timeout=10)


def test_loop_guard_and_survey_in_solve(tmp_path):
    env = NS(exec=AsyncMock(return_value=OK))
    trace = Trace(tmp_path, AgentContext(), "Đọc /app/files/a.txt", "dummy-token")
    work = {"source": "print(1)"}
    client = client_with(
        response(1, "work", work),
        response(2, "work", work),
        response(3, "work", work),
        response(4, "finish", {"evidence": "đã xong"}),
    )
    state = asyncio.run(
        solve(
            client,
            ["x/v-swift"],
            "Đọc /app/files/a.txt",
            env,
            trace,
            time.monotonic() + 20,
        )
    )
    assert state == "finished"
    assert trace.stats["survey_chars"] == 2
    assert trace.stats["repeat_blocks"] == 1
    assert env.exec.await_count == 3


def test_inspect_summary(tmp_path):
    root = tmp_path / "output"
    root.mkdir()
    (root / "data.json").write_text('{"a":1,"b":[1,2]}', encoding="utf8")
    (root / "bad.json").write_text("{bad", encoding="utf8")
    (root / "data.csv").write_text("id,name\n1,An\n2,Bình\n", encoding="utf8")
    (root / "note.txt").write_text("xin chào", encoding="utf8")
    (root / "folder").mkdir()
    (root / "folder" / "a.txt").write_text("1", encoding="utf8")
    with zipfile.ZipFile(root / "data.xlsx", "w") as z:
        z.writestr(
            "xl/workbook.xml",
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheets><sheet name="Sheet1" sheetId="1"/></sheets></workbook>',
        )
        z.writestr(
            "xl/sharedStrings.xml",
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>tên</t></si></sst>",
        )
        z.writestr(
            "xl/worksheets/sheet1.xml",
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<dimension ref="A1:B2"/><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c>'
            '<c r="B1" t="inlineStr"><is><t>id</t></is></c></row>'
            '<row r="2"><c r="A2"><v>1</v></c>'
            '<c r="B2" t="inlineStr"><is><t>An</t></is></c></row>'
            "</sheetData></worksheet>",
        )
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf8")
    names = [
        str(root / "data.json"),
        str(root / "missing.json"),
        str(root / "bad.json"),
        str(root / "data.csv"),
        str(root / "note.txt"),
        str(root / "folder"),
        str(root / "data.xlsx"),
        str(outside),
    ]
    code = INSPECT.replace("'/app/output'", repr(str(root.resolve())))
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code, json.dumps(names)],
        capture_output=True,
        text=True,
        encoding="utf8",
        check=False,
    )
    assert result.returncode == 0
    out = result.stdout
    assert "JSON object 2 khóa" in out
    assert "THIẾU" in out and "JSON lỗi" in out
    assert "CSV 2 dòng dữ liệu" in out and "tiêu đề" in out
    assert "văn bản 8 ký tự" in out and "thư mục" in out
    assert "XLSX 1 sheet ['Sheet1']" in out and '"rows": 2' in out
    assert "ngoài phạm vi" in out


def test_references(tmp_path):
    big = NS(
        exec=AsyncMock(return_value=NS(return_code=0, stdout="x" * 9000, stderr=""))
    )
    survey = Tools(big, History("Đọc /app/files/a.pdf và /app/chia_se/b.csv", "files"))
    out = asyncio.run(references(survey, time.monotonic() + 120, None))
    command = big.exec.await_args.kwargs["command"]
    assert "/app/files" in command and "/app/chia_se" in command
    assert not survey.work_ok
    assert 0 < len(out) <= 5600
