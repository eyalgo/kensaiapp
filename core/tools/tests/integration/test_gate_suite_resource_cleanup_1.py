"""Gate characterization cases: test_gate_suite_resource_cleanup_1."""

from __future__ import annotations

import contextlib
import dataclasses
import os
import re
import signal
from pathlib import Path
import pytest
import gate_suite
import io
import shlex
import subprocess
import sys
import time
from gate_suite import Share
import empty_home
import plistlib

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    CLEAN,
    Harness,
    SCRATCH,
    WORKTREE,
    container_raw,
    guest_raw,
    mac_raw,
)

from testing.test_gate_suite_findings_support import (
    container,
)

from testing.test_gate_suite_resources_support import (
    GUEST_NAME,
)


class FakeHomes:
    """Hands out one made-up empty home and records that the run entered and left it."""

    def __init__(self, events: Events, git: str | None = None) -> None:
        self.real = Path("/made-up/real-home")
        self.events = events
        self.git = git

    @contextlib.contextmanager
    def made(self):
        self.events.log.append(("home made",))
        yield "/made-up/empty-home"
        self.events.log.append(("home removed",))

    @contextlib.contextmanager
    def real_git(self):
        self.events.log.append(("git made",))
        yield None if self.git is None else Path(self.git)
        self.events.log.append(("git removed",))

def _mac_with_homes(environ: dict[str, str], git: str | None = None) -> Harness:
    harness = Harness()
    harness.host = dataclasses.replace(harness.host, homes=FakeHomes(harness.events, git),
                                       environ=environ)
    return harness

def test_a_suite_on_the_owners_mac_runs_with_the_empty_home():
    harness = _mac_with_homes({"XDG_CONFIG_HOME": "/made-up/real-home/.config"})
    harness.run(raw=mac_raw())
    [(argv, cwd)] = harness.processes.issued
    assert cwd == WORKTREE
    assert argv[:3] == ["env", "-u", "XDG_CONFIG_HOME"]
    assert "HOME=/made-up/empty-home" in argv
    assert "USERPROFILE=/made-up/empty-home" in argv
    assert "UV_CACHE_DIR=/made-up/real-home/.cache/uv" in argv
    assert "CARGO_HOME=/made-up/real-home/.cargo" in argv
    assert argv[-3:] == ["sh", "-c", CARD_COMMAND]

def test_the_empty_home_is_removed_after_the_suite():
    harness = _mac_with_homes({})
    harness.run(raw=mac_raw())
    log = harness.events.log
    made, removed = log.index(("home made",)), log.index(("home removed",))
    issued = next(i for i, event in enumerate(log) if event[:2] == ("process", "issue"))
    assert made < issued < removed

def test_a_caller_toolchain_setting_wins():
    harness = _mac_with_homes({"CARGO_HOME": "/opt/cargo"})
    harness.run(raw=mac_raw())
    [(argv, _)] = harness.processes.issued
    assert "CARGO_HOME=/opt/cargo" in argv

def test_a_suite_on_the_owners_mac_finds_the_real_git_first():
    harness = _mac_with_homes({"PATH": "/usr/bin:/bin"}, git="/made-up/real-git")
    harness.run(raw=mac_raw())
    [(argv, _)] = harness.processes.issued
    assert "PATH=/made-up/real-git:/usr/bin:/bin" in argv

def test_a_suite_with_no_real_git_folder_keeps_its_path():
    harness = _mac_with_homes({"PATH": "/usr/bin:/bin"})
    harness.run(raw=mac_raw())
    [(argv, _)] = harness.processes.issued
    assert not [arg for arg in argv if arg.startswith("PATH=")]

def test_the_real_git_folder_is_removed_after_the_suite():
    harness = _mac_with_homes({}, git="/made-up/real-git")
    harness.run(raw=mac_raw())
    log = harness.events.log
    made, removed = log.index(("git made",)), log.index(("git removed",))
    issued = next(i for i, event in enumerate(log) if event[:2] == ("process", "issue"))
    assert made < issued < removed

@pytest.mark.skipif(sys.platform != "darwin" or not Path("/usr/bin/git").exists(),
                    reason="only a Mac with Apple's /usr/bin/git wrapper")
