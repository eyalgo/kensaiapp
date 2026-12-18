"""Shared recorded inputs for the gateway regression layers."""
from __future__ import annotations
import ast
import importlib.abc
import json
import os
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import create_autospec
import pytest
import telemetry_gateway as gateway
PACKAGE = "ka_telemetry"
TOOLS_DIR = Path(__file__).resolve().parents[1]

CONTEXT_LINE = (
    "context cap: the cap needs the ka_telemetry package, which this Python cannot import; "
    "this run is not capped"
)


# ── the import blocker ──────────────────────────────────────────────────────


class PackageBlocker(importlib.abc.MetaPathFinder):
    """Records every attempt to import the package and raises `error` for it."""

    def __init__(self, error: BaseException):
        self.error = error
        self.attempts: list[str] = []

    def find_spec(self, name, path=None, target=None):
        if name == PACKAGE or name.startswith(PACKAGE + "."):
            self.attempts.append(name)
            raise self.error
        return None


def block_package(monkeypatch, error: BaseException) -> PackageBlocker:
    """Make every import of the package raise `error` for the rest of the test, whatever the
    interpreter has installed, and report the attempts."""
    for name in [loaded for loaded in sys.modules if loaded.split(".")[0] == PACKAGE]:
        monkeypatch.delitem(sys.modules, name)
    blocker = PackageBlocker(error)
    monkeypatch.setattr(  # test-isolation: allowed — interpreter import finder
        sys, "meta_path", [blocker, *sys.meta_path]
    )
    return blocker


SUBPROCESS_BLOCKER = f"""
import importlib.abc, json, sys
attempts = []
class Blocker(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == {PACKAGE!r} or name.startswith({PACKAGE!r} + "."):
            attempts.append(name)
            raise ModuleNotFoundError(name)
        return None
sys.meta_path.insert(0, Blocker())
sys.path.insert(0, {str(TOOLS_DIR)!r})
"""


# ── the hand-written backend ────────────────────────────────────────────────


def package_run(session_id, name=None, cwd=None, state=None, started_at=None):
    return SimpleNamespace(
        session_id=session_id, name=name, cwd=cwd, state=state, started_at=started_at
    )


def package_spend(input=0, output=0, cache_read=0, cache_write_1h=0, cache_write_5m=0,
                  thinking=None):
    return SimpleNamespace(
        input=input, output=output, cache_read=cache_read, cache_write_1h=cache_write_1h,
        cache_write_5m=cache_write_5m, thinking=thinking,
    )


class FakeBackend:
    """The bundle `build_telemetry` accepts: `runs`, `gauge` and `logs`, each recording what
    it received into `calls` and answering from the fields a test sets beforehand."""

    def __init__(self):
        self.calls: list[tuple] = []
        self.file_port = create_autospec(gateway._Files, spec_set=True, instance=True)
        self.file_port.find_transcripts.return_value = []
        self.file_port.read_lines.return_value = None
        self.process_port = create_autospec(gateway._Processes, spec_set=True, instance=True)
        self.process_port.run.return_value = ""
        self.parsed_runs = SimpleNamespace(
            runs=(), interactive_excluded=0, dropped_no_session=0, total_seen=0, listed=0
        )
        self.transcript = None
        self.records = []
        self.spend = {}
        self.span = None
        self.context = None
        self.parsed_logs = SimpleNamespace(records=(), skipped=0)
        self.attribute = None
        self.runs = create_autospec(gateway._Runs, spec_set=True, instance=True)
        self.gauge = create_autospec(gateway._Gauge, spec_set=True, instance=True)
        self.logs = create_autospec(gateway._Logs, spec_set=True, instance=True)
        for name, answer in {
            "Files": self._make_files, "Processes": self._make_processes,
            "runs_from": self._runs_from, "transcript_for": self._transcript_for,
            "usage_records": self._usage_records, "spend_by_model": self._spend_by_model,
            "span_seconds": self._span_seconds,
        }.items():
            getattr(self.runs, name).side_effect = answer
        self.gauge.current_context.side_effect = self._current_context
        self.gauge._CONTEXT_CLASSES = (
            "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"
        )
        self.logs.read_log_lines.side_effect = self._read_log_lines
        self.logs._attr.side_effect = self._attr

    def _make_files(self):
        self.calls.append(("Files",))
        return self.file_port

    def _make_processes(self):
        self.calls.append(("Processes",))
        return self.process_port

    def _runs_from(self, text):
        self.calls.append(("runs_from", text))
        return self.parsed_runs

    def _transcript_for(self, session_id, projects_root, files):
        self.calls.append(("transcript_for", session_id, projects_root, files))
        return self.transcript

    def _usage_records(self, path, files):
        self.calls.append(("usage_records", path, files))
        return iter(self.records)

    def _spend_by_model(self, records):
        consumed = list(records)
        self.calls.append(("spend_by_model", consumed))
        return self.spend

    def _span_seconds(self, records):
        consumed = list(records)
        self.calls.append(("span_seconds", consumed))
        return self.span

    def _current_context(self, path, files):
        self.calls.append(("current_context", path, files))
        return self.context

    def _read_log_lines(self, lines):
        self.calls.append(("read_log_lines", lines))
        return self.parsed_logs

    def _attr(self, record, key):
        self.calls.append(("_attr", record, key))
        return self.attribute



