"""Synthetic checks for critic, loop guard, survey, INSPECT and helpers."""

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
from harbor.models.trajectories.trajectory import Trajectory

from harness.agent import references, review_finish, review_state, solve
from harness.context import History
from harness.contracts import INSPECT
from harness.review import CRITIC_SYSTEM, critic_model, parse_verdict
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
    assert trace.stats["critic_rounds"] == 0


def test_critic_rejects_then_accepts(tmp_path):
    env = NS(exec=AsyncMock(return_value=OK))
    trace = Trace(tmp_path, AgentContext(), "test", "dummy-token")
    client = client_with(
        response(1, "work", {"source": "print(1)"}),
        response(2, "finish", {"evidence": "done"}),
        response(3, "verdict", {"ok": False, "problems": ["Thiếu tệp answer.json"]}),
        response(4, "finish", {"evidence": "đã bổ sung"}),
        response(5, "verdict", {"ok": True, "problems": []}),
    )
    state = asyncio.run(
        solve(
            client,
            ["x/v-pro", "x/v-swift"],
            "test",
            env,
            trace,
            time.monotonic() + 120,
        )
    )
    assert state == "finished"
    assert trace.stats["critic_rounds"] == 2
    assert trace.stats["critic_rejects"] == 1
    assert trace.stats["critic_calls"] == 2 and trace.stats["critic_errors"] == 0
    calls = client.chat.completions.create.await_args_list
    critic = calls[2].kwargs
    assert critic["model"] == "x/v-swift"
    assert critic["tool_choice"] == "required"
    assert critic["temperature"] == 0 and critic["top_p"] == 0.8
    assert critic["max_tokens"] == 1400
    assert critic["tools"][0]["function"]["name"] == "verdict"
    assert len(critic["messages"]) == 2
    assert critic["messages"][0]["content"] == CRITIC_SYSTEM
    assert "test" in critic["messages"][1]["content"]
    assert "Tóm tắt đầu ra" in critic["messages"][1]["content"]
    followup = calls[3].kwargs["messages"]
    assert any(
        m["role"] == "tool"
        and "Kiểm tra độc lập chưa đạt" in m["content"]
        and "answer.json" in m["content"]
        for m in followup
    )
    parsed = Trajectory.model_validate_json(
        (tmp_path / "trajectory.json").read_text(encoding="utf8")
    )
    assert sum((step.extra or {}).get("kind") == "critic" for step in parsed.steps) == 2


def test_critic_fail_open_on_errors(tmp_path):
    env = NS(exec=AsyncMock(return_value=OK))
    trace = Trace(tmp_path, AgentContext(), "test", "dummy-token")
    client = client_with(
        response(1, "work", {"source": "print(1)"}),
        response(2, "finish", {"evidence": "done"}),
        RuntimeError("network down"),
    )
    state = asyncio.run(
        solve(client, ["x/v-swift"], "test", env, trace, time.monotonic() + 120)
    )
    assert state == "finished"
    assert trace.stats["critic_rounds"] == 1 and trace.stats["critic_errors"] == 1
    assert trace.stats["critic_calls"] == 0


def test_critic_invalid_verdict_fails_open(tmp_path):
    env = NS(exec=AsyncMock(return_value=OK))
    trace = Trace(tmp_path, AgentContext(), "test", "dummy-token")
    client = client_with(
        response(1, "work", {"source": "print(1)"}),
        response(2, "finish", {"evidence": "done"}),
        response(3, "verdict", '{"ok":true}'),
    )
    state = asyncio.run(
        solve(client, ["x/v-swift"], "test", env, trace, time.monotonic() + 120)
    )
    assert state == "finished"
    assert trace.stats["critic_calls"] == 1 and trace.stats["critic_errors"] == 1


def test_review_finish_image_model_and_limits(tmp_path):
    image = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA"}}]
    tools = NS(
        summarize=AsyncMock(return_value="sum"),
        status=lambda: "status",
        last_page="",
        evidence="claim",
        latest_image=image,
    )
    history = NS(instruction="gui task", mode="http_gui")
    trace = Trace(tmp_path, AgentContext(), "gui task", "dummy-token")
    client = client_with(response(1, "verdict", {"ok": True, "problems": []}))
    verdict = asyncio.run(
        review_finish(
            client,
            ["x/v-pro", "x/v-swift"],
            history,
            tools,
            trace,
            time.monotonic() + 120,
        )
    )
    assert verdict["ok"] is True
    kwargs = client.chat.completions.create.await_args.kwargs
    assert kwargs["model"] == "x/v-pro"
    assert isinstance(kwargs["messages"][1]["content"], list)
    assert kwargs["messages"][1]["content"][1] == image[0]
    assert trace.stats["critic_calls"] == 1
    trace2 = Trace(tmp_path / "b", AgentContext(), "gui task", None)
    client2 = client_with()
    assert (
        asyncio.run(
            review_finish(
                client2,
                ["x/v-pro"],
                history,
                tools,
                trace2,
                time.monotonic() + 10,
            )
        )
        is None
    )
    trace2.stats["critic_rounds"] = 2
    assert (
        asyncio.run(
            review_finish(
                client2,
                ["x/v-pro"],
                history,
                tools,
                trace2,
                time.monotonic() + 120,
            )
        )
        is None
    )
    client2.chat.completions.create.assert_not_awaited()
    assert critic_model(["x/v-pro", "x/v-swift"], False) == "x/v-swift"
    assert critic_model(["x/v-pro", "x/v-swift"], True) == "x/v-pro"


