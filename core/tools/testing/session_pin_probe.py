"""Watches one `_session_pin` fixture's setup and teardown in a child interpreter.

`probe_session_pin` sets one pytest node up in a fresh interpreter, with the `PATH` and the
environment its caller chooses, and reports every process start inside that window, what a failing
git logged, and the two pin variables once the session has ended. The window is watched in a child
so that nothing an earlier test left running in this interpreter can add a start to it. Every
process below the child descends from one the child started, so a window with no start in it ran
no git at any depth.

It is test support, shared by the cases of both fixtures, and refuses to answer for a session that
proves nothing: one that did not pass, or never set the fixture up and tore it down.
`probe_with_a_failing_git` is the probe both fixtures' cases make: the child's `PATH` holds one git,
which logs its arguments and exits 1.
"""

from __future__ import annotations

import json
import os
import shlex
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from kensai.ports.filesystem import FileSystem
from kensai.ports.process_runner import ProcessRunner

__all__ = [
    "GIT_LOG_NAME",
    "SessionPinProbe",
    "SessionPinProbeFailed",
    "probe_session_pin",
    "probe_with_a_failing_git",
]

# The file in `scratch` a case's failing git appends to.
GIT_LOG_NAME = "git.log"
_SCRIPT_NAME = "session_pin_probe_child.py"
_REPORT_NAME = "report.json"
_BASETEMP_NAME = "basetemp"
_BOTH_WINDOWS = ["setup", "teardown"]

# The audit hook goes in before pytest is imported, and the plugin turns it on for the fixture's
# own setup and teardown alone. A finalizer added after the setup runs before the fixture's
# teardown, because finalizers run last-first.
_CHILD_SCRIPT = '''\
import json
import os
import sys

REPORT, NODE, ROOTDIR, BASETEMP = sys.argv[1:]
# Where each start event carries its program among its arguments; the two forks carry none.
PROGRAM_AT = {
    "subprocess.Popen": 0,
    "os.posix_spawn": 0,
    "os.exec": 0,
    "os.spawn": 1,
    "os.system": 0,
    "os.fork": None,
    "os.forkpty": None,
}
recording = False
starts = []
windows = []


def audit(event, args):
    if recording and event in PROGRAM_AT:
        at = PROGRAM_AT[event]
        program = "(no program)" if at is None else os.fsdecode(args[at])
        starts.append(f"{event} {program}")


sys.addaudithook(audit)

import pytest


def open_teardown_window():
    global recording
    recording = True
    windows.append("teardown")


class Window:
    @pytest.hookimpl(hookwrapper=True)
    def pytest_fixture_setup(self, fixturedef):
        global recording
        if fixturedef.argname != "_session_pin":
            yield
            return
        recording = True
        outcome = yield
        recording = False
        if outcome.excinfo is None:
            windows.append("setup")
            fixturedef.addfinalizer(open_teardown_window)

    def pytest_fixture_post_finalizer(self, fixturedef):
        global recording
        if fixturedef.argname == "_session_pin":
            recording = False


code = pytest.main(
    [NODE, "--setup-only", "-n", "0", "-p", "no:cacheprovider", "--rootdir", ROOTDIR,
     "--basetemp", BASETEMP],
    plugins=[Window()],
)
report = {
    "exit_code": int(code),
    "windows": windows,
    "starts": starts,
    "pins_home_after": os.environ.get("KENSAIAPP_PINS_HOME"),
    "pin_after": os.environ.get("KENSAIAPP_PIN"),
}
with open(REPORT, "w") as handle:
    json.dump(report, handle)
'''


class SessionPinProbeFailed(Exception):
    """The probed session proves nothing about its `_session_pin`."""


@dataclass(frozen=True)
class SessionPinProbe:
    """What one probed session did. `starts` has one entry for each process-start event inside the
    fixture's setup and teardown, naming the event and the program; one start may raise two."""

    starts: tuple[str, ...]
    git_log: str
    pins_home_after: str | None
    pin_after: str | None


def probe_session_pin(
    *,
    node: str,
    rootdir: Path,
    path_dirs: Sequence[Path],
    environ: Mapping[str, str],
    scratch: Path,
    processes: ProcessRunner,
    files: FileSystem,
) -> SessionPinProbe:
    """Set `node` up and tear it down in a child interpreter run at `rootdir`, and report what its
    `_session_pin` started. The child gets `environ`, with a `PATH` of `path_dirs`, and writes in
    `scratch`, an existing folder.

    Raises `SessionPinProbeFailed` unless a report came back, pytest exited 0, and `_session_pin`
    was both set up and torn down.
    """
    script, report_path, git_log = (
        scratch / name for name in (_SCRIPT_NAME, _REPORT_NAME, GIT_LOG_NAME)
    )
    # What an earlier probe left here must not pass for this one's.
    for left_over in (report_path, git_log):
        if files.exists(left_over):
            files.remove(left_over)
    files.write(script, _CHILD_SCRIPT)
    completed = processes.run(
        [
            sys.executable,
            str(script),
            str(report_path),
            node,
            str(rootdir),
            str(scratch / _BASETEMP_NAME),
        ],
        cwd=rootdir,
        env={**environ, "PATH": os.pathsep.join(str(folder) for folder in path_dirs)},
        input="",
    )
    output = f"{completed.stdout}\n{completed.stderr}"
    if not files.exists(report_path):
        raise SessionPinProbeFailed(
            f"the child ended {completed.exit_code} and left no report:\n{output}"
        )
    report = json.loads(files.read(report_path))
    exit_codes = (completed.exit_code, report["exit_code"])
    if exit_codes != (0, 0) or report["windows"] != _BOTH_WINDOWS:
        raise SessionPinProbeFailed(
            f"{node}: child and pytest ended {exit_codes}, and _session_pin ran "
            f"{report['windows']}:\n{output}"
        )
    return SessionPinProbe(
        starts=tuple(report["starts"]),
        git_log=files.read(git_log) if files.exists(git_log) else "",
        pins_home_after=report["pins_home_after"],
        pin_after=report["pin_after"],
    )


def probe_with_a_failing_git(
    *,
    node: str,
    rootdir: Path,
    workdir: Path,
    variables: Mapping[str, str],
    processes: ProcessRunner,
    files: FileSystem,
    make_executable: Callable[[Path], None],
) -> SessionPinProbe:
    """Probe `node` as `probe_session_pin` does, in a child whose whole `PATH` is a git that logs
    its arguments and exits 1. The child gets `variables`, with a `HOME` of its own. The git, that
    home and the probe's scratch folder are made under `workdir`, an existing folder.
    """
    bad, scratch, home = (workdir / name for name in ("bad", "scratch", "home"))
    for folder in (bad, scratch, home):
        files.make_directories(folder)
    git = bad / "git"
    log = shlex.quote(str(scratch / GIT_LOG_NAME))
    files.write(git, f'#!/bin/sh\necho "$@" >> {log}\nexit 1\n')
    make_executable(git)
    return probe_session_pin(
        node=node,
        rootdir=rootdir,
        path_dirs=[bad],
        environ={"HOME": str(home), **variables},
        scratch=scratch,
        processes=processes,
        files=files,
    )
