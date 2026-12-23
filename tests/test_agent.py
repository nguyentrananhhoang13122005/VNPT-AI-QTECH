"""Synthetic data only. Never execute model-generated commands on the host."""

import asyncio
import json
import shlex
import subprocess
import sys
import time
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from harbor.models.agent.context import AgentContext
from harbor.models.trajectories.trajectory import Trajectory

from harness.agent import BaselineAgent, fallback_model, pick, solve
from harness.context import History, model_messages, route
from harness.tools import (
    VERIFY,
    Desktop,
    Fill,
    Tools,
    View,
    expected_files,
    gui_command,
    view_command,
)
from harness.trajectory import Trace
from scripts.report import aggregate


@pytest.mark.parametrize(
    "text,mode",
    [
        ("DISPLAY=:99", "x11"),
        ("http://gui.local:8000", "http_gui"),
        ("http://mail.local:8080", "web"),
        ("foo.xlsx", "files"),
        ("Đọc /app/files/ghi.chu.local", "files"),
    ],
)
def test_route(text, mode):
    assert route(text) == mode


def test_harbor():
    assert not BaselineAgent.__abstractmethods__
    assert BaselineAgent.import_path() == "harness.agent:BaselineAgent"


def test_outputs():
    assert expected_files("không cần tệp trong /app/output/") == []
    assert expected_files(
        "/app/output/data.xlsx /app/output/abc/ /app/output/abc/"
    ) == ["/app/output/abc/", "/app/output/data.xlsx"]
    assert expected_files(
        "Không tạo /app/output/cam.csv; hãy ghi /app/output/answer.json"
    ) == ["/app/output/answer.json"]
    assert expected_files(
        "Không tạo /app/output/cam.csv, ghi /app/output/answer.json"
    ) == ["/app/output/answer.json"]
    assert expected_files(
        "Không tạo /app/output/cam.csv mà chỉ ghi /app/output/answer.json"
    ) == ["/app/output/answer.json"]
    assert expected_files("Không được tạo tệp ngoài /app/output/answer.json") == [
        "/app/output/answer.json"
    ]
    assert expected_files("Ví dụ: /app/output/demo.json") == []


def test_desktop():
    click = Desktop(action="click", x=1200, y=770)
    assert "DISPLAY=:99" in gui_command("x11", click)
    with pytest.raises(ValueError):
        gui_command("http_gui", click)
    assert "gui.local" in gui_command("http_gui", Desktop(action="screenshot"))
    with pytest.raises(ValueError):
        gui_command("x11", Desktop(action="drag", x=-3, y=0))
    with pytest.raises(ValueError):
        view_command(View(path="/tmp/../etc/test"))
    assert "pdftoppm" in view_command(View(path="/app/files/ảnh 1.pdf"))
    x11_wait = gui_command("x11", Desktop(action="wait", amount=2))
    assert "sleep 2" in x11_wait and "xdotool" not in x11_wait
    http_wait = gui_command("http_gui", Desktop(action="wait", amount=2))
    parts = shlex.split(http_wait)
    assert json.loads(parts[-1]) == {"type": "wait", "seconds": 2}
    assert "act['type'] == 'wait'" in parts[3]
    with pytest.raises(ValueError):
        gui_command("x11", Desktop(action="wait", amount=0))


