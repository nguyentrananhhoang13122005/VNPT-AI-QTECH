"""Fixed synthetic fixtures. No Docker, grader, team key, live app or model."""

import asyncio
import json
import shlex
import subprocess
import sys
import time
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from harbor.models.agent.context import AgentContext
from openai import RateLimitError

from harness.agent import BaselineAgent, IncompleteTrial, completion, rate_limit_delay
from harness.context import History
from harness.contracts import VERIFY, constraints, expected_files
from harness.gateway import ALLOWED, BASE_URL, check_gateway, client_for, redact
from harness.tools import Desktop, Tools, View, Web, gui_command, schemas, view_command
from harness.trajectory import Trace
from harness.workspace import INSTALL_EXCEL, WORK, roots_for, web_command, work_command
from scripts.report import inspect_trial

URL = "http://shop.local:8080/admin"
MODELS = sorted(ALLOWED)
OK = NS(stdout="OK", stderr="", return_code=0)
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a4KcAAAAASUVORK5CYII="


def run(tools, name, **data):
    return asyncio.run(tools.run(name, json.dumps(data), 60))[1]


@pytest.mark.parametrize(
    "url,models",
    [
        ("https://example.org/v1", MODELS),
        (BASE_URL + ".invalid", MODELS),
        (BASE_URL, MODELS + ["other/v-pro"]),
        (BASE_URL, []),
        (BASE_URL, MODELS * 2),
    ],
)
def test_gateway_denies(url, models):
    with pytest.raises(ValueError):
        client_for(url, models, "dummy")


def test_gateway_ok():
    check_gateway(BASE_URL, MODELS)
    with pytest.raises(ValueError):
        client_for(BASE_URL, MODELS, "")

    async def test():
        async with client_for(BASE_URL, MODELS, "dummy") as client:
            assert str(client.base_url).rstrip("/") == BASE_URL

    asyncio.run(test())
    assert "dummy-value" not in redact("Bearer dummy-value session=dummy-value", None)


@pytest.mark.parametrize(
    "url",
    [
        "http://erp.local:8080/other",
        "http://shop.local:80",
        "https://example.org",
        "http://shop.local:8080.example.org/",
        "http://gui.local:8000/",
    ],
)
def test_web_is_bound_to_task(url):
    with pytest.raises(ValueError):
        web_command(Web(url=url), URL)
    with pytest.raises(ValueError):
        web_command(Web(url=URL, save="/app/files/source.html"), URL)


@pytest.mark.parametrize("mode", ["files", "web", "http_gui", "x11"])
def test_issued_tools(mode):
    specs, _ = schemas(mode)
    assert "shell" not in specs
    assert ("web" in specs) == (mode == "web")
    assert ("desktop" in specs) == (mode in ("x11", "http_gui"))


@pytest.mark.parametrize("args", [{}, {"source": ""}, {"source": "openpyxl"}])
def test_excel_install_uses_only_fixed_command(args):
    env = NS(exec=AsyncMock(return_value=OK))
    tools = Tools(env, History("xlsx", "files"))
    assert run(tools, "install_excel", **args)
    assert run(tools, "install_excel")
    env.exec.assert_awaited_once()
    assert shlex.split(env.exec.await_args.kwargs["command"]) == [
        "bash",
        "-o",
        "pipefail",
        "-c",
        INSTALL_EXCEL,
    ]


def test_excel_install_denies_other_packages():
    env = NS(exec=AsyncMock(return_value=OK))
    tools = Tools(env, History("xlsx", "files"))
    assert not run(tools, "install_excel", source="other")
    assert not run(tools, "install_excel", package="other")
    env.exec.assert_not_awaited()


@pytest.mark.parametrize(
    "source",
    [
        "exec('foo')",
        "globals()",
        "import requests",
        "import subprocess",
        "import pathlib",
    ],
)
def test_work_validation(source):
    with pytest.raises((ValueError, TypeError)):
        work_command(source, roots_for(""))


def test_nested_import_feedback():
    assert work_command("def f():\n    import re", roots_for(""))
    with pytest.raises(TypeError, match="Dòng 2.*requests"):
        work_command("def f():\n    import requests", roots_for(""))


