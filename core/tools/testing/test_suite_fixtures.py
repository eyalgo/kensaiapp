"""Checks that a run of `core/tools/` applies the session pin and the notifier net, which
`core/tools/conftest.py` takes from `core/tools/testing/suite_fixtures.py`.

The session pin's own cases set one node up in a child interpreter whose whole `PATH` is a git that
logs its arguments and exits 1, and read what the pin's setup and teardown started there.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kensai.adapters.filesystem import DiskFileSystem
from kensai.adapters.process_runner import SubprocessRunner
from testing import suite_fixtures
from testing.session_pin_probe import SessionPinProbe, probe_with_a_failing_git

_ROOT = Path(__file__).resolve().parents[3]
# A node under `core/tools/`, so that the session set up for it takes that folder's `_session_pin`.
_NODE = (
    "core/tools/testing/test_suite_fixtures.py"
    "::test_the_pin_and_notifier_nets_apply_under_core_tools"
)


def test_the_pin_and_notifier_nets_apply_under_core_tools(request, tmp_path_factory):
    for name in ("_session_pin", "_no_ambient_notifier"):
        assert name in request.fixturenames
        definition = request._fixturemanager.getfixturedefs(name, request.node)[-1]
        assert definition.func.__module__ == suite_fixtures.__name__, name
    pins_home = Path(os.environ["KENSAIAPP_PINS_HOME"])
    assert pins_home.is_relative_to(tmp_path_factory.getbasetemp())
    assert Path(os.environ["KENSAIAPP_PIN"]).is_relative_to(pins_home)
    assert "KENSAIAPP_NOTIFIER" not in os.environ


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
