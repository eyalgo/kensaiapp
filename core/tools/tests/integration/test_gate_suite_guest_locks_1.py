"""Gate characterization cases: test_gate_suite_guest_locks_1."""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import os
import signal
import threading
from pathlib import Path
from unittest.mock import create_autospec
import pytest
import gate_suite
import json
import shlex
import subprocess
import errno
import fcntl
import multiprocessing
import sys
import time
from gate_suite import Share

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    CLEAN,
    COPY,
    DASH,
    FakeProcesses,
    Harness,
    MAPPED,
    SCRATCH,
    TOKEN,
    WORKTREE,
    _guest_outcomes,
    card_text,
    container_raw,
    guest_raw,
    mac_raw,
    packed,
    with_guest,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    CI_TEXT,
    CI_UNREADABLE,
    CORE,
    FakeFiles,
    FakeGuestJob,
    GUEST,
    HOST_GUEST,
    PACKET_DIR,
    PRODUCT,
    PRODUCTS_SHARE,
    PROJECT,
    REGISTRY_TEXT,
    ci_readable,
    raw_input,
    request_from,
)

from testing.test_gate_suite_packets_support import (
    _SHIPPED_PACKETS,
)

from testing.test_gate_suite_resources_support import (
    CLOSING,
    GUEST_NAME,
    run_cli,
)


PRODUCTS_FOLDER = "/Volumes/My Shared Files/products"

SETTLE_SECONDS = 0.5

UNSHARED_LINES = (
    "gate_suite: this run's checkout, {checkout}, is under none of the shares the macOS guest "
    "{guest} is started with.")

def token_name() -> str:
    return f".gate_suite_token_{TOKEN}"

def mapped_run(run_folder: str, guest: dict | None = None, **harness_kwargs) -> Harness:
    """A guest run from `run_folder` — an external product's worktree under the products share —
    already run."""
    harness = Harness(kind="fixed", run_folder=run_folder, **harness_kwargs)
    if guest is not None:
        with_guest(harness, guest)
    harness.run(raw=guest_raw())
    return harness

def assert_free(path: Path) -> None:
    """The lock file can be taken at once, so nothing still holds it."""
    descriptor = os.open(path, os.O_RDWR)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(descriptor)

def assert_busy(path: Path) -> None:
    descriptor = os.open(path, os.O_RDWR)
    try:
        with pytest.raises(BlockingIOError):
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(descriptor)

def test_named_guest_accepts_the_complete_fixed_share_set():
    expected = gate_suite.Guest(GUEST_NAME, (Share("/work/products", PRODUCTS_FOLDER),
                                             Share("/work/instance",
                                                   "/Volumes/My Shared Files/instance")))
    for product, core in ((PRODUCT, CORE), (Path("/other/instance/product"), Path("/pin/core"))):
        files = FakeFiles({product / CI_FILE: CI_TEXT, core / PACKET_DIR / "README.md":
                           REGISTRY_TEXT})
        request = gate_suite.parse_request(
            copy.deepcopy(raw_input(ci=ci_readable("macos"))), files=files,
            product_checkout=product, language_root=product, core_root=core, project=PROJECT,
            guest_job=FakeGuestJob(HOST_GUEST))
        assert request.guest == expected
    assert isinstance(request.guest.shares, tuple)
    with pytest.raises(dataclasses.FrozenInstanceError):
        request.guest.shares[0].host = "/elsewhere"

def test_a_guest_with_no_shares_is_unshared_not_missing():
    unshared = gate_suite.Guest(GUEST_NAME, ())
    assert request_from(guest_raw(), guest=unshared).guest == unshared
    harness = Harness(guest=unshared)
    result = harness.run(raw=guest_raw())
    assert result.status == 1
    assert harness.first_line == f"Environment: macos-guest {DASH} {GUEST_NAME}"
    assert harness.err.getvalue() == (
        UNSHARED_LINES.format(checkout=WORKTREE, guest=GUEST_NAME) + "\n"
        "The guest is started with no shares. Each share is a --dir=<name>:<host folder> argument "
        "in its login job, <home>/Library/LaunchAgents/local.kensaiapp.macos-guest.plist.\n"
        + CLOSING + "\n")

