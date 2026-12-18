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

def test_import_is_silent_and_does_not_attempt_package_loading():
    script = SUBPROCESS_BLOCKER + """
import telemetry_gateway
print(json.dumps(attempts))
"""
    done = subprocess.run(
        [sys.executable, "-I", "-c", script], capture_output=True, text=True
    )
    assert done.returncode == 0
    assert done.stderr == ""
    assert json.loads(done.stdout) == []


def test_wiring_reports_unavailable_only_when_package_import_fails(monkeypatch):
    blocker = block_package(monkeypatch, ModuleNotFoundError(PACKAGE))
    with pytest.raises(gateway.TelemetryUnavailable):
        gateway.build_telemetry()
    assert blocker.attempts, "wiring never tried the package"

    unrelated = RuntimeError("the package's own import blew up")
    block_package(monkeypatch, unrelated)
    with pytest.raises(RuntimeError) as raised:
        gateway.build_telemetry()
    assert raised.value is unrelated


def test_injected_backend_needs_no_installed_package(monkeypatch, backend):
    blocker = block_package(monkeypatch, ModuleNotFoundError(PACKAGE))
    built = gateway.build_telemetry(backend)
    assert built.files is backend.file_port
    assert built.processes is backend.process_port
    assert backend.calls == [("Files",), ("Processes",)]
    assert blocker.attempts == []