def test_work_safe_imports_and_open(tmp_path):
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    output = tmp_path / "out"
    temp = tmp_path / "temp"
    data = inputs / "demo.json"
    data.write_text('{"b": 2, "a": 1}', encoding="utf-8")
    roots = [str(output), str(temp), str(inputs)]
    code = (
        "import glob, json, math, os, re\n"
        "from decimal import Decimal, ROUND_CEILING\n"
        "from json import load\n"
        "from os.path import join\n"
        f"p=glob.glob({str(inputs / '*.json')!r})[0]\n"
        "with open(p, encoding='utf-8') as f: d=json.load(f)\n"
        "print(sorted(keys(d)), math.ceil(1.2), "
        "int(Decimal('1.1').quantize(Decimal('1'), rounding=ROUND_CEILING)))\n"
        "print(os.path.isfile(p), os.path.exists(p), bool(re.search('demo', p)))\n"
        "print(os.path.getsize(p) == os.stat(p).st_size > 0)\n"
    )
    cmd = shlex.split(work_command(code, roots))
    r = subprocess.run(
        [sys.executable, *cmd[1:]],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 0, r.stderr
    assert "['a', 'b'] 2 2" in r.stdout and "True True True" in r.stdout
    with pytest.raises(TypeError):
        work_command("import requests", roots)
    for bad in (f"open({str(tmp_path / 'outside')!r})", "open('/app/.session')"):
        cmd = shlex.split(work_command(bad, roots))
        r = subprocess.run(
            [sys.executable, *cmd[1:]],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        assert r.returncode == 1 and "ValueError" in r.stderr
    cmd = shlex.split(work_command("print(pdf('http://x.test/a.pdf'))", roots))
    r = subprocess.run(
        [sys.executable, *cmd[1:]],
        check=False,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert r.returncode == 1 and "URL" in r.stderr


def test_web_save_relative_uses_scratch():
    cmd = shlex.split(web_command(Web(url=URL, save="page.html"), URL))
    assert json.loads(cmd[-1])["save"] == "/tmp/qtech/page.html"


@pytest.mark.parametrize(
    "path",
    [
        "/tests/demo.pdf",
        "/app/.session",
        "/app/.gui_token",
        "/app/output/../files/demo.png",
        "/tmp/random.jpg",
        "/app/backup/demo.jpg",
    ],
)
def test_view_restrictions(path):
    with pytest.raises(ValueError):
        view_command(View(path=path))


def test_fixed_data_transform(tmp_path):
    # Only this constant fixture is executed. No model-generated source on the host.
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    (inputs / "data.txt").write_text("12\n14", encoding="utf8")
    output = tmp_path / "out"
    roots = [str(output), str(tmp_path / "temp"), str(inputs)]
    fixture = (
        "save("
        + repr(str(output / "result.txt"))
        + ", str(sum(map(int,text("
        + repr(str(inputs / "data.txt"))
        + ").splitlines()))))"
    )
    cmd = shlex.split(work_command(fixture, roots))
    assert cmd[0:3] == ["python3", "-I", "-c"] and cmd[3] == WORK
    subprocess.run([sys.executable, *cmd[1:]], check=True, timeout=10)
    assert (output / "result.txt").read_text() == "26"
    for code in (
        "save(" + repr(str(inputs / "data.txt")) + ",'bad')",
        "text(" + repr(str(tmp_path / "not-an-input")) + ")",
    ):
        r = subprocess.run(
            [sys.executable, "-I", "-c", WORK, cmd[4], code],
            capture_output=True,
            check=False,
            timeout=10,
        )
        assert r.returncode == 1 and b"ValueError" in r.stderr
    assert (inputs / "data.txt").read_text() == "12\n14"


def test_web_explicit_write_requires_a_write():
    env = NS(exec=AsyncMock(return_value=OK))
    t = Tools(env, History("Hãy cập nhật giá trên " + URL, "web"))
    assert run(t, "web", url=URL)
    assert not run(t, "finish", evidence="only read")
    assert run(t, "web", url=URL, method="POST")
    assert not run(t, "finish", evidence="pending confirmation")
    assert run(t, "web", url=URL)
    assert run(t, "finish", evidence="written and checked")
    assert env.exec.await_count == 3

    plain = Tools(env, History(URL, "web"))
    assert run(plain, "web", url=URL)
    assert run(plain, "finish", evidence="read only task")


def test_web_confirm_write():
    env = NS(exec=AsyncMock(return_value=OK))
    t = Tools(env, History(URL, "web"))
    assert not run(t, "web", url=URL, method="POST")
    assert run(t, "web", url=URL)
    assert run(t, "web", url=URL, method="POST", form={"v": "1"})
    assert not run(t, "finish", evidence="should wait")
    assert not run(t, "web", url=URL, method="POST")
    assert run(t, "web", url=URL)
    assert run(t, "finish", evidence="seen")
    assert env.exec.await_count == 3
    assert all(r.kwargs["cwd"] == "/app" for r in env.exec.await_args_list)


@pytest.mark.parametrize("mode", ["http_gui", "x11"])
def test_desktop_needs_fresh_confirmation(mode):
    env = NS(
        exec=AsyncMock(
            return_value=NS(stdout="warning\n" + PNG, return_code=0, stderr=None)
        )
    )
    t = Tools(env, History("form", mode))
    assert not run(t, "desktop", action="click", x=30, y=72)
    assert run(t, "desktop", action="screenshot")
    assert not run(t, "finish", evidence="image only")
    assert run(t, "desktop", action="click", x=30, y=72)
    assert not run(t, "desktop", action="click", x=30, y=72)
    assert not run(t, "finish", evidence="need new screen")
    assert run(t, "desktop", action="screenshot")
    assert run(t, "finish", evidence="observed saved state")
    assert env.exec.await_count == 3
    assert json.loads(
        shlex.split(gui_command("http_gui", Desktop(action="scroll")))[-1]
    ) == {"type": "scroll", "x": 640, "y": 360, "dy": 3}


def test_unexpected_environment_error_propagates():
    t = Tools(
        NS(exec=AsyncMock(side_effect=RuntimeError("environment down"))),
        History("file", "files"),
    )
    with pytest.raises(RuntimeError, match="environment down"):
        run(t, "work", source="print(1)")


def test_deadline_no_request(tmp_path):
    history = History("test", "files")
    trace = Trace(tmp_path, AgentContext(), "test", "dummy-token")
    assert (
        asyncio.run(
            completion(None, MODELS, history, None, trace, time.monotonic() + 1, 0, 0)
        )
        is None
    )
    assert trace.stats["calls"] == 0


def test_rate_limit_delay():
    with patch("harness.agent.random.uniform", return_value=2.0):
        assert rate_limit_delay({}, 0) == 17.0
        assert rate_limit_delay({}, 1) == 47.0
        assert rate_limit_delay({}, 2) == 47.0
        assert rate_limit_delay({"retry-after": "invalid"}, 0) == 17.0
        assert rate_limit_delay({"retry-after": "7"}, 0) == 7.0
    with patch("harness.agent.time.time", return_value=60):
        headers = {"retry-after": "Thu, 01 Jan 1970 00:02:00 GMT"}
        assert rate_limit_delay(headers, 0) == 60


@pytest.mark.parametrize(
    "reason,wait,expected_sleeps,expect_raise",
    [
        ("Rate limit exceeded", 21, [21, 21, 21, 21], True),
        ("Rate limit exceeded", 200, [], False),
        ("insufficient quota", 1, [], True),
    ],
)
def test_gateway_retry_respects_deadline_and_quota(
    reason, wait, expected_sleeps, expect_raise
):
    response = httpx.Response(
        429, request=httpx.Request("POST", BASE_URL), headers={"Retry-After": str(wait)}
    )
    create = AsyncMock(side_effect=RateLimitError(reason, response=response, body=None))
    client = NS(chat=NS(completions=NS(create=create)))
    trace = NS(stats={"tokens": 0, "retries": 0})

    async def call():
        return await completion(
            client,
            MODELS,
            History("test", "files"),
            NS(schemas=[]),
            trace,
            time.monotonic() + 120,
            0,
            0,
        )

    with patch("harness.agent.asyncio.sleep", new_callable=AsyncMock) as sleep:
        if expect_raise:
            with pytest.raises(RateLimitError):
                asyncio.run(call())
        else:
            assert asyncio.run(call()) is None
    assert [c.args[0] for c in sleep.await_args_list] == expected_sleeps
    assert create.await_count == len(expected_sleeps) + 1
    assert trace.stats["retries"] == len(expected_sleeps)
    assert trace.stats.get("retry_reasons", {}).get("http_429", 0) == len(
        expected_sleeps
    )
    assert trace.stats.get("retry_wait_seconds", 0) == sum(expected_sleeps)


def test_unfinished_not_success(tmp_path, monkeypatch):
    monkeypatch.setenv("VNPTAI_MODELS", ",".join(MODELS))
    agent = BaselineAgent(logs_dir=tmp_path)
    connection = NS(resolved_base_url=BASE_URL, api_key="dummy-token")
    with (
        patch.object(BaselineAgent, "model_connection", connection),
        patch("harness.agent.solve", AsyncMock(return_value="deadline")),
        pytest.raises(IncompleteTrial, match="deadline"),
    ):
        asyncio.run(agent.run("test", None, AgentContext()))
    assert json.loads((tmp_path / "metrics.json").read_text())["state"] == "deadline"


def test_missing_response_id(tmp_path):
    t = Trace(tmp_path, AgentContext(), "test", "dummy-token")
    with pytest.raises(ValueError, match="response_id"):
        t.record(NS(choices=[], usage=None, id=None), MODELS[0])
    assert t.stats["missing_usage"] == 1
    assert (
        json.loads((tmp_path / "trajectory.json").read_text())["steps"][-1]["extra"][
            "response_id"
        ]
        is None
    )


def test_only_published_result(tmp_path):
    assert inspect_trial(tmp_path)["reward"] is None
    result = {"task_name": "demo", "verifier_result": {"rewards": {"reward": 0.6}}}
    (tmp_path / "result.json").write_text(json.dumps(result), encoding="utf8")
    assert inspect_trial(tmp_path)["reward"] == 0.6


def test_field_extraction():
    path = "/app/output/answer.json"
    text = (
        path + '\n```json\n{"items":[{"id":"..."}],"info":{},"total":<số nguyên>}\n```'
    )
    assert constraints(text, [path])[path]["fields"] == {
        "items": "array",
        "info": "object",
        "total": "integer",
    }
    assert not constraints(path + '\n```json\n{"ID-...":{"status":"..."}}\n```', [path])
    assert expected_files("Ghi /app/output/file.csv.") == ["/app/output/file.csv"]


@pytest.mark.parametrize(
    "content,valid",
    [
        ('{"x":1,"ids":[]}', True),
        ('{"x":true,"ids":[]}', False),
        ('{"x":0}', False),
        ('{"x":0,"ids":{}}', False),
        ('{"x":1e999,"ids":[]}', False),
    ],
)
def test_json_fields(tmp_path, content, valid):
    file = tmp_path / "result.json"
    file.write_text(content, encoding="utf8")
    code = VERIFY.replace("'/app/output'", repr(str(tmp_path.resolve())))
    rules = {str(file): {"fields": {"x": "integer", "ids": "array"}}}
    result = subprocess.run(
        [
            sys.executable,
            "-X",
            "utf8",
            "-c",
            code,
            json.dumps([str(file)]),
            json.dumps(rules),
        ],
        capture_output=True,
        check=False,
    )
    assert (result.returncode == 0) == valid


def test_read_only_task_refuses_writes():
    with pytest.raises(ValueError, match="tra cứu"):
        web_command(Web(url=URL, method="POST"), "Chỉ được tra cứu tại " + URL)


def test_web_verification_per_service():
    env = NS(exec=AsyncMock(return_value=OK))
    mail = "http://mail.local:8080/mail"
    t = Tools(env, History(URL + " " + mail, "web"))
    assert run(t, "web", url=URL)
    assert not run(t, "web", url=mail, method="POST")
    assert run(t, "web", url=URL, method="POST")
    assert run(t, "web", url=mail)
    assert not run(t, "finish", evidence="wrong service")
    assert run(t, "web", url=URL)
    assert run(t, "finish", evidence="checked service")


def test_gui_navigation_scope():
    for mode in ("http_gui", "x11"):
        assert gui_command(mode, Desktop(action="key", key="ctrl+a"))
        assert gui_command(mode, Desktop(action="type", text="Nội dung tiếng Việt"))
        with pytest.raises(ValueError):
            gui_command(mode, Desktop(action="type", text="https://example.org/"))
        with pytest.raises(ValueError):
            gui_command(mode, Desktop(action="key", key="Ctrl+L"))