PLAN_GUESTS = [None, {}, {"name": ""}, {"shares": [PRODUCTS_SHARE]}, GUEST, "a string", 5,
               {"name": "plan-guest", "shares": "nope"},
               {"name": "plan-guest", "shares": [{"host": "relative", "guest": "/g"}]}]

@pytest.mark.parametrize("plan_guest", PLAN_GUESTS)
def test_a_plans_guest_is_never_read(plan_guest):
    raw = raw_input(ci=ci_readable("macos"), guest=plan_guest)
    assert request_from(raw).guest == HOST_GUEST
    assert request_from(raw, guest=None).guest is None
    harness = Harness(guest=None)
    assert harness.run(raw=raw).status != 0
    assert harness.first_line == f"Environment: macos-guest {DASH} {gate_suite.NO_GUEST}"
    assert gate_suite.NO_GUEST_LINE in harness.err.getvalue()
    assert harness.processes.probes == [] and harness.lock.holds == 0
    reached = Harness()
    assert reached.run(raw=raw).status == 0
    assert reached.first_line == f"Environment: macos-guest {DASH} {GUEST_NAME}"

LOCAL = Share("/h/products", PRODUCTS_FOLDER)

NESTED = Share("/h/products/widget-app", "/Volumes/My Shared Files/ka")

HOME_INSTANCE = Share("/h/kensai/host-instance", "/Volumes/My Shared Files/host-instance")

def test_two_worktrees_use_one_guest_without_restart():
    first = "/work/products/widget-app/.worktrees/k1"
    second = "/work/products/widget-app/.worktrees/k2"
    for folder in (first, second):
        harness = mapped_run(folder)
        in_guest = f"{PRODUCTS_FOLDER}/widget-app/.worktrees/{folder.rsplit('/', 1)[1]}"
        assert harness.processes.probes == [
            ["tart", "list", "--format", "json"],
            ["tart", "exec", GUEST_NAME, "true"],
            ["tart", "exec", GUEST_NAME, "sh", "-c",
             f"test -f {shlex.quote(in_guest + '/' + token_name())}"],
            ["tart", "exec", GUEST_NAME, "sh", "-c", "command -v python3"],
            ["tart", "exec", GUEST_NAME, "sh", "-c", CLEAN]]
        assert harness.processes.pipes == [
            (packed(folder), ["tart", "exec", "-i", GUEST_NAME, "sh", "-c", COPY], folder)]
        assert harness.processes.issued == [
            (["tart", "exec", GUEST_NAME, "sh", "-c",
              f"cd {shlex.quote(SCRATCH)} && {CARD_COMMAND}"], folder)]
        assert harness.first_line == f"Environment: macos-guest {DASH} {GUEST_NAME}"
        assert harness.files.written == [Path(folder) / token_name()]
    # An in-repo product's worktree is reached through the instance repository's share.
    in_repo = Harness()
    in_repo.run(raw=guest_raw())
    assert in_repo.processes.probes[-3][-1] == (
        f"test -f {shlex.quote(MAPPED + '/' + token_name())}")
    assert in_repo.processes.issued[0][0][-1] == f"cd {shlex.quote(SCRATCH)} && {CARD_COMMAND}"

