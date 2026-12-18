"""Gateway regression contracts, separated by test layer."""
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
from testing.telemetry_gateway_support import (
    PACKAGE, TOOLS_DIR, CONTEXT_LINE, FakeBackend, block_package, SUBPROCESS_BLOCKER,
    package_run, package_spend, REPO, HOOK, GATEWAY_PATH, SIX_OLD_MODULES, CALLERS,
    HarnessError, Outcome, start, Blocked, run_blocked, make_venv,
    write_usage_transcript, OWN_PREFIX, HOOK_STDIN,
)

@pytest.fixture
def backend():
    return FakeBackend()

@pytest.fixture
def telemetry(backend):
    return gateway.build_telemetry(backend)

def test_commands_without_package_end_cleanly(tmp_path):
    bare = tmp_path / "bare-home"
    bare.mkdir()
    venv_home = tmp_path / "venv-home"
    venv_home.mkdir()
    venv_python = make_venv(venv_home)
    notice = (CONTEXT_LINE + "\n").encode()
    cap = {"KENSAIAPP_CONTEXT_CAP": "1000"}

    no_venv = run_blocked(
        [sys.executable, str(HOOK)], tmp_path, home=bare, stdin=HOOK_STDIN, env=cap
    )
    assert no_venv.outcome == Outcome(notice, b"", 0)
    assert no_venv.attempted_by == [OWN_PREFIX]  # the blocker really refused it

    retried = run_blocked([sys.executable, str(HOOK)], tmp_path, home=venv_home,
                          stdin=HOOK_STDIN, env=cap)
    assert retried.outcome == Outcome(notice, b"", 0)  # the venv child's notice, forwarded once
    venv_prefix = os.path.realpath(venv_python.parents[1])
    assert sorted(set(retried.attempted_by)) == sorted({OWN_PREFIX, venv_prefix})

    refusals = {
        "chain_usage": (["chain_usage.py", "--logs-dir", "/missing", "--project", "demo"], 1),
        "run_provenance": (["run_provenance.py", str(uuid.uuid4())], 4),
    }
    for reader, (args, status) in refusals.items():
        argv = [sys.executable, str(TOOLS_DIR / args[0]), *args[1:]]
        blocked = run_blocked(argv, tmp_path, home=bare)
        assert blocked.outcome.stdout == b"", reader
        assert blocked.outcome.stderr == (
            f"{reader}: needs the ka_telemetry package, which this Python cannot import\n".encode()
        ), reader
        assert blocked.outcome.status == status, reader
        assert blocked.attempted_by == [OWN_PREFIX], reader
        assert b"Traceback" not in blocked.outcome.stderr


@pytest.mark.parametrize(
    "stdin",
    [b'"scalar"', b"[1, 2]", b"{}", b"null", b'{"transcript_path": "/missing"}',
     b'{"transcript_path": ""}'],
)
def test_unavailable_hook_notice_precedes_transcript_access(tmp_path, stdin):
    bare = tmp_path / "home"
    bare.mkdir()
    venv_home = tmp_path / "venv-home"
    venv_home.mkdir()
    venv_python = make_venv(venv_home)
    cap = {"KENSAIAPP_CONTEXT_CAP": "5"}
    empty = tmp_path / "empty.jsonl"
    empty.write_text("")
    malformed = tmp_path / "bad.jsonl"
    malformed.write_text("not json\n{")
    over_cap = write_usage_transcript(tmp_path / "over.jsonl", input_tokens=1_000_000)
    payloads = [stdin] + [
        json.dumps({"transcript_path": str(path)}).encode()
        for path in (empty, malformed, over_cap)  # over the cap: still the notice, never a pause
    ]
    for payload in payloads:
        no_venv = run_blocked(
            [sys.executable, str(HOOK)], tmp_path, home=bare, stdin=payload, env=cap
        )
        in_venv = run_blocked([str(venv_python), str(HOOK)], tmp_path, home=venv_home,
                              stdin=payload, env=cap)
        for blocked in (no_venv, in_venv):  # the second proves a venv child does not retry again
            assert blocked.outcome == Outcome((CONTEXT_LINE + "\n").encode(), b"", 0)


def test_unavailable_hook_stays_silent_for_ineligible_input(tmp_path):
    bare = tmp_path / "home"
    bare.mkdir()
    for cap, stdin in (
        (None, HOOK_STDIN), ("abc", HOOK_STDIN), ("0", HOOK_STDIN), ("1_000", HOOK_STDIN),
        ("٣", HOOK_STDIN), ("1000", b"this is not json"),
    ):
        blocked = run_blocked([sys.executable, str(HOOK)], tmp_path, home=bare, stdin=stdin,
                              env={} if cap is None else {"KENSAIAPP_CONTEXT_CAP": cap})
        assert blocked.outcome == Outcome(b"", b"", 0), (cap, stdin)
        assert blocked.attempted_by == []  # silent before the package was even asked for


