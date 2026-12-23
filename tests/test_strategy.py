"""Synthetic, offline, task-independent checks for the public agent."""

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

from harness.agent import solve
from harness.context import History
from harness.contracts import constraints, expected_files
from harness.tools import Tools
from harness.trajectory import Trace
from harness.workspace import roots_for, work_command
from scripts.report import aggregate, inspect_trial

URL = "http://shop.local:8080/admin"
OK = NS(return_code=0, stdout="ok", stderr="")


def tool(t, name, **args):
    return asyncio.run(t.run(name, json.dumps(args), 50))


def test_group_downloads_and_checkpoints():
    env = NS(exec=AsyncMock(return_value=OK))
    tools = Tools(env, History(URL, "web"))
    urls = [URL, URL + "/2"]
    assert not tool(tools, "pages", urls=urls, save_prefix="../bad")[1]
    assert not tool(tools, "pages", urls=[URL, URL], save_prefix="one")[1]
    env.exec.assert_not_awaited()
    assert tool(tools, "pages", urls=urls, save_prefix="data")[1]
    assert env.exec.await_count == 2
    for i, call in enumerate(env.exec.await_args_list, 1):
        cmd = shlex.split(call.kwargs["command"])[-1]
        args = json.loads(shlex.split(cmd)[-1])
        assert args["save"] == f"/tmp/qtech/data_{i}" and args["method"] == "GET"
        assert args["save"] in tools.status()
    assert tool(tools, "web", url=URL, method="POST")[1]
    assert "chưa xác minh" in tools.status()
    assert not tool(tools, "finish", evidence="uncertain")[1]
    assert tool(tools, "web", url=URL)[1] and "chưa xác minh" not in tools.status()
    assert env.exec.await_count == 4


def test_dynamic_workbook_constraint():
    text = (
        "File nguồn `/app/chia_se/data.xlsx`. Không thêm sheet. "
        "Lưu kết quả vào `/app/output/ket_qua.xlsx`."
    )
    assert expected_files(text) == ["/app/output/ket_qua.xlsx"]
    assert constraints(text, expected_files(text)) == {
        "/app/output/ket_qua.xlsx": {"sheets_from": "/app/chia_se/data.xlsx"}
    }


def test_verified_write_refreshes_log():
    env = NS(exec=AsyncMock(return_value=OK))
    tools = Tools(env, History(URL, "web"))
    assert tool(tools, "web", url=URL)[1]
    assert tool(tools, "web", url=URL, method="POST", verify_url=URL)[1]
    assert tools.pending_web is None
    assert "chưa rõ" not in tools.status() and "đã GET xác minh" in tools.status()


def test_report_surfaces_critic_and_guard_metrics(tmp_path):
    folder = tmp_path / "demo__1"
    agent = folder / "agent"
    agent.mkdir(parents=True)
    (folder / "result.json").write_text(
        json.dumps({"task_name": "btc/demo"}), encoding="utf8"
    )
    (agent / "metrics.json").write_text(
        json.dumps(
            {
                "state": "finished",
                "calls": 5,
                "critic_rounds": 2,
                "critic_calls": 1,
                "critic_rejects": 1,
                "critic_errors": 0,
                "survey_chars": 300,
                "repeat_blocks": 2,
                "checks": 1,
                "finish_rejections": 3,
            }
        ),
        encoding="utf8",
    )
    row = inspect_trial(folder)
    assert row["critic_rounds"] == 2 and row["critic_rejects"] == 1
    assert row["finish_rejections"] == 3 and row["repeat_blocks"] == 2
    summary = aggregate([row, row])
    assert summary["critic_rounds"] == 4 and summary["critic_calls"] == 2
    assert summary["critic_rejects"] == 2 and summary["critic_errors"] == 0
    assert summary["survey_chars"] == 600 and summary["repeat_blocks"] == 4
    assert summary["checks"] == 2 and summary["finish_rejections"] == 6


def test_history_budget_and_group_order():
    h = History("test", "web")
    h.notes = "held facts"
    h.reference = "original conditions"
    for i in range(11):
        h.groups.append(
            [
                {"role": "assistant", "content": None, "tool_calls": [{"id": str(i)}]},
                {"role": "tool", "content": str(i) * 4000, "tool_call_id": str(i)},
            ]
        )
    regular = h.messages(500, 30000)
    assert all(
        regular[i]["tool_calls"][0]["id"] == regular[i + 1]["tool_call_id"]
        for i in range(2, len(regular) - 1, 2)
    )
    assert regular[-2]["content"] == "10" * 4000
    assert any("rút gọn" in m["content"] for m in regular[3::2])
    h.compact = True
    compact = h.messages(50, 510000)
    assert len(str(compact)) < len(str(regular))
    tail = compact[-1]["content"]
    assert all(x in tail for x in [f"{h.limit - 11} bước", "finish", "held facts"])
    assert "original conditions" in compact[1]["content"]
    assert h.groups[0][1]["content"] == "0" * 4000
    tight = h.messages(50, 600000)
    assert len(str(tight)) < len(str(compact))
    assert sum(m["role"] == "assistant" for m in tight) == 4
    assert "held facts" in tight[-1]["content"]