@pytest.mark.parametrize("shares,folder,expected", [
    ([LOCAL], "/h/products", PRODUCTS_FOLDER),
    ([LOCAL], "/h/products/a/b", f"{PRODUCTS_FOLDER}/a/b"),
    ([Share("/h/products/", PRODUCTS_FOLDER)], "/h/products/a", f"{PRODUCTS_FOLDER}/a"),
    ([LOCAL], "/h/products/a/", f"{PRODUCTS_FOLDER}/a"),
    ([Share("/h/products/", PRODUCTS_FOLDER)], "/h/products/", PRODUCTS_FOLDER),
    ([LOCAL, NESTED], "/h/products/widget-app/.worktrees/k1",
     "/Volumes/My Shared Files/ka/.worktrees/k1"),
    ([NESTED, LOCAL], "/h/products/widget-app/.worktrees/k1",
     "/Volumes/My Shared Files/ka/.worktrees/k1"),
    ([NESTED, LOCAL], "/h/products/widget-app", "/Volumes/My Shared Files/ka"),
    ([LOCAL, NESTED], "/h/products/other/x", f"{PRODUCTS_FOLDER}/other/x"),
    ([LOCAL, HOME_INSTANCE], "/h/kensai/host-instance/.worktrees/k3",
     "/Volumes/My Shared Files/host-instance/.worktrees/k3"),
])
def test_mapping_uses_the_deepest_component_ancestor(shares, folder, expected):
    assert gate_suite.map_run_folder(tuple(shares), folder) == expected

@pytest.mark.parametrize("folder", ["/h/products2/x", "/h/products2", "/h/product", "/h",
                                    "/Users/o/scratch/w", "relative/path"])
def test_mapping_refuses_sibling_prefixes(folder):
    assert gate_suite.map_run_folder((LOCAL, HOME_INSTANCE), folder) is None

def test_mapping_does_not_resolve_symlinks(tmp_path):
    real = tmp_path / "real"
    (real / "x").mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(real)
    share = Share(str(real), PRODUCTS_FOLDER)
    assert gate_suite.map_run_folder((share,), str(real / "x")) == f"{PRODUCTS_FOLDER}/x"
    assert gate_suite.map_run_folder((share,), str(link / "x")) is None
    assert gate_suite.map_run_folder((Share(str(link), PRODUCTS_FOLDER),), str(real / "x")) is None

def test_a_folder_with_spaces_reaches_the_guest_shell_as_one_word():
    harness = Harness(kind="fixed", run_folder="/work/products/a b/.worktrees/k1")
    harness.run(raw=guest_raw())
    in_guest = f"{PRODUCTS_FOLDER}/a b/.worktrees/k1"
    assert harness.processes.probes[-3][-1] == f"test -f '{in_guest}/{token_name()}'"
    assert harness.processes.pipes[0][0] == packed("/work/products/a b/.worktrees/k1")

UNSHARED_RAWS = {
    "no match": {"name": GUEST_NAME, "shares": [PRODUCTS_SHARE]},
    "absent": {"name": GUEST_NAME},
    "empty": {"name": GUEST_NAME, "shares": []},
}

def test_unshared_run_refuses_before_lock_and_probes():
    for name, guest in UNSHARED_RAWS.items():
        harness = with_guest(Harness(), guest)
        result = harness.run(raw=guest_raw())
        assert result.status == 1 and not result.suite_issued, name
        assert harness.first_line == f"Environment: macos-guest {DASH} {GUEST_NAME}", name
        assert harness.out.getvalue() == harness.first_line + "\n", name
        assert harness.processes.probes == [] and harness.processes.issued == [], name
        assert harness.lock.holds == 0 and harness.files.written == [], name
        lines = harness.err.getvalue().splitlines()
        assert lines[0] == UNSHARED_LINES.format(checkout=WORKTREE, guest=GUEST_NAME), name
        assert lines[-1] == CLOSING, name
    with_shares = with_guest(Harness(), UNSHARED_RAWS["no match"])
    with_shares.run(raw=guest_raw())
    assert with_shares.err.getvalue().splitlines()[1:] == [
        "The shares the guest is started with: /work/products.",
        "The checkout has to be under one of those folders, or the guest has to be started with "
        "a share that holds it.", CLOSING]

def test_the_refusal_lists_every_host_folder_as_given_in_order():
    harness = with_guest(Harness(), {"name": GUEST_NAME, "shares": [
        {"host": "/h/b/", "guest": "/g/b"}, {"host": "/h/a", "guest": "/g/a"}]})
    harness.run(raw=guest_raw())
    assert harness.err.getvalue().splitlines()[1] == (
        "The shares the guest is started with: /h/b/, /h/a.")