def test_review_budget_and_cached_rejection(tmp_path):
    history = NS(instruction="gui task", mode="http_gui")
    client = client_with(response(1, "verdict", {"ok": True, "problems": []}))
    tools = NS(
        summarize=AsyncMock(return_value="sum"),
        status=lambda: "status",
        last_page="",
        evidence="claim",
        latest_image=None,
    )
    trace = Trace(tmp_path / "budget", AgentContext(), "gui task", None)
    verdict = asyncio.run(
        review_finish(
            client,
            ["x/v-pro"],
            history,
            tools,
            trace,
            time.monotonic() + 80,
        )
    )
    assert verdict["ok"] is True and trace.stats["critic_rounds"] == 1
    assert client.chat.completions.create.await_args.kwargs["timeout"] <= 24

    skipped_tools = NS(
        summarize=AsyncMock(return_value="sum"),
        status=lambda: "status",
        last_page="",
        evidence="claim",
        latest_image=None,
    )
    skipped_client = client_with()
    skipped_trace = Trace(tmp_path / "skip", AgentContext(), "gui task", None)
    assert (
        asyncio.run(
            review_finish(
                skipped_client,
                ["x/v-pro"],
                history,
                skipped_tools,
                skipped_trace,
                time.monotonic() + 60,
            )
        )
        is None
    )
    skipped_tools.summarize.assert_not_awaited()
    skipped_client.chat.completions.create.assert_not_awaited()

    capped_trace = Trace(tmp_path / "capped", AgentContext(), "gui task", None)
    capped_trace.stats["critic_rounds"] = 2
    capped_tools = NS(
        summarize=AsyncMock(return_value="sum"),
        status=lambda: "status",
        last_page="",
        evidence="claim",
        latest_image=None,
    )
    rejection = {
        "state": review_state(history, capped_tools, "sum"),
        "problems": ["Thiếu dữ liệu"],
        "evidence": "old",
    }
    capped_tools.last_critic_rejection = rejection
    capped_client = client_with(response(1, "verdict", {"ok": True, "problems": []}))
    cached = asyncio.run(
        review_finish(
            capped_client,
            ["x/v-pro"],
            history,
            capped_tools,
            capped_trace,
            time.monotonic() + 120,
        )
    )
    assert cached["ok"] is False and cached["problems"] == ["Thiếu dữ liệu"]
    assert capped_trace.stats["critic_rounds"] == 2
    capped_client.chat.completions.create.assert_not_awaited()

    repaired_tools = NS(
        summarize=AsyncMock(return_value="fixed"),
        status=lambda: "status",
        last_page="",
        evidence="claim",
        latest_image=None,
        last_critic_rejection=rejection,
    )
    repaired_client = client_with(response(1, "verdict", {"ok": True, "problems": []}))
    repaired = asyncio.run(
        review_finish(
            repaired_client,
            ["x/v-pro"],
            history,
            repaired_tools,
            capped_trace,
            time.monotonic() + 120,
        )
    )
    assert repaired["ok"] is True and capped_trace.stats["critic_rounds"] == 3
    repaired_client.chat.completions.create.assert_awaited_once()
    assert repaired_tools.last_critic_rejection is None


def test_parse_verdict_validation():
    def choice(name, raw):
        call = NS(function=NS(name=name, arguments=raw))
        return NS(message=NS(tool_calls=[call]))

    assert parse_verdict(choice("verdict", '{"ok":true,"problems":[]}')) == {
        "ok": True,
        "problems": [],
        "evidence": "",
    }
    rejected = parse_verdict(choice("other", '{"ok":true,"problems":[]}'))
    assert rejected is None
    assert parse_verdict(choice("verdict", '{"ok":"yes","problems":[]}')) is None
    assert parse_verdict(choice("verdict", '{"ok":false,"problems":[]}')) == {
        "ok": False,
        "problems": ["Chưa đạt yêu cầu kiểm tra độc lập."],
        "evidence": "",
    }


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


def test_tools_summarize_and_references(tmp_path):
    env = NS(exec=AsyncMock(return_value=OK))
    tools = Tools(env, History("Ghi /app/output/a.json", "files"))
    assert asyncio.run(tools.summarize(5)) == "ok"
    assert "pathlib" in env.exec.await_args.kwargs["command"]

    empty = Tools(NS(exec=AsyncMock(return_value=OK)), History("test", "files"))
    assert asyncio.run(empty.summarize(5)) == ""
    empty.env.exec.assert_not_awaited()

    big = NS(
        exec=AsyncMock(return_value=NS(return_code=0, stdout="x" * 9000, stderr=""))
    )
    survey = Tools(big, History("Đọc /app/files/a.pdf và /app/chia_se/b.csv", "files"))
    out = asyncio.run(references(survey, time.monotonic() + 120, None))
    command = big.exec.await_args.kwargs["command"]
    assert "/app/files" in command and "/app/chia_se" in command
    assert not survey.work_ok
    assert 0 < len(out) <= 5600
