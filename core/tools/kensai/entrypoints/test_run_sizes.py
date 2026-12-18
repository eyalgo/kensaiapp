"""Layer 5 — the run-size command, run as a subprocess over a real temporary repository.

Each test makes its own instance: a git repository with a commit on `main`, a chain log naming one
Claude run, and that run's log. Nothing is read from the machine the tests run on.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ENTRYPOINT = Path(__file__).resolve().with_name("run_sizes.py")
CONFIG = {"language_roots": {"Python": ["."]}, "exclusions": [], "production_patterns": ["*"],
          "test_patterns": ["tests/**"], "tools_manifest": "t.json"}


def git(repo: Path, *args: str, env: dict) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=env)


def make_instance(tmp_path: Path, *, run_id: str | None = "r1"):
    """An instance with `core/a.py` of 5 lines on `main`, one chain log and one run log."""
    instance = tmp_path / "inst"
    home = tmp_path / "home"
    home.mkdir()
    instance.mkdir()
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_AUTHOR_NAME": "t",
           "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
           "GIT_AUTHOR_DATE": "2026-12-01T00:00:00+00:00",
           "GIT_COMMITTER_DATE": "2026-12-01T00:00:00+00:00"}
    git(instance, "init", "-q", "-b", "main", env=env)
    (instance / "core").mkdir()
    (instance / "core" / "a.py").write_text("x\n" * 5)
    (instance / "code-quality.json").write_text(json.dumps(CONFIG))
    git(instance, "add", "-A", env=env)
    git(instance, "commit", "-q", "-m", "one", env=env)
    logs = instance / "system" / "logs"
    logs.mkdir(parents=True)
    run_log = logs / "claude-x-1.jsonl"
    telemetry = ((f"kensai.run_id={run_id}," if run_id else "")
                 + "kensai.provider=claude,kensai.model=m")
    (logs / "chain-change-p.log").write_text("\n".join([
        "Skill:     s", "Argument:  <project> p", "Argument:  <key> k",
        f"Product:   {instance}/.claude",
        f"          Telemetry:    {telemetry} → http://x",
        json.dumps({"log_path": str(run_log), "provider": "claude"})]) + "\n")
    run_log.write_text(json.dumps({
        "type": "assistant", "written_at": "2026-12-09T10:00:00+00:00",
        "message": {"content": [{"type": "tool_use", "name": "Read", "input": {
            "file_path": str(instance / "core" / "a.py")}}]}}) + "\n")
    return instance, logs, run_log, env


def run(instance: Path, env: dict, *args: str):
    return subprocess.run([sys.executable, str(ENTRYPOINT), *args], cwd=instance, env=env,
                          capture_output=True, text=True)


def test_record_writes_one_run_from_a_real_repository(tmp_path):
    instance, logs, run_log, env = make_instance(tmp_path)
    done = run(instance, env, "record", "--run-log", str(run_log))
    record_path = logs / "run-sizes" / "r1.json"
    assert (done.returncode, done.stdout) == (0, f"Recorded run r1 in {record_path}.\n")
    [item] = json.loads(record_path.read_text())["files"]
    assert (item["path"], item["lines"], item["population"], item["access"]) == (
        "core/a.py", 5, "production", "read")


def test_record_all_prints_its_summary(tmp_path):
    instance, logs, _, env = make_instance(tmp_path)
    done = run(instance, env, "record", "--all", "--logs-dir", str(logs))
    assert (done.returncode, done.stdout) == (
        0, f"Recorded all 1 runs that the chain logs in {logs} name.\n")
    (tmp_path / "second").mkdir()
    instance, logs, _, env = make_instance(tmp_path / "second", run_id=None)
    done = run(instance, env, "record", "--all", "--logs-dir", str(logs))
    assert done.stdout == (f"Recorded 0 of the 1 runs that the chain logs in {logs} name. "
                           "Not recorded: 1 with no run ID.\n")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert run(instance, env, "record", "--all", "--logs-dir", str(empty)).stdout == (
        f"No chain log in {empty} names a run.\n")


def test_a_run_log_no_chain_log_names_prints_no_record(tmp_path):
    instance, logs, _, env = make_instance(tmp_path)
    other = logs / "claude-other.jsonl"
    other.write_text("")
    done = run(instance, env, "record", "--run-log", str(other))
    assert (done.returncode, done.stdout) == (0, "No chain log on this machine names the run "
                                              f"log {other}, so the run gets no run-size record.\n")
    assert not (logs / "run-sizes").exists()
    gone = run(instance, env, "record", "--run-log", str(logs / "missing.jsonl"))
    assert gone.returncode == 1
    assert gone.stderr == f"run_sizes: no run log at {logs / 'missing.jsonl'}.\n"


def test_compare_prints_text_and_json(tmp_path):
    instance, logs, run_log, env = make_instance(tmp_path)
    run(instance, env, "record", "--run-log", str(run_log))
    folder = logs / "run-sizes"
    text = run(instance, env, "compare", "--records-dir", str(folder))
    assert text.returncode == 0
    assert text.stdout.startswith(f"Run size against cost: 1 run-size records from {folder}.\n")
    data = json.loads(run(instance, env, "compare", "--records-dir", str(folder), "--json").stdout)
    assert data["providers"]["claude"]["read"]["within_budget"]["runs"] == 1
    default = run(instance, env, "compare", "--json")
    assert Path(json.loads(default.stdout)["records_dir"]).resolve() == folder.resolve()


def test_compare_with_no_records_refuses(tmp_path):
    instance, logs, _, env = make_instance(tmp_path)
    empty = tmp_path / "empty"
    empty.mkdir()
    done = run(instance, env, "compare", "--records-dir", str(empty))
    assert (done.returncode, done.stdout) == (1, f"No run-size records in {empty}.\n")
    missing = run(instance, env, "compare", "--records-dir", str(tmp_path / "nope"))
    assert missing.returncode == 1
    assert missing.stderr == f"run_sizes: no run-size records folder at {tmp_path / 'nope'}.\n"


def test_a_usage_error_exits_2(tmp_path):
    instance, _, _, env = make_instance(tmp_path)
    assert run(instance, env).returncode == 2
    assert run(instance, env, "record").returncode == 2
    assert run(instance, env, "record", "--all", "--run-log", "x").returncode == 2
