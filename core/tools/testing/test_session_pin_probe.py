"""The session-pin probe, run over small suites each case writes for it.

Each suite has a session-scoped autouse `_session_pin` of its own. Every process such a fixture
starts is the suite's own interpreter, the system shell or a script written for the case.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from kensai.adapters.filesystem import DiskFileSystem
from kensai.adapters.process_runner import SubprocessRunner
from testing.session_pin_probe import (
    GIT_LOG_NAME,
    SessionPinProbe,
    SessionPinProbeFailed,
    probe_session_pin,
    probe_with_a_failing_git,
)

_NODE = "test_one.py::test_one"
_HEAD = """\
import os
import subprocess
import sys

import pytest


def start():
    subprocess.run([sys.executable, "-c", ""], check=True)


@pytest.fixture(scope="session", autouse=True)
def _session_pin():
"""
_QUIET = _HEAD + "    yield\n"
_STARTS_IN_SETUP = _HEAD + "    start()\n    yield\n"


def _write_suite(tmp_path: Path, conftest: str) -> Path:
    """Write, under `tmp_path`, a suite holding `conftest` and one test."""
    suite = tmp_path / "suite"
    suite.mkdir(exist_ok=True)
    (suite / "pytest.ini").write_text("[pytest]\n")
    (suite / "conftest.py").write_text(conftest)
    (suite / "test_one.py").write_text("def test_one():\n    pass\n")
    return suite


def _probe(
    tmp_path: Path,
    conftest: str,
    *,
    node: str = _NODE,
    path_dirs: tuple[Path, ...] = (),
    environ: dict[str, str] | None = None,
) -> SessionPinProbe:
    """Probe a suite holding `conftest` and one test."""
    suite, scratch = _write_suite(tmp_path, conftest), tmp_path / "scratch"
    scratch.mkdir(exist_ok=True)
    return probe_session_pin(
        node=node,
        rootdir=suite,
        path_dirs=list(path_dirs),
        environ={"HOME": str(tmp_path), **(environ or {})},
        scratch=scratch,
        processes=SubprocessRunner(),
        files=DiskFileSystem(),
    )


def _assert_each_names_this_interpreter(starts: tuple[str, ...]) -> None:
    assert f"subprocess.Popen {sys.executable}" in starts
    assert all(entry.endswith(f" {sys.executable}") for entry in starts), starts


def test_a_quiet_fixture_reports_no_start(tmp_path):
    assert _probe(tmp_path, _QUIET).starts == ()


def test_a_start_during_setup_is_reported_with_its_program(tmp_path):
    _assert_each_names_this_interpreter(_probe(tmp_path, _STARTS_IN_SETUP).starts)


def test_a_start_during_teardown_is_reported(tmp_path):
    probe = _probe(tmp_path, _HEAD + "    yield\n    start()\n")

    _assert_each_names_this_interpreter(probe.starts)


def test_a_posix_spawn_is_reported(tmp_path):
    body = (
        "    argv = [sys.executable, '-c', '']\n"
        "    os.waitpid(os.posix_spawn(sys.executable, argv, dict(os.environ)), 0)\n"
        "    yield\n"
    )

    assert _probe(tmp_path, _HEAD + body).starts == (f"os.posix_spawn {sys.executable}",)


@pytest.mark.parametrize(
    ("body", "entry"),
    [
        pytest.param("    os.system(':')\n", "os.system :", id="system"),
        pytest.param(
            "    pid = os.fork()\n"
            "    if pid == 0:\n"
            "        os._exit(0)\n"
            "    os.waitpid(pid, 0)\n",
            "os.fork (no program)",
            id="fork",
        ),
        pytest.param(
            "    pid, _ = os.forkpty()\n"
            "    if pid == 0:\n"
            "        os._exit(0)\n"
            "    os.waitpid(pid, 0)\n",
            "os.forkpty (no program)",
            id="forkpty",
        ),
    ],
)
def test_a_start_by_another_route_is_reported(tmp_path, body, entry):
    assert _probe(tmp_path, _HEAD + body + "    yield\n").starts == (entry,)


def test_a_start_outside_the_fixture_is_not_reported(tmp_path):
    conftest = _QUIET + """