def test_a_refusal_completes_while_a_different_guest_run_holds_the_lock(tmp_path):
    lock_file = tmp_path / "guest.lock"
    holder = gate_suite.FileGuestLock(lock_file)
    harness = with_guest(Harness(guest_lock=gate_suite.FileGuestLock(lock_file)),
                         UNSHARED_RAWS["no match"])
    with holder.hold():  # a run that asked for the lock would never return
        result = harness.run(raw=guest_raw())
    assert result.status == 1
    assert harness.processes.probes == []

def test_mapped_readiness_retains_existing_failure_contracts():
    for name in ("missing guest", "unreachable guest", "invisible token"):
        harness = _guest_outcomes()[name]
        assert harness.processes.issued == [], name
        assert harness.err.getvalue().endswith(CLOSING + "\n"), name
    invisible = _guest_outcomes()["invisible token"]
    assert (f"the macOS guest {GUEST_NAME} cannot see this run's checkout, {WORKTREE}."
            in invisible.err.getvalue())
    stopped = Harness()
    stopped.processes.when("tart", "list", result=gate_suite.Completed(
        0, json.dumps([{"Name": GUEST_NAME, "State": "stopped"}]), ""))
    assert stopped.run(raw=guest_raw()).status == 1
    assert f"gate_suite: the macOS guest {GUEST_NAME} is not running." in stopped.err.getvalue()
    assert stopped.processes.probes == [["tart", "list", "--format", "json"]]

def _record(path: str, role: str, what: str) -> None:
    with open(path, "a") as log:
        log.write(f"{role} {what}\n")
        log.flush()

class _LoggedProcesses(FakeProcesses):
    def __init__(self, events: Events, role: str, log: str, release: str, status: int) -> None:
        super().__init__(events)
        self.role, self.log, self.release = role, log, release
        self.suite = gate_suite.Completed(status, f"{role} out\n", "")

    def probe(self, argv: list[str]):
        _record(self.log, self.role, "probe")
        return super().probe(argv)

    def issue(self, argv: list[str], *, cwd: str):
        _record(self.log, self.role, "suite-start")
        while self.role == "A" and not os.path.exists(self.release):
            time.sleep(0.01)
        _record(self.log, self.role, "suite-end")
        return super().issue(argv, cwd=cwd)

class _AnnouncedLock(gate_suite.FileGuestLock):
    def __init__(self, path: Path, announce) -> None:
        super().__init__(path)
        self._announce = announce

    def hold(self):
        self._announce("lock-attempt")
        return super().hold()

def _guest_process(role: str, lock_file: str, log: str, release: str, status: int, results):
    """One independent gate process: its own host, its own lock adapter, the shared lock file."""
    harness = Harness()
    harness.processes = _LoggedProcesses(harness.events, role, log, release, status)
    pools = create_autospec(gate_suite.ThreadPools, spec_set=True, instance=True)
    host = gate_suite.Host(
        files=harness.files, contract=lambda worktree, project, key: harness.contract,
        processes=harness.processes, new_token=lambda: TOKEN, core_root=CORE,
        guest_lock=_AnnouncedLock(Path(lock_file), lambda what: _record(log, role, what)),
        guest_job=harness.guest_job, pools=pools)
    harness.host = host
    result = harness.run(raw=guest_raw())
    # The pool's calls go to the parent to judge: a check failing here would leave it waiting on
    # the queue.
    results.put((role, [str(received) for received in pools.mock_calls], result.status,
                 harness.out.getvalue(), harness.err.getvalue()))

def _wait_for(log: Path, line: str, writer) -> None:
    """Wait until `writer`, which cannot end before it has written `line`, has written it."""
    while not (log.exists() and line in log.read_text().splitlines()):
        assert writer.is_alive(), f"the process ended without writing {line!r}"
        time.sleep(0.01)

