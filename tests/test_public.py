"""Regression checks for the public-run tools. Synthetic fixtures only."""

import asyncio
import gzip
import json
import shlex
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock

import pytest
from track2 import pack

from harness.agent import references
from harness.context import History, model_messages
from harness.tools import Tools, Web
from harness.trajectory import atomic
from harness.workspace import web_command, work_command

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from public_batch import summary, validate_zip

URL = "http://shop.local:8080/admin"
OK = NS(return_code=0, stdout="ok", stderr="")
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a4KcAAAAASUVORK5CYII="


def tool(t, name, **kwargs):
    return asyncio.run(t.run(name, json.dumps(kwargs), 50))


def test_locked_log(monkeypatch, tmp_path):
    normal = Path.replace
    attempts = []

    def busy(self, target):
        attempts.append(target)
        if len(attempts) == 1:
            raise PermissionError
        return normal(self, target)

    monkeypatch.setattr(Path, "replace", busy)
    path = tmp_path / "result.json"
    atomic(path, {"ok": True}, None)
    assert len(attempts) == 2 and json.loads(path.read_bytes()) == {"ok": True}


def test_pages_checks_all_origins_first():
    t = Tools(NS(exec=AsyncMock(return_value=OK)), History(URL, "web"))
    assert not tool(t, "pages", urls=[URL, "https://example.org"])[1]
    t.env.exec.assert_not_awaited()
    assert tool(t, "pages", urls=[URL, URL + "/detail"])[1]
    assert t.env.exec.await_count == 2
    assert not tool(t, "web", url=URL, method="POST", verify_url=URL + "/other")[1]
    assert t.env.exec.await_count == 2
    assert tool(t, "web", url=URL, method="POST", verify_url=URL + "/detail")[1]
    assert t.env.exec.await_count == 4 and t.pending_web is None
    assert URL + "/detail" in t.env.exec.await_args.kwargs["command"]
    with pytest.raises(ValueError):
        web_command(Web(url=URL, method="POST", offset=15), URL)


def test_fill_requires_observation_and_confirmation():
    t = Tools(
        NS(exec=AsyncMock(return_value=NS(return_code=0, stdout=PNG, stderr=""))),
        History("form", "x11"),
    )
    fields = [{"x": 10, "y": 20, "text": "abc"}, {"x": 30, "y": 20, "text": "123"}]
    assert not tool(t, "fill", fields=fields)[1]
    assert tool(t, "desktop", action="screenshot")[1]
    assert not tool(t, "fill", fields=[{**fields[0], "text": "https://example.org"}])[1]
    assert tool(t, "fill", fields=fields)[1]
    assert not tool(t, "finish", evidence="test")[1]
    assert tool(t, "desktop", action="screenshot")[1]
    assert tool(t, "finish", evidence="test")[1]


def test_gallery_messages():
    t = Tools(
        NS(exec=AsyncMock(return_value=NS(return_code=0, stdout=PNG, stderr=""))),
        History("pics", "files"),
    )
    images, ok = tool(t, "gallery", paths=["/app/files/a.png", "/app/files/b.png"])
    assert ok and len(images) == 2
    req = model_messages([{"role": "tool", "tool_call_id": "x", "content": images}])
    assert req[0]["tool_call_id"] == "x" and isinstance(req[0]["content"], str)
    assert req[1]["role"] == "user" and len(req[1]["content"]) == 3


def test_reference_read_does_not_finish():
    t = Tools(
        NS(exec=AsyncMock(return_value=OK)), History("/app/files/doc.pdf", "files")
    )
    assert asyncio.run(references(t, time.monotonic() + 120, None)) == "ok"
    assert not tool(t, "finish", evidence="test")[1]


def test_office_and_log_text(tmp_path):
    log = tmp_path / "service.gz"
    log.write_bytes(gzip.compress("dữ liệu".encode()))
    word = tmp_path / "a.docx"
    with zipfile.ZipFile(word, "w") as z:
        z.writestr(
            "word/document.xml",
            "<document><p><t>hello</t></p><p><t>world</t></p></document>",
        )
    source = f"assert text({str(log)!r})=='dữ liệu'\nassert docx({str(word)!r})=='hello\\nworld'"
    cmd = shlex.split(work_command(source, [str(tmp_path)]))
    subprocess.run([sys.executable, *cmd[1:]], check=True, timeout=10)


def test_kit_zip_and_status(tmp_path):
    job = tmp_path / "batch"
    trial = job / "demo__123"
    trial.mkdir(parents=True)
    assert summary(job, ["demo"])["completed"] == 0
    (trial / "result.json").write_text(
        '{"finished_at":"2026-12-22","task_name":"btc/demo"}'
    )
    assert summary(job, ["demo"])["completed"] == 1
    manifest = pack.build_manifest(
        job,
        team=None,
        batch_id="batch",
        release="public-100",
        harness_version="test",
        harbor_version="0.27.0",
    )
    archive = pack.write_zip(job, manifest, tmp_path / "batch.zip")
    assert validate_zip(archive, "batch") == pack.sha256(archive)
    with pytest.raises(ValueError):
        validate_zip(archive, "other")
    with zipfile.ZipFile(archive, "a") as z:
        z.writestr("extra", "unexpected")
    with pytest.raises(ValueError):
        validate_zip(archive, "batch")