def test_the_real_homes_give_a_real_git_folder_that_goes_away(tmp_path):
    # The PATH names the wrapper and not guard 7's own folder, which the suite's PATH puts first.
    homes = gate_suite.EmptyHomes(tmp_path, {"PATH": "/usr/bin:/bin"})
    with homes.real_git() as git:
        assert git is not None
        assert [entry.name for entry in git.iterdir()] == ["git"]
        assert (git / "git").resolve() != Path("/usr/bin/git")
    assert not git.exists()

def test_a_container_run_takes_no_empty_home():
    harness = _mac_with_homes({})
    harness.run(raw=container_raw())
    [(argv, _)] = harness.processes.issued
    assert argv[0] == "podman" and ("home made",) not in harness.events.log

def test_the_empty_home_argv_really_hides_the_home(tmp_path):
    real = tmp_path / "real"
    (real / ".claude").mkdir(parents=True)
    empty = tmp_path / "empty"
    empty.mkdir()
    home = empty_home.changes({"XDG_DATA_HOME": str(real / "data")}, real, empty)
    argv = gate_suite.mac_argv('printf "%s|%s" "$HOME" "${XDG_DATA_HOME-unset}"; ls -A "$HOME"', home)
    done = subprocess.run(argv, capture_output=True, text=True, env={"PATH": os.environ["PATH"]})
    assert done.stdout == f"{empty}|unset"

def test_the_real_host_carries_empty_homes():
    assert isinstance(gate_suite.build_host().homes, gate_suite.EmptyHomes)

@pytest.mark.parametrize("provider", ["codex", "claude", None])
@pytest.mark.parametrize("operation", ["probe", "issue", "pipe"])
def test_gate_processes_preserve_approved_localhost_access(monkeypatch, tmp_path, provider,
                                                         operation):
    if provider is None:
        monkeypatch.delenv("KENSAIAPP_RUN_PROVIDER", raising=False)
    else:
        monkeypatch.setenv("KENSAIAPP_RUN_PROVIDER", provider)
    processes = gate_suite.build_host().processes
    command = [sys.executable, "-c", (
        "import socket; "
        "probe = socket.socket(); "
        "probe.bind(('127.0.0.1', 0)); "
        "probe.close(); "
        "print('test setup reached')"
    )]

    if operation == "probe":
        result = processes.probe(command)
    elif operation == "issue":
        result = processes.issue(command, cwd=str(tmp_path))
    else:
        result = processes.pipe([sys.executable, "-c", "pass"], command, cwd=str(tmp_path))

    assert result.status == 0, result.stderr
    assert result.stdout == "test setup reached\n"

def test_a_missing_executable_names_the_one_the_tool_asked_for(tmp_path):
    missing = str(tmp_path / "missing-gate-command")

    with pytest.raises(gate_suite.ExecutableMissing, match=missing):
        gate_suite.build_host().processes.probe([missing])

def _stand_ins(root, names, *, child_ignores_term=False, term_mark=None):
    """A script per name under `root`, started detached; each keeps its own path in its command
    line, as an app launched from a bundle does. The helper goes on only once each script's child
    has said it is running: the child's own line is what a `pgrep -f` must not match, and a child
    forked but not yet started still carries its parent's. So the child speaks, not the script.
    A child that dies first fails the test loudly, and every stand-in started so far is stopped,
    so a test starts all of its stand-ins in one call. One that never speaks is the suite's
    per-test timeout's to end.
    With `child_ignores_term`, the child ignores TERM before it speaks, so only a KILL stops it.
    With `term_mark`, the child writes `term` to that file when TERM reaches it, and ends."""
    on_term = ""
    if child_ignores_term:
        on_term = "signal.signal(signal.SIGTERM, signal.SIG_IGN); "
    elif term_mark is not None:
        on_term = (f"signal.signal(signal.SIGTERM, lambda *_: (pathlib.Path({str(term_mark)!r})"
                   ".write_text('term'), sys.exit(0))); ")
    child = ("import pathlib, signal, sys, time; " + on_term
             + "print('running', flush=True)\nwhile True: signal.pause()")  # ends only on a signal
    started = []
    try:
        for name in names:
            folder = root / name
            folder.mkdir()
            app = folder / "app"
            app.write_text(f"#!/bin/sh\n{shlex.quote(sys.executable)} -c {shlex.quote(child)}\n")
            app.chmod(0o755)
            process = subprocess.Popen([str(app)], stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, start_new_session=True)
            started.append(process)
            said = process.stdout.readline()  # b"" once the child ends without speaking
            process.stdout.close()
            if said != b"running\n":
                pytest.fail(f"stand-in {name}: its child ended before it said it was running")
    except BaseException:  # a failure or the suite's timeout: nothing started is left running
        _stop_groups(*started)
        raise
    return started