@pytest.fixture(scope="session", autouse=True)
def _another(_session_pin):
    start()
    yield
    start()


start()
"""

    assert _probe(tmp_path, conftest).starts == ()


def test_the_git_log_holds_what_the_failing_git_appended(tmp_path):
    bad = tmp_path / "bad"
    bad.mkdir()
    log = tmp_path / "scratch" / GIT_LOG_NAME
    (bad / "git").write_text(f"#!/bin/sh\necho \"$@\" >> '{log}'\nexit 1\n")
    (bad / "git").chmod(0o755)
    runs_git = _HEAD + "    subprocess.run(['git', 'status', '--short'])\n    yield\n"

    ran = _probe(tmp_path, runs_git, path_dirs=(bad,))
    quiet = _probe(tmp_path, _QUIET, path_dirs=(bad,))

    assert ran.git_log == "status --short\n"
    assert "subprocess.Popen git" in ran.starts
    assert quiet.git_log == ""


def test_the_shared_failing_git_logs_its_arguments_and_exits_1(tmp_path):
    bad, home = str(tmp_path / "bad"), str(tmp_path / "home")
    runs_git = _HEAD + (
        "    assert subprocess.run(['git', 'status', '--short']).returncode == 1\n"
        f"    assert os.environ['PATH'] == {bad!r}\n"
        f"    assert os.environ['HOME'] == {home!r}\n"  # test-isolation: allowed — a made home
        "    yield\n"
    )

    probe = probe_with_a_failing_git(
        node=_NODE,
        rootdir=_write_suite(tmp_path, runs_git),
        workdir=tmp_path,
        variables={"KENSAIAPP_PIN": "an earlier pin"},
        processes=SubprocessRunner(),
        files=DiskFileSystem(),
        make_executable=lambda program: program.chmod(0o755),
    )

    assert probe.git_log == "status --short\n"
    assert "subprocess.Popen git" in probe.starts
    assert probe.pin_after == "an earlier pin"


@pytest.mark.parametrize("value", ["left behind", None])
def test_both_variables_are_read_after_the_session(tmp_path, value):
    names = ("KENSAIAPP_PINS_HOME", "KENSAIAPP_PIN")
    environ = {} if value is None else {name: f"{value} {name}" for name in names}

    probe = _probe(tmp_path, _QUIET, environ=environ)

    assert probe.pins_home_after == environ.get("KENSAIAPP_PINS_HOME")
    assert probe.pin_after == environ.get("KENSAIAPP_PIN")


def test_no_entry_holds_the_child_environment(tmp_path):
    probe = _probe(tmp_path, _STARTS_IN_SETUP, environ={"MARKER": "marker-value-7c1"})

    assert probe.starts
    assert not any("marker-value-7c1" in entry for entry in probe.starts)


def test_a_node_that_collects_nothing_raises(tmp_path):
    with pytest.raises(SessionPinProbeFailed, match="test_missing"):
        _probe(tmp_path, _QUIET, node="test_one.py::test_missing")


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("    raise RuntimeError('broke here')\n    yield\n", id="setup"),
        pytest.param("    yield\n    raise RuntimeError('broke here')\n", id="teardown"),
    ],
)
def test_a_fixture_that_fails_in_setup_or_teardown_raises(tmp_path, body):
    with pytest.raises(SessionPinProbeFailed, match="broke here"):
        _probe(tmp_path, _HEAD + body)


def test_a_session_with_no_session_pin_fixture_raises(tmp_path):
    with pytest.raises(SessionPinProbeFailed, match=r"(?s)ran \[\].*test session starts"):
        _probe(tmp_path, "")


def test_a_child_that_ends_without_a_report_raises_whatever_an_earlier_probe_left(tmp_path):
    _probe(tmp_path, _QUIET)

    with pytest.raises(SessionPinProbeFailed, match="no report"):
        _probe(tmp_path, _HEAD + "    os._exit(0)\n    yield\n")