def test_independent_guest_processes_wait_for_suite_completion(tmp_path):
    lock_file, log, release = (str(tmp_path / name) for name in ("guest.lock", "log", "release"))
    context = multiprocessing.get_context("spawn")
    results = context.Queue()
    first = context.Process(target=_guest_process,
                            args=("A", lock_file, log, release, 3, results))
    second = context.Process(target=_guest_process,
                             args=("B", lock_file, log, release, 0, results))
    first.start()
    try:
        _wait_for(Path(log), "A suite-start", first)
        second.start()
        _wait_for(Path(log), "B lock-attempt", second)
        # B has asked for the lock while A's suite is still running: it must issue nothing.
        time.sleep(SETTLE_SECONDS)
        assert [line for line in Path(log).read_text().splitlines()
                if line.startswith("B ") and line != "B lock-attempt"] == []
        Path(release).touch()
        outcomes, pool_calls = {}, {}
        for _ in range(2):
            role, calls, *outcome = results.get()
            outcomes[role], pool_calls[role] = outcome, calls
    finally:
        for process in (first, second):
            if process.pid is not None:  # the second is started only once the first runs
                process.kill()  # after both outcomes are read, nothing is left for it to do
                process.join()
    events = Path(log).read_text().splitlines()
    assert events.index("A suite-end") < min(
        i for i, event in enumerate(events) if event.startswith("B ") and event != "B lock-attempt")
    # What each run printed and returned is what it would have been alone.
    for role, status in (("A", 3), ("B", 0)):
        alone = Harness()
        alone.processes.suite = gate_suite.Completed(status, f"{role} out\n", "")
        assert alone.run(raw=guest_raw()).status == status
        assert outcomes[role] == [status, alone.out.getvalue(), alone.err.getvalue()]
        assert pool_calls[role] == []

def test_the_lock_is_held_from_before_the_first_guest_process_until_cleanup_is_done():
    harness = Harness()
    harness.run(raw=guest_raw())
    log = harness.events.log
    kinds = [entry[:2] for entry in log]
    acquire, release = kinds.index(("lock", "acquire")), kinds.index(("lock", "release"))
    first_guest = min(i for i, entry in enumerate(kinds) if entry[0] in ("process", "files"))
    last_guest = max(i for i, entry in enumerate(kinds) if entry[0] in ("process", "files"))
    assert acquire < first_guest and release > last_guest
    assert kinds[last_guest] == ("files", "remove")
    assert log[0] == ("stdout", "write", f"Environment: macos-guest {DASH} {GUEST_NAME}\n")
    assert kinds.count(("lock", "acquire")) == 1 == kinds.count(("lock", "release"))

@pytest.mark.parametrize("outcome", ["success", "readiness", "suite-exception"])
def test_guest_lock_is_released_on_every_exit(tmp_path, outcome):
    lock_file = tmp_path / "guest.lock"
    harness = Harness(guest_lock=gate_suite.FileGuestLock(lock_file))
    if outcome == "readiness":
        harness.processes.when("tart", "list", result=gate_suite.Completed(0, "[]", ""))
    if outcome == "suite-exception":
        harness.processes.suite_error = RuntimeError("runner died")
        with pytest.raises(RuntimeError):
            harness.run(raw=guest_raw())
    else:
        harness.run(raw=guest_raw())
    assert_free(lock_file)

_HOLDER = """
import os, pathlib, signal, subprocess, sys
import gate_suite
def publish(words):
    part = pathlib.Path(sys.argv[2] + ".part")
    part.write_text(words)
    os.replace(part, sys.argv[2])
with gate_suite.FileGuestLock(pathlib.Path(sys.argv[1])).hold():
    if sys.argv[3] == "child":
        # close_fds=False passes on every descriptor that is marked inheritable.
        child = subprocess.Popen([sys.executable, "-c", "import signal; signal.pause()"],
                                 close_fds=False)
        publish(str(child.pid))
    else:
        publish("held")
        signal.pause()  # ends only on a signal
"""