def test_http_gui_payloads():
    def payload(action):
        return json.loads(shlex.split(gui_command("http_gui", action))[-1])

    assert payload(Desktop(action="screenshot")) == {"type": "screenshot"}
    assert payload(Desktop(action="click", x=10, y=20)) == {
        "type": "click",
        "x": 10,
        "y": 20,
    }
    assert payload(Desktop(action="double_click", x=11, y=21)) == {
        "type": "double_click",
        "x": 11,
        "y": 21,
    }
    assert payload(Desktop(action="drag", x=1, y=2, end_x=3, end_y=4)) == {
        "type": "drag",
        "x": 1,
        "y": 2,
        "to_x": 3,
        "to_y": 4,
    }
    assert payload(Desktop(action="type", text="abc")) == {
        "type": "type",
        "text": "abc",
    }
    assert payload(Desktop(action="scroll", amount=-4)) == {
        "type": "scroll",
        "x": 640,
        "y": 360,
        "dy": -4,
    }
    assert payload(Desktop(action="scroll", x=5, y=6, amount=7)) == {
        "type": "scroll",
        "x": 5,
        "y": 6,
        "dy": 7,
    }
    assert payload(Desktop(action="key", key="ctrl+a")) == {
        "type": "key",
        "keys": ["ctrl", "a"],
    }
    assert payload(Desktop(action="key", key="Next")) == {
        "type": "key",
        "keys": ["pagedown"],
    }
    assert payload(Desktop(action="key", key="ctrl+plus")) == {
        "type": "key",
        "keys": ["ctrl", "shift", "="],
    }
    assert payload(Desktop(action="scroll", y=7, amount=2)) == {
        "type": "scroll",
        "x": 640,
        "y": 7,
        "dy": 2,
    }
    with pytest.raises(ValueError):
        gui_command("http_gui", Desktop(action="scroll", x=1280, amount=2))
    with pytest.raises(ValueError):
        gui_command("http_gui", Desktop(action="key", key="ctrl+shift+c"))
    assert "Next" in gui_command("x11", Desktop(action="key", key="next"))
    filled = payload(
        Fill(fields=[{"x": 1, "y": 2, "text": "A"}, {"x": 3, "y": 4, "text": "B"}])
    )
    assert filled == [
        {"type": "click", "x": 1, "y": 2},
        {"type": "key", "keys": ["ctrl", "a"]},
        {"type": "type", "text": "A"},
        {"type": "click", "x": 3, "y": 4},
        {"type": "key", "keys": ["ctrl", "a"]},
        {"type": "type", "text": "B"},
    ]
    with pytest.raises(ValueError):
        gui_command("files", Fill(fields=[{"x": 1, "y": 2, "text": "A"}]))


def test_desktop_guard_breaks_click_loops():
    h = History("d?", "http_gui")
    click = json.dumps({"action": "click", "x": 275, "y": 439})
    back = json.dumps({"action": "key", "key": "alt+Left"})
    zoom = json.dumps({"action": "key", "key": "ctrl+-"})
    scroll = json.dumps({"action": "scroll", "amount": 5})
    for _ in range(3):
        assert h.guard("desktop", click)
        assert h.guard("desktop", back)
    assert not h.guard("desktop", click)
    assert h.repeat_blocks == 1
    for _ in range(5):
        assert h.guard("desktop", zoom)
        assert h.guard("desktop", scroll)


def test_pages_guard_limits_same_url():
    h = History("đề", "web")
    raw = json.dumps({"urls": ["http://shop.local:8080/erp?m=ton-kho"]})
    assert h.guard("pages", raw)
    assert h.guard("pages", raw)
    assert not h.guard("pages", raw)
    assert "ton-kho" in h.block_message


def test_work_blocks_open_on_pdf():
    h = History("đề", "web")
    raw = json.dumps(
        {"source": "open('/app/files/thong_bao_gia/thong_bao.pdf').read()"}
    )
    assert not h.guard("work", raw)
    assert "pdf(path)" in h.block_message


def test_work_file_guard_limits_repeats():
    h = History("đề", "web")
    for i in range(8):
        raw = json.dumps(
            {"source": f"# {i}\nprint(open('/tmp/qtech/app.js').read()[:100])"}
        )
        assert h.guard("work", raw)
    raw = json.dumps({"source": "# 8\nprint(open('/tmp/qtech/app.js').read()[:100])"})
    assert not h.guard("work", raw)
    assert "app.js" in h.block_message


def test_work_pdf_guard_limits_repeats():
    h = History("đề", "web")
    for i in range(4):
        src = json.dumps({"source": f"print(pdf('/app/files/a.pdf')[:{i + 1}])"})
        assert h.guard("work", src)
    blocked = json.dumps({"source": "print(pdf('/app/files/a.pdf')[:9])"})
    assert not h.guard("work", blocked)
    assert "PDF" in h.block_message