REPO = TOOLS_DIR.parents[1]
HOOK = REPO / ".claude" / "hooks" / "context_cap.py"
GATEWAY_PATH = "core/tools/telemetry_gateway.py"
SIX_OLD_MODULES = {
    "otel_receiver", "agent_usage", "run_usage", "flow_usage", "context_gauge",
    "apply_telemetry_env",
}
# The callers under this repository's shared roots. A caller that lives in a private project is
# tested in that project, never from here.
CALLERS = (
    ".claude/hooks/context_cap.py",
    "core/tools/chain_usage.py",
    "core/tools/run_provenance.py",
)


class HarnessError(Exception):
    """The harness itself failed. Never a skip."""


@dataclass(frozen=True)
class Outcome:
    """What one started command produced, byte for byte."""

    stdout: bytes
    stderr: bytes
    status: int


def start(argv: list[str], *, home: Path, env: dict | None = None, stdin: bytes | None = None,
          cwd: Path | None = None, path: str = "/usr/bin:/bin") -> Outcome:
    environment = {"PATH": path, "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1",
                   "LC_ALL": "C", **(env or {})}
    try:
        done = subprocess.run(argv, input=stdin, capture_output=True, env=environment,
                              cwd=cwd, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise HarnessError(f"could not start {argv[0]}: {exc}") from exc
    return Outcome(done.stdout, done.stderr, done.returncode)


SITECUSTOMIZE = '''
import importlib.abc, os, sys

class _Block(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name == "ka_telemetry" or name.startswith("ka_telemetry."):
            with open(os.environ["TELEMETRY_BLOCK_LOG"], "a") as log:
                log.write(os.path.realpath(sys.prefix) + "\\n")
            raise ModuleNotFoundError(name)
        return None

sys.meta_path.insert(0, _Block())
'''


@dataclass(frozen=True)
class Blocked:
    outcome: Outcome
    attempted_by: list[str]


def run_blocked(argv: list[str], tmp_path: Path, *, home: Path, stdin: bytes | None = None,
                env: dict | None = None) -> Blocked:
    """Run `argv` with the package refused by a `sitecustomize` every started interpreter reads,
    the hook's venv child included, and report which interpreters tried to import it."""
    block_dir = tmp_path / "block"
    block_dir.mkdir(exist_ok=True)
    (block_dir / "sitecustomize.py").write_text(SITECUSTOMIZE)
    log = tmp_path / f"attempts-{uuid.uuid4().hex}.log"
    outcome = start(
        argv, home=home, stdin=stdin, path=os.environ.get("PATH", "/usr/bin:/bin"),
        env={"PYTHONPATH": str(block_dir), "TELEMETRY_BLOCK_LOG": str(log),
             "CLAUDE_PROJECT_DIR": str(REPO), **(env or {})},
    )
    attempts = log.read_text().splitlines() if log.exists() else []
    return Blocked(outcome, attempts)


def make_venv(home: Path) -> Path:
    """A real venv at the place the hook retries, holding no package: whatever the host has
    installed, this one cannot supply it."""
    target = home / ".kensaiapp" / "venv"
    done = subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(target)],
                          capture_output=True, check=False)
    if done.returncode != 0:
        raise HarnessError(f"could not make a venv: {done.stderr.decode()}")
    return target / "bin" / "python"


def write_usage_transcript(path: Path, *, input_tokens: int) -> Path:
    """A one-response transcript whose current context is `input_tokens`."""
    usage = {"input_tokens": input_tokens, "cache_read_input_tokens": 0,
             "cache_creation_input_tokens": 0}
    path.write_text(json.dumps({"type": "assistant", "message": {"id": "m1", "usage": usage}})
                    + "\n")
    return path


OWN_PREFIX = os.path.realpath(sys.prefix)
HOOK_STDIN = json.dumps({"tool_name": "Bash", "transcript_path": "/nonexistent/t.jsonl"}).encode()


