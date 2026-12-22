"""Exercise the handoff with synthetic jobs, without starting Harbor."""

import json
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import after_batch as queue

DONE = {
    "batch": "first",
    "stage": "Đã kiểm tra ZIP, chưa nộp",
    "completed": 2,
    "total": 2,
    "pending": [],
    "missing": [],
}
EXPECTED = ["alpha", "beta"]


def fixture(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf8")


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    kit = tmp_path / "kit"
    monkeypatch.setattr(queue, "ROOT", tmp_path)
    monkeypatch.setattr(queue, "KIT", kit)
    runner = Mock(return_value=0)
    monkeypatch.setattr(queue.runner, "main", runner)
    folder = tmp_path / ".local" / "queue" / "next"
    src = tmp_path / "src"
    src.mkdir()
    (src / "agent.py").write_text("frozen = True")
    req = queue.freeze(folder, src, "first", "next")
    (src / "agent.py").write_text("frozen = False")
    status = tmp_path / ".local" / "first" / "status.json"
    fixture(status, DONE)
    job = kit / "jobs" / "first"
    for name in EXPECTED:
        fixture(job / (name + "__0") / "result.json", {"finished_at": "now"})
    return folder, req, status, job, runner


@pytest.mark.parametrize(
    "change",
    [
        {"pending": ["beta"]},
        {"missing": ["alpha"]},
        {"batch": "other"},
        {"stage": "Tiếp tục bằng CLI của ban tổ chức"},
        {"completed": 1},
        {"stage": "Đóng gói ZIP gốc"},
        {"total": 3},
    ],
)
def test_predecessor_not_terminal(prepared, change):
    _, _, _, job, _ = prepared
    assert queue.decision("first", {**DONE, **change}, job, EXPECTED) == "waiting"


def test_predecessor_results_required(prepared):
    _, _, _, job, _ = prepared
    path = job / "beta__0" / "result.json"
    fixture(path, {})
    assert queue.decision("first", DONE, job, EXPECTED) == "waiting"
    fixture(
        path,
        {"finished_at": "now", "exception_info": {"exception_type": "IncompleteTrial"}},
    )
    assert queue.decision("first", DONE, job, EXPECTED) == "ready"
    fixture(job / "beta__1" / "result.json", {"finished_at": "now"})
    assert queue.decision("first", DONE, job, EXPECTED) == "waiting"


def test_handoff_once_from_pinned_source(prepared, monkeypatch):
    folder, req, status, job, runner = prepared
    fixture(status, {**DONE, "stage": "Chạy 100 bài public"})

    def finish(seconds):
        runner.assert_not_called()
        assert seconds > 0
        assert queue.read(folder / "queue.json")["state"] == "waiting"
        fixture(status, DONE)

    monkeypatch.setattr(queue.time, "sleep", finish)
    assert queue.watch(folder, req, EXPECTED) == 0
    runner.assert_called_once_with(
        ["next"], snapshot=folder / "harness", required_digest=req["source"]
    )
    assert queue.read(folder / "queue.json")["state"] == "completed"
    assert (folder / "harness" / "agent.py").read_text() == "frozen = True"
    (job.parent / "next").mkdir()
    assert queue.watch(folder, req, EXPECTED) == 0
    runner.assert_called_once()


@pytest.mark.parametrize(
    "cause", ["quota", "source_changed", "cancelled", "already_exists"]
)
def test_do_not_launch(prepared, cause):
    folder, req, _, job, runner = prepared
    if cause == "quota":
        fixture(
            job / "alpha__0" / "result.json",
            {
                "finished_at": "now",
                "exception_info": {"exception_message": "insufficient quota"},
            },
        )
    elif cause == "source_changed":
        (folder / "harness" / "agent.py").write_text("changed")
    elif cause == "cancelled":
        (folder / "cancel").touch()
    else:
        (queue.KIT / "batch_next.zip").touch()
    queue.watch(folder, req, EXPECTED)
    runner.assert_not_called()
    assert queue.read(folder / "queue.json")["state"] == cause


def test_worker_recovery_before_launch(prepared):
    folder, req, _, _, runner = prepared
    fixture(folder / "queue.json", {"pid": -1, "state": "waiting"})
    assert queue.watch(folder, req, EXPECTED) == 0
    runner.assert_called_once()


def test_runner_failure_is_visible(prepared):
    folder, req, _, _, runner = prepared
    runner.side_effect = RuntimeError("fixture")
    with pytest.raises(RuntimeError):
        queue.watch(folder, req, EXPECTED)
    assert queue.read(folder / "queue.json")["state"] == "failed"
    runner.assert_called_once()


def test_handoff_through_real_wrapper_with_fake_cli(tmp_path, monkeypatch):
    """Run the wrapper through pack with 100 synthetic results and no external calls."""
    runner = queue.runner
    kit = tmp_path / "kit"
    for module in (queue, runner):
        monkeypatch.setattr(module, "ROOT", tmp_path)
        monkeypatch.setattr(module, "KIT", kit)
    local = tmp_path / ".local"
    source = tmp_path / "harness"
    source.mkdir()
    (source / "agent.py").write_text("version=3")
    folder = local / "queue" / "next"
    req = queue.freeze(folder, source, "first", "next")
    (source / "agent.py").write_text("version=4")
    names = {f"sample{i}": {} for i in range(100)}

    def results(job):
        fixture(job / "config.json", {})
        for name in names:
            fixture(
                job / (name + "__test") / "result.json",
                {"finished_at": "done", "task_name": name},
            )

    results(kit / "jobs" / "first")
    fixture(local / "first" / "status.json", {**DONE, "total": 100, "completed": 100})
    commands = []

    def launch(cmd, cwd, env, stdout, stderr):
        assert cwd == kit
        assert Path(env["PYTHONPATH"]) == local / "next"
        assert (local / "next" / "harness" / "agent.py").read_text() == "version=3"
        assert cmd[1:3] == ["-m", "track2"]
        commands.append(cmd[3:])
        if cmd[3:5] == ["batch", "run"]:
            results(kit / "jobs" / "next")
        if cmd[3:5] == ["submit", "pack"]:
            job = kit / "jobs" / "next"
            manifest = runner.pack.build_manifest(
                job,
                team=None,
                batch_id="next",
                release="public-100",
                harness_version="test",
                harbor_version="0.27.0",
            )
            runner.pack.write_zip(job, manifest, kit / "batch_next.zip")
        return Mock(wait=Mock(return_value=0))

    monkeypatch.setattr(runner.subprocess, "Popen", launch)
    monkeypatch.setattr(runner, "check", Mock())
    monkeypatch.setattr(runner, "check_kernel", Mock())
    monkeypatch.setattr(runner.integrity, "load", lambda kit: {"public": names})
    monkeypatch.setattr(runner.cli, "team_env", lambda path: ("fake-key", "", ""))
    monkeypatch.setattr(runner.cli, "env_failures", lambda job: [])
    monkeypatch.setattr(runner.pack, "check_job", lambda *args: ([], []))
    monkeypatch.setattr(runner.pack, "find_secret", lambda *args: False)
    assert queue.watch(folder, req, names) == 0
    assert [x[:2] for x in commands] == [
        ["doctor"],
        ["batch", "run"],
        ["submit", "pack"],
    ]
    assert commands[1][2:] == [
        "--batch-id",
        "next",
        "--agent-import-path",
        "harness.agent:BaselineAgent",
        "-n",
        "1",
    ]
    assert queue.read(local / "next" / "status.json")["source"] == req["source"]
    assert queue.read(folder / "queue.json")["state"] == "completed"