def _start_holder(tmp_path: Path, mode: str) -> tuple[subprocess.Popen, Path, Path]:
    lock_file, marker = tmp_path / "guest.lock", tmp_path / "marker"
    environment = {**os.environ, "PYTHONPATH": str(Path(gate_suite.__file__).parent)}
    process = subprocess.Popen([sys.executable, "-c", _HOLDER, str(lock_file), str(marker), mode],
                               env=environment)
    try:
        while not marker.exists():
            # Read the exit first: a holder that published and then ended has still published.
            if process.poll() is not None and not marker.exists():
                pytest.fail(f"the lock holder ended with status {process.returncode}, no marker")
            time.sleep(0.01)
    except BaseException:  # a failure or the suite's timeout: nothing started is left running
        process.kill()
        process.wait()
        raise
    return process, lock_file, marker

def test_guest_lock_is_released_when_the_holding_process_is_terminated(tmp_path):
    process, lock_file, _marker = _start_holder(tmp_path, "wait")
    try:
        assert_busy(lock_file)
        process.kill()
        process.wait()
        assert_free(lock_file)
    finally:
        process.kill()

def test_guest_lock_descriptor_is_not_inherited_by_a_launched_child(tmp_path):
    process, lock_file, marker = _start_holder(tmp_path, "child")
    try:
        process.wait()
        # The holder has left its lock; its child, launched while it held it, is still alive.
        child = int(marker.read_text())
        os.kill(child, 0)
        assert_free(lock_file)
    finally:
        process.kill()
        with contextlib.suppress(OSError):
            os.kill(int(marker.read_text()), signal.SIGKILL)

def test_guest_lock_file_inode_is_stable_across_holds(tmp_path):
    lock_file = tmp_path / "guest.lock"
    lock = gate_suite.FileGuestLock(lock_file)
    with lock.hold():
        first = lock_file.stat().st_ino
    with gate_suite.FileGuestLock(lock_file).hold():
        assert lock_file.stat().st_ino == first
    assert lock_file.exists() and lock_file.stat().st_ino == first

def test_guest_lock_identity_spans_core_copies(tmp_path, monkeypatch):
    lock_file = tmp_path / "guest.lock"
    held = threading.Event()
    acquired = threading.Event()

    def other_copy() -> None:
        held.set()
        with gate_suite.FileGuestLock(lock_file).hold():
            acquired.set()

    with gate_suite.FileGuestLock(lock_file).hold():
        worker = threading.Thread(target=other_copy, daemon=True)
        worker.start()
        held.wait()
        time.sleep(SETTLE_SECONDS)
        assert not acquired.is_set()
    acquired.wait()
    worker.join()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "elsewhere"))
    production = gate_suite.build_host().guest_lock
    assert production.path == Path("/tmp/kensaiapp-macos-guest.lock")
    assert gate_suite.GUEST_LOCK_PATH == "/tmp/kensaiapp-macos-guest.lock"

def test_guest_lock_acquisition_error_issues_no_process(tmp_path):
    missing = tmp_path / "no-such-folder" / "guest.lock"
    harness = Harness(guest_lock=gate_suite.FileGuestLock(missing))
    assert run_cli(harness, "--gate", "close", inputs=guest_raw()) == 2
    reason = os.strerror(errno.ENOENT)
    assert harness.err.getvalue() == (
        "gate_suite: the lock that lets one gate at a time run in the macOS guest cannot be "
        f"taken, at {missing}: {reason}\n")
    assert harness.first_line == f"Environment: macos-guest {DASH} {GUEST_NAME}"
    assert harness.processes.probes == [] and harness.processes.issued == []
    assert harness.files.written == []

def test_non_guest_runs_bypass_a_held_guest_lock(tmp_path):
    lock_file = tmp_path / "guest.lock"
    with gate_suite.FileGuestLock(lock_file).hold():
        box = Harness(guest_lock=gate_suite.FileGuestLock(lock_file))
        box.run(raw=container_raw())  # a run that asked for the lock would never return
        assert box.processes.probes == [["podman", "info"]]
        assert box.processes.issued == [(["podman", "run", "--rm", "-v", f"{WORKTREE}:/work", "-w",
                                          "/work", "python:3.12", "sh", "-c", CARD_COMMAND],
                                         WORKTREE)]
        mac = Harness(guest_lock=gate_suite.FileGuestLock(lock_file))
        mac.run(raw=mac_raw())
        assert mac.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]
        asked = Harness(guest_lock=gate_suite.FileGuestLock(lock_file))
        asked.run(raw=None, owners_ask=True)
        assert asked.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]