def test_web_get_guard_blocks_unchanged_repeats():
    h = History("đề", "web")
    read = json.dumps(
        {"url": "http://shop.local:8080/api/v1/products?supplier=NCC-347"}
    )
    assert h.guard("web", read)
    assert h.guard("web", read)
    assert not h.guard("web", read)
    assert "GET" in h.block_message
    assert h.guard(
        "web",
        json.dumps(
            {
                "url": "http://shop.local:8080/api/v1/products/SP1/price",
                "method": "POST",
            }
        ),
    )
    assert h.guard("web", read)


def test_history():
    h = History("đề", "files")
    h_web = History("đề", "web")
    for prefix in ("a", "b", "c"):
        key = json.dumps(
            {"urls": ["u1", "u2"], "save_prefix": prefix}, ensure_ascii=False
        )
        assert h_web.guard("pages", key) == (prefix != "c")
    assert h_web.repeat_blocks == 1
    for i in range(15):
        h.groups.append(
            [
                {"role": "assistant", "content": None, "tool_calls": [{"id": str(i)}]},
                {
                    "role": "tool",
                    "tool_call_id": str(i),
                    "content": [{"type": "image_url"}],
                },
            ]
        )
    h.compact = True
    messages = h.messages(55, 50)
    assert messages[1]["content"] == "đề"
    assert (
        messages[-1]["role"] == "user" and "Môi trường files" in messages[-1]["content"]
    )
    assert [m["tool_call_id"] for m in messages if m["role"] == "tool"] == [
        str(i) for i in range(9, 15)
    ]
    assert sum(isinstance(m["content"], list) for m in messages) == 1
    for i in range(2, len(messages) - 1, 2):
        assert messages[i]["tool_calls"][0]["id"] == messages[i + 1]["tool_call_id"]

    sent = model_messages(messages)
    assert len(sent) == len(messages)
    assert sent[-1]["role"] == "user" and isinstance(sent[-1]["content"], list)
    assert sent[-1]["content"][1] == {"type": "image_url"}
    assert sent[-1]["content"][-1]["type"] == "text"
    assert sent[-2]["role"] == "tool" and isinstance(sent[-2]["content"], str)
    merged = model_messages(
        [
            {"role": "user", "content": "một"},
            {"role": "user", "content": "hai"},
        ]
    )
    assert merged == [{"role": "user", "content": "một\n\nhai"}]


def response(i, name, raw):
    f = NS(name=name, arguments=raw)
    m = NS(content=None, tool_calls=[NS(id=f"c{i}", function=f)])
    return NS(
        id=f"r{i}",
        choices=[NS(message=m, finish_reason="tool_calls")],
        usage=NS(
            prompt_tokens=10,
            completion_tokens=5,
            prompt_tokens_details=NS(cached_tokens=2),
        ),
    )


def test_solve(tmp_path):
    env = NS(exec=AsyncMock(return_value=NS(stdout="ok", stderr="", return_code=0)))
    ctx = AgentContext()
    trace = Trace(tmp_path, ctx, "test", "not-a-real-key")
    client = NS(
        chat=NS(
            completions=NS(
                create=AsyncMock(
                    side_effect=[
                        response(1, "finish", '{"evidence":"too early"}'),
                        response(2, "work", '{"source":"test not-a-real-key"}'),
                        response(3, "work", '{"source":"print(1)"}'),
                        response(4, "finish", '{"evidence":"verified"}'),
                        response(5, "verdict", '{"ok":true,"problems":[]}'),
                    ]
                )
            )
        )
    )
    state = asyncio.run(
        solve(
            client,
            ["v-swift"],
            "file /app/output/test.csv",
            env,
            trace,
            time.monotonic() + 120,
        )
    )
    assert state == "finished" and trace.stats["finish_rejections"] == 1
    assert trace.stats["critic_calls"] == 1 and trace.stats["critic_rounds"] == 1
    assert trace.stats["critic_rejects"] == 0 and trace.stats["critic_errors"] == 0
    assert (
        ctx.n_input_tokens == 50
        and ctx.n_output_tokens == 25
        and ctx.n_cache_tokens == 10
    )
    assert ctx.model_usage["v-swift"].n_input_tokens == 50
    raw = (tmp_path / "trajectory.json").read_text(encoding="utf8")
    assert "not-a-real-key" not in raw
    steps = Trajectory.model_validate_json(raw).steps
    assert len(steps) == 6 and steps[-1].extra["kind"] == "critic"
    assert env.exec.await_count == 3