def _alive(process) -> bool:
    return process.poll() is None

def _children(process) -> list[int]:
    found = subprocess.run(["pgrep", "-P", str(process.pid)], capture_output=True, text=True)
    return [int(pid) for pid in found.stdout.split()]

def _running(pid: int) -> bool:
    """Whether `pid` is a process still running. A zombie has stopped, whoever has yet to reap it."""
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True)
    return bool(state.stdout.strip()) and not state.stdout.strip().startswith("Z")

def _until_stopped(pids) -> None:
    """Wait until none of `pids` is running. A KILL is delivered once sent, but the process ends
    when the kernel gets to it, so a read taken straight after the cleanup returns can still see
    it running."""
    while any(_running(pid) for pid in pids):
        time.sleep(0.05)

def _stop_groups(*processes) -> None:
    """Each stand-in started its own session, so its group holds its child too. Every group is
    stopped, whatever an earlier one did: a group already gone, or holding only zombies (which
    macOS refuses to signal), has nothing left to stop."""
    for process in processes:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()

def test_the_cleanup_stops_what_runs_from_one_copy_and_never_itself(tmp_path):
    a, b = _stand_ins(tmp_path, ["copy-a", "copy-b"])
    kids = _children(a)
    try:
        assert kids  # the stand-in's child, whose own command line names no copy
        done = subprocess.run(
            ["sh", "-c", gate_suite.stop_leftovers(gate_suite.from_copy(str(tmp_path / "copy-a")))
             + "; echo survived"], capture_output=True, text=True)

        assert done.stdout == "stopped 1\nsurvived\n"
        a.wait()
        assert _alive(b)
        _until_stopped(kids)  # the child went with its parent
    finally:
        _stop_groups(a, b)

def test_the_start_of_a_run_stops_what_runs_from_any_older_copy(tmp_path):
    prefix = f"{tmp_path}/kensaiapp-gate-suite-"
    a, b, other = _stand_ins(tmp_path, ["kensaiapp-gate-suite-tok1", "kensaiapp-gate-suite-tok2",
                                        "not-a-copy"])
    try:
        done = subprocess.run(
            ["sh", "-c", gate_suite.stop_leftovers(gate_suite.from_any_copy(prefix))
             + "; echo survived"], capture_output=True, text=True)

        assert done.stdout == "stopped 2\nsurvived\n"
        a.wait()
        b.wait()
        assert _alive(other)
    finally:
        _stop_groups(a, b, other)

def test_the_cleanup_stops_a_child_that_ignores_term(tmp_path):
    a = _stand_ins(tmp_path, ["copy-a"], child_ignores_term=True)[0]
    kids = _children(a)
    try:
        assert kids
        done = subprocess.run(
            ["sh", "-c", gate_suite.stop_leftovers(gate_suite.from_copy(str(tmp_path / "copy-a")))],
            capture_output=True, text=True)

        assert done.stdout == "stopped 1\n"
        _until_stopped(kids)  # TERM was not enough; KILL was
    finally:
        _stop_groups(a)

def test_the_cleanup_asks_a_child_to_stop_before_it_makes_it(tmp_path):
    # The settle is handed in, and it waits on the child having handled TERM: a loaded run can
    # hold the child's handler past the default second (red at a seal on 2026-11-23,
    # `'' == 'term'`), and the order asked-then-made is what this test holds, not that second.
    mark = tmp_path / "term-reached"
    a = _stand_ins(tmp_path, ["copy-a"], term_mark=mark)[0]
    settle = f"until [ -s {shlex.quote(str(mark))} ]; do sleep 0.05; done"
    try:
        done = subprocess.run(
            ["sh", "-c", gate_suite.stop_leftovers(gate_suite.from_copy(str(tmp_path / "copy-a")),
                                                   settle=settle)],
            capture_output=True, text=True)

        assert done.stdout == "stopped 1\n"
        assert mark.read_text() == "term"  # a child that can end on TERM is let end on it
    finally:
        _stop_groups(a)

