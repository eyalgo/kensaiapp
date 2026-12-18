"""The guards a launcher suite inherits from `core/tools/testing/pytest_guardrails.py`.

A launcher suite runs inside the same net `core/tools` does — `core/launchers/conftest.py` says so
in its own first sentence — and a guard reaches a folder's tests only by being imported into that
folder's `conftest.py`, where its `autouse=True` registers it. So the check is the import itself.

The git-config guard is here because of what its absence did: under a PINNED run the pin injects
`core.hooksPath` through `GIT_CONFIG_COUNT`/`GIT_CONFIG_KEY_n`, every `git` subprocess a fixture
spawns inherits it, and a throwaway repo's own seed commit is then refused by the pin's
`commit-msg` hook. Measured 2026-09-23 inside a pinned chain run: 18 failures across 17 launcher
files, 16 of them exactly that commit refusal, while the same suite ran green with the variables
cleared.
`core/tools` gained the guard on 2026-09-23 (`testing.pytest_guardrails._no_ambient_git_config`);
`core/launchers` imported only its sibling.

The session pin's cases cover the launchers' own `_session_pin`: where its pin lies, and, in a child
interpreter whose whole `PATH` is a git that logs its arguments and exits 1, what its setup and
teardown started and what both variables hold afterwards.
"""

from __future__ import annotations

import os
import socket
import urllib.parse
from pathlib import Path

import pytest

# Imported by the collision-proof alias `core/launchers/conftest.py` registers for
# itself: under pytest's prepend import mode every folder's `conftest.py` answers to the
# same bare module name, so a bare `import conftest` resolves to whichever one a worker
# imported last.
import kensaiapp_launchers_conftest as launchers_conftest
from kensai.adapters.filesystem import DiskFileSystem
from kensai.adapters.process_runner import SubprocessRunner
from testing.session_pin_probe import SessionPinProbe, probe_with_a_failing_git

_ROOT = Path(__file__).resolve().parents[2]
# A node under `core/launchers/`, so that the session set up for it takes that folder's
# `_session_pin`.
_NODE = (
    "core/launchers/test_conftest_guards.py"
    "::test_the_launcher_session_pin_lies_under_the_base_temp"
)


def test_the_launcher_suites_inherit_the_git_config_guard():
    assert hasattr(launchers_conftest, "_no_ambient_git_config")


def test_the_launcher_suites_inherit_the_telemetry_guard():
    assert hasattr(launchers_conftest, "_no_ambient_telemetry")


def test_the_ollama_address_points_where_nothing_listens():
    address = urllib.parse.urlsplit(os.environ["KENSAIAPP_OLLAMA_URL"])

    assert address.hostname == "127.0.0.1"
    assert address.port == 0
    with pytest.raises(OSError):
        socket.create_connection((address.hostname, address.port), timeout=5).close()


def test_the_launcher_session_pin_lies_under_the_base_temp(tmp_path_factory):
    pins_home = Path(os.environ["KENSAIAPP_PINS_HOME"])

    assert pins_home.is_relative_to(tmp_path_factory.getbasetemp())
    assert Path(os.environ["KENSAIAPP_PIN"]).is_relative_to(pins_home)


def _probe_the_session_pin(tmp_path: Path, **variables: str) -> SessionPinProbe:
    return probe_with_a_failing_git(
        node=_NODE,
        rootdir=_ROOT,
        workdir=tmp_path,
        variables=variables,
        processes=SubprocessRunner(),
        files=DiskFileSystem(),
        make_executable=lambda program: program.chmod(0o755),
    )


def test_the_session_pin_starts_no_process(tmp_path):
    probe = _probe_the_session_pin(tmp_path)

    assert probe.starts == ()
    assert probe.git_log == ""


@pytest.mark.parametrize("was_set", [True, False], ids=["set", "unset"])
def test_the_session_pin_restores_both_variables(tmp_path, was_set):
    names = ("KENSAIAPP_PINS_HOME", "KENSAIAPP_PIN")
    before = {name: str(tmp_path / f"earlier {name}") for name in names} if was_set else {}

    probe = _probe_the_session_pin(tmp_path, **before)

    assert probe.pins_home_after == before.get("KENSAIAPP_PINS_HOME")
    assert probe.pin_after == before.get("KENSAIAPP_PIN")