def test_identical_reads_warn_only_on_identical_results():
    h = History("test", "web")
    h.observe("web", '{"url":"a", "offset":0}', "data", True)
    h.observe("web", '{"offset":0,"url":"a"}', "data", True)
    assert h.repeated and "Lặp" in h.messages(300, 20)[-1]["content"]
    h.observe("web", '{"url":"a","offset":0}', "changed", True)
    assert not h.repeated
    h.observe("work", "{bad json", "invalid", False)
    assert "Sửa" in h.reminder
    assert not History("test", "web").repeated


@pytest.mark.parametrize(
    "source,help_text",
    [
        ("print(type(a))", "kind"),
        ("wb.save('x')", "save_book"),
        ("print(dir(x))", "keys"),
        ("import requests", "requests"),
    ],
)
def test_actionable_hints(source, help_text):
    with pytest.raises((ValueError, TypeError), match="Dòng 1.*" + help_text):
        work_command(source, roots_for(""))


def test_json_helpers(tmp_path):
    path = str(tmp_path / "out" / "new.json")
    program = f"p={path!r}\nsave_json(p,dict(code='001',items=[1]))\nd=load_json(p)\nassert kind(d)=='dict' and kind(d['items'])=='list' and d['code']=='001'"
    for source, expected in [(program, 0), (f"save_json({path!r},float('nan'))", 1)]:
        args = shlex.split(work_command(source, [str(tmp_path)]))
        out = subprocess.run(
            [sys.executable, *args[1:]], check=False, capture_output=True, timeout=10
        )
        assert out.returncode == expected
    assert json.loads((tmp_path / "out" / "new.json").read_text())["code"] == "001"


def test_no_phantom_finish_from_check():
    t = Tools(
        NS(exec=AsyncMock(return_value=OK)), History("/app/output/x.json", "files")
    )
    assert "Đủ cấu trúc" in asyncio.run(t.check_outputs(5))
    assert not tool(t, "finish", evidence="empty")[1]
    t.env.exec.side_effect = TimeoutError()
    assert "Chưa kiểm tra" in asyncio.run(t.check_outputs(5))


def test_repair_after_checkpoint_and_verify_again(tmp_path):
    question = "write /app/output/demo.json"
    trace = Trace(tmp_path, AgentContext(), question, None)
    bad = NS(return_code=1, stdout="missing_demo", stderr="")
    env = NS(exec=AsyncMock(side_effect=[bad, OK, OK, OK]))

    def response(n, name, args):
        call = NS(id=f"call{n}", function=NS(name=name, arguments=json.dumps(args)))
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

    create = AsyncMock(
        side_effect=[
            response(1, "work", {"source": "save_json('/app/output/demo.json',{})"}),
            response(2, "finish", {"evidence": "read back result"}),
            response(3, "verdict", {"ok": True, "problems": []}),
        ]
    )
    client = NS(chat=NS(completions=NS(create=create)))
    state = asyncio.run(
        solve(client, ["v-pro"], question, env, trace, time.monotonic() + 80)
    )
    assert state == "finished" and trace.stats["checks"] == 1
    first = create.await_args_list[0].kwargs["messages"]
    assert "missing_demo" in first[-1]["content"]
    assert trace.stats["critic_calls"] == 1 and trace.stats["critic_rounds"] == 1
    assert env.exec.await_count == 4
    commands = [call.kwargs["command"] for call in env.exec.await_args_list]
    assert commands[2] == commands[0]
    assert "pathlib" in commands[3]


def test_score_diagnostics_never_estimate_ungraded_accuracy():
    row = {
        "task": "demo",
        "state": "finished",
        "tokens": 10,
        "seconds": 4,
        "trace_ok": True,
        "missing_usage": 0,
        "reward": None,
    }
    public = aggregate([row] * 3)
    assert (
        not {"mean_reward", "stable_full_reward_rate", "tokens_per_full_reward"}
        & public.keys()
    )
    full = {**row, "reward": 1}
    mixed = aggregate([full, full, {**full, "reward": 0.25}])
    assert mixed["stable_full_reward_rate"] == 0 and mixed["mean_reward"] == 0.75
    assert mixed["tokens_per_full_reward"] == 15
    assert mixed["mean_tokens_on_full_reward"] == 10
    assert aggregate([full] * 3)["stable_full_reward_rate"] == 1
    assert aggregate([full, full, {**full, "version": "different"}])["triples"] == 0


def test_write_keeps_readback_and_outcome_separate():
    result = NS(return_code=0, stdout="HTTP 200\nok", stderr="")
    env = NS(exec=AsyncMock(return_value=result))
    h = History(URL, "web")
    tools = Tools(env, h)
    read = json.dumps({"url": URL})
    h.observe("web", read, "same", True)
    h.observe("web", '{"method":"POST"}', "HTTP 200", True)
    h.observe("web", read, "same", True)
    assert not h.repeated
    assert tool(tools, "web", url=URL)[1]
    assert tool(
        tools,
        "web",
        url=URL + "?q=private",
        method="POST",
        form={"content": "private"},
        verify_url=URL,
    )[1]
    assert "HTTP 200" in tools.status() and "private" not in tools.status()
    assert tools.pending_web is None
    assert env.exec.await_count == 3


def test_new_plan_is_bounded():
    h = History(URL, "web")
    signals = []
    for i in range(9):
        h.observe("work", "{}", "same", True)
        if h.replan:
            signals.append(i)
        h.groups.append([])
    assert signals == [1, 6]