def test_the_cleanup_gives_a_child_one_second_between_the_ask_and_the_make_by_default():
    shell = gate_suite.stop_leftovers(gate_suite.from_any_copy())

    assert "kill -TERM $p $k 2>/dev/null; sleep 1; kill -KILL $p $k 2>/dev/null" in shell

@pytest.mark.parametrize("pattern", [gate_suite.from_copy("/tmp/kensaiapp-gate-suite-tok"),
                                     gate_suite.from_any_copy()])
def test_the_cleanup_shell_names_no_copy_itself(pattern):
    # Read as `pgrep -f` reads it, on a pgrep that does not skip its own ancestors: macOS's does,
    # so running the shell there could never show it matching itself.
    assert re.search(pattern, gate_suite.stop_leftovers(pattern)) is None

def test_the_cleanup_finding_nothing_stops_nothing_and_says_so(tmp_path):
    done = subprocess.run(["sh", "-c", gate_suite.stop_leftovers(
        gate_suite.from_copy(str(tmp_path / "no-copy"))) + "; echo survived"],
        capture_output=True, text=True)

    assert done.stdout == "stopped 0\nsurvived\n"

def test_nothing_stopped_at_the_end_says_nothing():
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "sh", "-c", CLEAN,
                           result=gate_suite.Completed(0, "stopped 0\n", ""))

    harness.run(raw=guest_raw())

    assert "left running" not in harness.err.getvalue()

def test_a_leftover_stopped_at_the_end_is_said_on_standard_error():
    harness = Harness()
    harness.processes.when("tart", "exec", "swift-guest", "sh", "-c", CLEAN,
                           result=gate_suite.Completed(0, "stopped 3\n", ""))

    harness.run(raw=guest_raw())

    assert ("gate_suite: stopped 3 processes the suite left running from "
            f"{SCRATCH} in the macOS guest swift-guest.") in harness.err.getvalue()

JOB_ARGUMENTS = [
    "/h/.local/bin/tart", "run", "--no-graphics",
    "--dir=products:/h/products",
    "--dir=instance:/h/projects/instance",
    "kensai-macos"]

def test_the_guest_is_the_last_argument_and_each_dir_is_a_share():
    assert gate_suite.guest_from_arguments(JOB_ARGUMENTS) == gate_suite.Guest("kensai-macos", (
        Share("/h/products", "/Volumes/My Shared Files/products"),
        Share("/h/projects/instance", "/Volumes/My Shared Files/instance")))

@pytest.mark.parametrize("arguments, folder", [
    (["--dir=p:/h/p"], "/h/p"),
    (["--dir=p:/h/p:ro"], "/h/p"),
    (["--dir=p:/h/p:tag=com.apple.virtio-fs.automount"], "/h/p"),
    (["--dir=p:/h/p:ro,tag=com.apple.virtio-fs.automount"], "/h/p"),
    (["--dir=p:/h/p:tag=other,tag=com.apple.virtio-fs.automount"], "/h/p"),
    (["--dir=p:/h/a:b"], "/h/a:b"),
    (["--dir=p:/h/p:"], "/h/p"),
    (["--dir=p::/h/p"], "/h/p"),
    (["--dir=p:/h/p::ro"], "/h/p"),
    (["--dir="], None),
    (["--dir=p:~/p"], "/home/o/p"),
    (["--dir", "p:/h/p"], "/h/p"),
    (["--dir=p:/h/p:ro,tag=other"], None),
    (["--dir=p:/h/p:tag=other"], None),
    (["--dir=p:/h/p:tag=com.apple.virtio-fs.automount,tag=other"], None),
    (["--dir=p:relative/p"], None),
    (["--dir=/h/p"], None),
    (["--dir=:/h/p"], None),
    (["--dir=p"], None),
    (["--dir=https://example.com/p.tar.gz"], None),
])
def test_a_share_is_kept_only_where_the_guest_mounts_it(arguments, folder):
    guest = gate_suite.guest_from_arguments(["tart", "run", *arguments, "g"], "/home/o")
    assert guest.shares == ((Share(folder, "/Volumes/My Shared Files/p"),) if folder else ())