def test_view_guard_limits_pdf():
    tools = Tools(NS(), History("doc", "files"))
    for _ in range(6):
        assert tools.guard_view(View(path="/app/files/a.pdf", page=2)) is None
    assert "pdf" in tools.guard_view(View(path="/app/files/a.pdf", page=2))
    assert tools.guard_view(View(path="/app/files/a.pdf", page=3)) is None


def test_repeat_failure():
    env = NS(exec=AsyncMock(side_effect=TimeoutError))
    tools = Tools(env, History("http://shop.local:8080/admin", "web"))
    env.exec.side_effect = [NS(return_code=0, stdout="OK", stderr=""), TimeoutError]
    assert asyncio.run(tools.run("web", '{"url":"http://shop.local:8080/admin"}', 10))[
        1
    ]
    for _ in range(2):
        assert not asyncio.run(
            tools.run(
                "web", '{"url":"http://shop.local:8080/orders","method":"POST"}', 10
            )
        )[1]
    assert env.exec.await_count == 2
    assert not asyncio.run(tools.run("unknown", "{}", 10))[1]


@pytest.mark.parametrize(
    "name,data,expected",
    [
        ("x.json", '{"k":1,"k":2}', False),
        ("x.json", '{"t":"đúng"}', True),
        ("x.json", '{"t":NaN}', False),
        ("x.csv", "a,b\n1", False),
        ("x.csv", "a,b\n1,2", True),
        ("x.xlsx", "bad", False),
    ],
)
def test_verifier(tmp_path, name, data, expected):
    f = tmp_path / name
    f.write_text(data, encoding="utf8")
    # Execute only the fixed verifier with a test-only root, never a tool request.
    code = VERIFY.replace("'/app/output'", repr(str(tmp_path.resolve())))
    result = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code, json.dumps([str(f)])],
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) == expected


def test_budget_and_route():
    assert pick(["x/v-flash", "x/v-pro"], 1, 2, "files", 100) == ("x/v-pro", True)
    assert pick(["x/v-swift"], 0, 0, "web", 100) == ("x/v-swift", True)
    assert pick(["x/v-flash", "x/v-pro"], 0, 0, "files", 100) == ("x/v-pro", False)
    assert pick(["x/v-flash", "x/v-pro"], 0, 0, "files", 1200) == ("x/v-pro", True)
    assert pick(["x/v-flash", "x/v-pro"], 0, 0, "http_gui", 10) == ("x/v-pro", True)
    assert pick(["x/v-flash", "x/v-pro"], 0, 0, "x11", 10) == ("x/v-pro", True)
    assert fallback_model(["p/v-pro", "p/v-flash"], "p/v-pro") == "p/v-flash"
    assert fallback_model(["p/v-pro", "p/v-swift", "p/v-flash"], "p/v-pro") == (
        "p/v-swift"
    )
    assert fallback_model(["p/v-pro"], "p/v-pro") == ""


def test_report():
    row = {
        "task": "demo",
        "reward": 1,
        "tokens": 50,
        "missing_usage": 0,
        "seconds": 2,
        "trace_ok": True,
        "state": "finished",
    }
    out = aggregate([row, row, row, {**row, "task": "public", "reward": None}])
    assert out["passed_3_of_3"] == 1 and out["graded"] == 3
    assert "tokens_per_full_reward" not in out