def test_no_suite_and_unresolved_runs_never_enter_the_lock():
    cases = {
        "no suite": Harness(card=card_text("none")),
        "unresolved": Harness(),
        "container": Harness(),
        "owners-mac": Harness(),
    }
    cases["no suite"].run(raw=guest_raw())
    cases["unresolved"].run(raw=raw_input(ci=CI_UNREADABLE))
    cases["container"].run(raw=container_raw())
    cases["owners-mac"].run(raw=mac_raw())
    for name, harness in cases.items():
        assert harness.lock.holds == 0, name
    assert cases["no suite"].first_line == f"Environment: none {DASH} no suite"
    assert cases["unresolved"].first_line.startswith("Environment: unresolved")
    guest = Harness()
    guest.run(raw=guest_raw())
    assert guest.lock.holds == 1

HOMEBREW_PYTHONS = tuple(f"/opt/homebrew/opt/python@{version}/libexec/bin"
                         for version in ("3.11", "3.12", "3.13", "3.14"))

@pytest.mark.parametrize("language,tool,folder,versioned", [
    ("rust", "cargo", "/Users/admin/.cargo/bin", ()),
    ("swift", "swift", None, ()),
    ("shell", "bash", None, ()),
    ("python", "python3", None, HOMEBREW_PYTHONS),
    ("javascript", "node", None, ()),
    ("typescript", "node", None, ()),
])
def test_each_shipped_guest_packet_names_its_tool(language, tool, folder, versioned):
    text = (_SHIPPED_PACKETS / language / "environment.md").read_text(encoding="utf-8")
    assert gate_suite.guest_tool(language, text) == gate_suite.GuestTool(
        language, tool, folder, versioned)

PIP_CONTAINER = "PIP_ROOT_USER_ACTION=ignore python3 -m pip install --quiet pytest"

PIP_GUEST = ("PIP_BREAK_SYSTEM_PACKAGES=1 python3 -m pip install --quiet pytest && "
             'export PATH="$(python3 -m site --user-base)/bin:$PATH"')

COREPACK_INSTALL = (
    "export COREPACK_ENABLE_DOWNLOAD_PROMPT=0 && "
    "if [ \"$(node -p 'process.versions.node.split(\".\")[0]')\" -ge 25 ]; "
    "then npm install -g --force corepack; fi && corepack enable")

NONE_INSTALL = gate_suite.NO_INSTALL

@pytest.mark.parametrize("language,container,guest", [
    ("python", PIP_CONTAINER, PIP_GUEST),
    ("shell", "apt-get update -qq && DEBIAN_FRONTEND=noninteractive "
              "apt-get install -y -qq python3 python3-pytest", PIP_GUEST),
    ("typescript", COREPACK_INSTALL, COREPACK_INSTALL),
    ("javascript", NONE_INSTALL, NONE_INSTALL),
    ("rust", NONE_INSTALL, NONE_INSTALL),
    ("swift", NONE_INSTALL, NONE_INSTALL),
])
def test_each_shipped_packet_states_its_installs(language, container, guest):
    text = (_SHIPPED_PACKETS / language / "environment.md").read_text(encoding="utf-8")
    assert gate_suite.language_install(language, text) == gate_suite.LanguageInstall(
        language, container, guest)

@pytest.mark.parametrize("language,anchor", [
    ("python", "Start a container from the official Python image, `docker.io/library/python`, "
               "tagged with CI's"),
    ("typescript", "Start a container from the official Node image, `docker.io/library/node`, "
                   "tagged with CI's Node"),
])
def test_the_shipped_image_lines_the_plans_quote_still_hold(language, anchor):
    text = (_SHIPPED_PACKETS / language / "environment.md").read_text(encoding="utf-8")
    assert any(anchor in line for line in text.splitlines())