@pytest.mark.parametrize("arguments", [[], ["tart", "run", "--no-graphics"], [""]])
def test_arguments_that_name_no_guest_are_no_guest(arguments):
    assert gate_suite.guest_from_arguments(arguments) is None

def test_the_login_job_file_is_read_each_time_and_a_bad_one_is_no_guest(tmp_path):
    job = gate_suite.GuestJob(tmp_path / "job.plist", "/home/o")
    assert job.guest() is None  # missing
    job.path.write_bytes(b"not a plist")
    assert job.guest() is None
    for bad in ({"ProgramArguments": "tart run g"}, {"ProgramArguments": ["tart", 1]}, ["x"], {}):
        job.path.write_bytes(plistlib.dumps(bad))
        assert job.guest() is None, bad
    job.path.write_bytes(plistlib.dumps({"Label": "x", "ProgramArguments": JOB_ARGUMENTS}))
    assert job.guest().name == "kensai-macos"
    job.path.write_bytes(plistlib.dumps({"ProgramArguments": ["tart", "run", "other"]}))
    assert job.guest() == gate_suite.Guest("other", ())

@pytest.mark.parametrize("path, expected", [
    ("/h/products", "<home>/products"), ("/h", "<home>"), ("/hx/products", "/hx/products"),
    ("/work/products", "/work/products")])
def test_a_message_writes_the_home_as_the_placeholder(path, expected):
    assert gate_suite.shown(path, "/h") == expected
    assert gate_suite.shown(path, "/h/") == expected
    assert gate_suite.shown(path, "") == path

@pytest.mark.parametrize("text, expected", [
    ("tart: /h/products/x: no such file", "tart: <home>/products/x: no such file"),
    ("at /h", "at <home>"), ("'/h/a' and /h/b", "'<home>/a' and <home>/b"),
    ("/hx/a and /h.d/a", "/hx/a and /h.d/a"), ("/users/h/x and x/h/y", "/users/h/x and x/h/y")])
def test_another_programs_words_write_every_home_as_the_placeholder(text, expected):
    assert gate_suite.masked(text, "/h") == expected
    assert gate_suite.masked(text, "") == text

def test_the_failed_checks_report_writes_the_home_as_the_placeholder():
    err = io.StringIO()
    gate_suite._unreachable(err, gate_suite._NotReady("gate_suite: x.", "tart: /h/p: denied"), "/h")
    assert err.getvalue().splitlines()[1] == (
        "The check that failed reported: tart: <home>/p: denied")

def test_an_unshared_refusal_writes_the_home_as_the_placeholder():
    harness = Harness(guest=gate_suite.Guest(
        GUEST_NAME, (Share("/work/other", "/Volumes/My Shared Files/o"),)))
    harness.host = dataclasses.replace(harness.host, home="/work")
    result = harness.run(raw=guest_raw())
    assert result.status == 1
    assert harness.err.getvalue().splitlines()[:2] == [
        "gate_suite: this run's checkout, <home>/instance/.worktrees/key1, is under none of the "
        f"shares the macOS guest {GUEST_NAME} is started with.",
        "The shares the guest is started with: <home>/other."]
    assert "/work/" not in harness.err.getvalue()

def test_the_production_hosts_read_the_login_job_under_the_home(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    host = gate_suite.build_host()
    assert host.guest_job.path == (
        tmp_path / "Library/LaunchAgents/local.kensaiapp.macos-guest.plist")
    assert host.home == str(tmp_path)
    assert gate_suite.build_check_host().guest_job.path == host.guest_job.path

def test_a_failed_copys_report_writes_the_home_as_the_placeholder():
    err = io.StringIO()
    target = container("python", "3.12")
    gate_suite._copy_failed(
        err, gate_suite._CopyFailed(target, "[Errno 13] Permission denied: '/h/w/x'"), "/h")
    assert err.getvalue().splitlines()[1] == (
        "The copy reported: [Errno 13] Permission denied: '<home>/w/x'")
