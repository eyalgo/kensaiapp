"""Gate characterization cases: test_gate_suite_mixed_cleanup_1."""

from __future__ import annotations

import contextlib
import dataclasses
import os
from pathlib import Path
import pytest
import gate_suite
import errno

from testing.test_gate_suite_execution_support import (
    DASH,
    Events,
    FakeGuestLock,
    Harness,
    MAPPED,
    WORKTREE,
    with_guest,
)

from testing.test_gate_suite_findings_support import (
    CI_FILE,
    ci_readable,
    raw_input,
)

from testing.test_gate_suite_matrices_support import (
    CELL_TAGS,
    GUEST_LINES,
    GUEST_VERSION,
    LINUX_LINES,
    LINUX_REFS,
    MATRIX_CI_TEXT,
    MIXED_VERSIONS,
    event_indexes,
    failed_line,
    guest_passed,
    matrix_harness,
    matrix_inputs,
    mixed_harness,
    mixed_raw,
    mixed_run,
    passed_line,
    python_version,
    version_refusal,
)

from testing.test_gate_suite_resources_support import (
    CLOSING,
    GUEST_NAME,
    run_cli,
)

from testing.test_gate_suite_scheduler_support import (
    IssuedOneAtATime,
)


def guest_failed(version: str, status: int, name: str = GUEST_NAME) -> str:
    return (f"gate_suite: the run in the macOS guest {name}, toolchain {version} failed with "
            f"exit status {status}.")

class NumberedLock(FakeGuestLock):
    """The fake lock, refusing its `fail_at`th acquisition (counted from 1) as the real one does."""

    def __init__(self, events: Events, fail_at: int | None = None) -> None:
        super().__init__(events)
        self.fail_at = fail_at

    @contextlib.contextmanager
    def hold(self):
        if self.holds + 1 == self.fail_at:
            raise gate_suite.GateError("the lock cannot be taken at /tmp/lock: busy")
        with super().hold():
            yield

@pytest.mark.parametrize("platforms", [("linux", "macos"), ("macos", "linux")])
def test_mixed_linux_suites_overlap_with_guest_first_order_too(platforms):
    # CP-795, CP-804, design T9: both Linux suites start before either ends, and the gate passes.
    harness = mixed_harness()
    result = mixed_run(harness, *platforms)

    assert result.status == 0 and result.suite_issued and len(result.cells) == 3
    starts = [index for index, event in enumerate(harness.events.log)
              if event[:2] == ("process", "issue") and event[2][0] == "podman"]
    ends = [index for index, event in enumerate(harness.events.log)
            if event[:2] == ("process", "end") and event[2] in LINUX_REFS]
    assert len(starts) == len(ends) == 2 and max(starts) < min(ends)

@pytest.mark.parametrize("platforms", [("linux", "macos"), ("macos", "linux")])
def test_a_mixed_run_issued_one_at_a_time_fails_and_does_not_hang(platforms):
    # CP-1846, CP-1849, with the guest cell between the checks and the containers' results.
    harness = mixed_harness(one_at_a_time=True)

    with pytest.raises(IssuedOneAtATime):
        mixed_run(harness, *platforms)

    assert event_indexes(harness, "process", "issue")
    assert not any(event_indexes(harness, "process", "end", ref) for ref in LINUX_REFS)
    assert harness.workspaces.made
    assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made)

def test_the_one_guest_cell_has_one_serial_host_wide_hold():
    # CP-796, design T9: exactly acquire, release; everything guest-side lies inside that hold, and
    # the one guest suite runs and ends inside it.
    harness = mixed_harness()
    assert mixed_run(harness).status == 0

    log = harness.events.log
    locks = [(index, event[1]) for index, event in enumerate(log) if event[0] == "lock"]
    assert [kind for _, kind in locks] == ["acquire", "release"]
    hold = (locks[0][0], locks[1][0])
    guest_side = [index for index, event in enumerate(log)
                  if (event[:2] == ("process", "probe") and event[2][0] == "tart")
                  or (event[:2] == ("process", "pipe"))
                  or (event[:2] == ("process", "issue") and event[2][0] == "tart")
                  or (event[0] == "files" and event[1] in ("write", "remove"))]
    assert guest_side and all(hold[0] < index < hold[1] for index in guest_side)
    suites = event_indexes(harness, "process", "issue")
    guest_suites = [index for index in suites if log[index][2][0] == "tart"]
    ends = [index for index, event in enumerate(log)
            if event[:2] == ("process", "end") and str(event[2]).startswith("guest-")]
    assert len(guest_suites) == 1 and len(ends) == 1
    assert hold[0] < guest_suites[0] < ends[0] < hold[1]
    # The hold carries the checks of the whole gate as well as the guest cell's own.
    assert any(hold[0] < i < hold[1] for i in event_indexes(harness, "process", "probe"))

def test_mixed_cells_never_read_each_others_suite_writes():
    # CP-797, design T10: every suite, whichever its platform, runs in a folder of its own, made
    # from the original checkout; none runs on the checkout or on the share.
    for platforms in (("linux", "macos"), ("macos", "linux")):
        harness = mixed_harness()
        assert mixed_run(harness, *platforms).status == 0

        locations = harness.processes.locations
        assert len(locations) == 3 and len(set(locations)) == 3
        assert WORKTREE not in locations and not any(l.startswith(MAPPED) for l in locations)
        linux = [path for path in locations if path.startswith("/scratch/")]
        guest = [path for path in locations if path.startswith("/tmp/kensaiapp-gate-suite-")]
        assert sorted(linux) == sorted(harness.workspaces.made) and len(guest) == 1
        # Container copies and the guest-disk stream start from the original checkout.
        assert harness.workspaces.sources == [WORKTREE, WORKTREE]
        streams = [producer for producer, _, _ in harness.processes.pipes
                   if producer[:2] == ["tar", "-C"]]
        assert {producer[2] for producer in streams} == {WORKTREE}
        assert [consumer[-1] for _, consumer, _ in harness.processes.pipes][::1] == [
            f"{gate_suite.stop_leftovers(gate_suite.from_any_copy())}; "
            f"rm -rf /tmp/kensaiapp-gate-suite-* && mkdir /tmp/kensaiapp-gate-suite-tok{n} && "
            f"tar -C /tmp/kensaiapp-gate-suite-tok{n} -xf -" for n in (1,)]

def test_mixed_resources_are_released_on_all_exits():
    # Design T10, T11: tokens, copies and holds are let go whether the gate passed, a suite or a
    # copy failed, or a run raised.
    scenarios = {
        "passed": {},
        "failed suite": {"results": {"guest-0": gate_suite.Completed(5, "", ""),
                                     "python:3": gate_suite.Completed(4, "", "")}},
    }
    for name, kwargs in scenarios.items():
        harness = mixed_harness(**kwargs)
        mixed_run(harness)
        assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made), name
        assert harness.files.removed == [Path(WORKTREE) / ".gate_suite_token_tok1"], name
        assert [e[1] for e in harness.events.log if e[0] == "lock"] == [
            "acquire", "release"], name

    # A guest copy that fails is that cell's failure; its token and its copy are still removed.
    harness = mixed_harness()
    harness.processes.pipe_result = gate_suite.Completed(1, "", "tar: boom\n")
    result = mixed_run(harness)
    assert [cell.status for cell in result.cells] == [0, 0, 1]
    assert len(harness.files.removed) == 1
    removals = [p for p in harness.processes.probes if "; rm -rf /tmp/kensaiapp-gate-suite-tok" in p[-1]]
    assert [p[-1].rsplit("; ", 1)[1] for p in removals] == ["rm -rf /tmp/kensaiapp-gate-suite-tok1"]

    # A run that raises leaves nothing behind: the other suites finish first.
    harness = mixed_harness()
    harness.processes.raise_in_guest_suite = RuntimeError("boom")
    with pytest.raises(RuntimeError):
        mixed_run(harness)
    assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made)
    assert harness.files.removed == [Path(WORKTREE) / ".gate_suite_token_tok1"]
    assert [e[1] for e in harness.events.log if e[0] == "lock"] == ["acquire", "release"]
    assert len(event_indexes(harness, "process", "end")) == 2

    # Every container copy is made before any suite; one that fails leaves no suite issued and
    # lets the earlier copy go. Guest cells use no host workspace.
    harness = mixed_harness()
    harness.workspaces.fail_making_at = 1
    result = mixed_run(harness)
    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    assert harness.workspaces.released == harness.workspaces.made == ["/scratch/cell-0"]
    harness = mixed_harness()
    mixed_run(harness)
    assert len(harness.workspaces.made) == 2
    assert max(event_indexes(harness, "workspace", "make")) < min(
        event_indexes(harness, "process", "issue"))

def test_guest_lock_failure_returns_two_after_peer_cleanup():
    # Design T11: the one hold the guest cell takes cannot be taken; the run ends with status 2
    # once every resource is released, and no guest is started or created. The hold is taken
    # before any suite is submitted, so none was, and no container ran.
    issued = 0
    harness = mixed_harness(lock=NumberedLock(Events(), 1))
    harness.lock.events = harness.events
    status = run_cli(harness, "--gate", "close", inputs=mixed_raw(versions=MIXED_VERSIONS))

    assert status == 2
    assert harness.err.getvalue() == "gate_suite: the lock cannot be taken at /tmp/lock: busy\n"
    assert len(harness.processes.issued) == issued
    assert len(event_indexes(harness, "process", "end")) == issued
    assert len(harness.workspaces.made) == 2
    assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made)
    assert max(event_indexes(harness, "process", "end"), default=0) < min(
        event_indexes(harness, "workspace", "release"))
    assert harness.files.removed == harness.files.written
    assert all(argv[:2] in (["podman", "info"], ["podman", "run"]) or argv[:2] == ["tart", "list"]
               or argv[:2] == ["tart", "exec"] for argv in harness.processes.probes)

STREAM_RESULTS = {
    "python:3": gate_suite.Completed(0, "l0 out\n", "l0 err\n"),
    "python:3.11": gate_suite.Completed(0, "l1 out, no newline", "l1 err"),
    "guest-0": gate_suite.Completed(0, "g0 out", "g0 err\n"),
}

@pytest.mark.parametrize("platforms, statuses, expected", [
    (("linux", "macos"), (0, 0, 0), 0),
    (("linux", "macos"), (0, 0, 4), 4),
    (("linux", "macos"), (0, 3, 5), 3),
    (("macos", "linux"), (6, 0, 2), 6),
    (("macos", "linux"), (0, 0, 7), 7),
])
def test_mixed_results_replay_whole_streams_in_target_order(platforms, statuses, expected):
    # CP-799, CP-800, design T12: the cells finish in reverse, and the output is still in cell
    # order.
    order = ([*LINUX_REFS, "guest-0"] if platforms[0] == "linux"
             else ["guest-0", *LINUX_REFS])
    results = {key: dataclasses.replace(STREAM_RESULTS[key], status=status)
               for key, status in zip(order, statuses)}
    harness = mixed_harness(results=results)
    result = mixed_run(harness, *platforms)

    assert result.status == expected
    declarations = ([*LINUX_LINES, *GUEST_LINES] if platforms[0] == "linux"
                    else [*GUEST_LINES, *LINUX_LINES])
    texts = {"python:3": "python:3, arm64", "python:3.11": "python:3.11, arm64"}

    def result_line(key: str, status: int) -> str:
        if key.startswith("guest"):
            return (guest_passed(GUEST_VERSION) if status == 0
                    else guest_failed(GUEST_VERSION, status))
        return passed_line(texts[key]) if status == 0 else failed_line(texts[key], status)

    stdout = "".join(results[key].stdout for key in order)
    assert harness.out.getvalue() == (
        "\n".join(declarations) + "\n" + stdout + ("" if stdout.endswith("\n") else "\n")
        + "".join(result_line(key, status) + "\n" for key, status in zip(order, statuses)))
    assert harness.err.getvalue() == "".join(results[key].stderr for key in order)
    assert not any(line.startswith("Environment:")
                   for line in harness.out.getvalue().splitlines()[len(declarations):])

def test_completed_mixed_run_keeps_all_declared_lines():
    # CP-801, design T13: the result keeps every declared line, in order, for a passed run and a
    # completed failed one; suite output that looks like a declaration stays output.
    declared = tuple([*LINUX_LINES, *GUEST_LINES])
    spoof = f"Environment: macos-guest {DASH} {GUEST_NAME}, toolchain 9.9"

    passed = mixed_harness().run(raw=mixed_raw(versions=MIXED_VERSIONS))
    assert (passed.status, passed.environment_lines) == (0, declared)

    harness = mixed_harness(results={
        "guest-0": gate_suite.Completed(3, f"{spoof}\n", f"{spoof}\n")})
    failed = harness.run(raw=mixed_raw(versions=MIXED_VERSIONS))
    assert (failed.status, failed.environment_lines) == (3, declared)
    assert harness.out.getvalue().count(spoof) == 1
    assert harness.out.getvalue().splitlines()[-1] == guest_failed("3.11", 3)

    # A refusal before any suite keeps the declarations and has no result tail.
    harness = mixed_harness()
    harness.processes.when("tart", "list", result=gate_suite.Completed(0, "[]", ""))
    refused = harness.run(raw=mixed_raw(versions=MIXED_VERSIONS))
    assert (refused.status, refused.environment_lines) == (1, declared)
    assert not any(line.startswith("gate_suite: the run in")
                   for line in harness.out.getvalue().splitlines())

def test_single_guest_and_linux_matrix_keep_existing_calls_and_output():
    # CP-789, CP-807, design T15: a macOS-only CI with several versions is one guest run with the
    # probes it has always made and no version probe.
    harness = Harness()
    harness.files.files[Path(WORKTREE) / CI_FILE] = MATRIX_CI_TEXT
    result = harness.run(raw=raw_input(
        ci=ci_readable("macos"), candidates=[python_version(v) for v in CELL_TAGS]))
    assert result.status == 0 and result.cells == ()
    assert harness.out.getvalue() == f"Environment: macos-guest {DASH} {GUEST_NAME}\nsuite out\n"
    assert not any(p[-1].endswith(" --version") for p in harness.processes.probes)
    assert len(harness.processes.issued) == 1

    # The Linux-only matrix still runs three containers and checks no guest.
    harness = matrix_harness()
    assert harness.run(raw=matrix_inputs()).status == 0
    assert not any(p[0] == "tart" for p in harness.processes.probes)

def test_a_version_probe_that_fails_puts_its_report_between_the_two_lines():
    # change_text.md, the refusal for a guest missing a requested version: where the tool failed to
    # answer and wrote an error, today's "The check that failed reported:" line, with the last line
    # it wrote to standard error, sits between the refusal and the closing line.
    harness = mixed_harness(reports={"python3": gate_suite.Completed(
        1, "", "dyld: Library not loaded\nAbort trap: 6\n")})
    result = mixed_run(harness)

    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    refusal = version_refusal("python3", GUEST_VERSION, "python").splitlines()[0]
    assert harness.err.getvalue() == (
        f"{refusal}\nThe check that failed reported: Abort trap: 6\n{CLOSING}\n")

def test_mixed_preflight_says_podman_before_the_missing_guest():
    # CP-794: the checks stop on the first that fails, Podman's readiness first and the guest the
    # run was given after it; only Podman's reason is said.
    harness = with_guest(mixed_harness(), None)
    harness.processes.when("podman", "info", result=gate_suite.ExecutableMissing("podman"))
    result = mixed_run(harness)

    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    assert harness.err.getvalue() == f"gate_suite: podman was not found on PATH.\n{CLOSING}\n"

@pytest.mark.parametrize("refusal", ["guest not running", "version not reported"])
def test_a_refused_preflight_lets_every_copy_token_and_hold_go(refusal):
    # CP-794 with design T10/T11: a gate stopped by the checks made before any suite leaves no
    # container copy, no token and no hold behind, and its one hold is the guest cell's.
    reports = ({"python3": gate_suite.Completed(0, "Python 3.9.6\n", "")}
               if refusal == "version not reported" else None)
    harness = mixed_harness(reports=reports)
    if refusal == "guest not running":
        harness.processes.when("tart", "list", result=gate_suite.Completed(0, "[]", ""))
    result = mixed_run(harness)

    assert result.status == gate_suite.REFUSAL_STATUS and harness.processes.issued == []
    assert len(harness.workspaces.made) == 2
    assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made)
    assert set(harness.files.written) <= set(harness.files.removed)
    assert [event[1] for event in harness.events.log if event[0] == "lock"] == [
        "acquire", "release"]
    assert not any("rm -rf /tmp/kensaiapp-gate-suite-tok" in p[-1] for p in harness.processes.probes)

def test_mixed_run_says_the_real_locks_message_when_it_cannot_be_taken(tmp_path):
    # CP-798: a guest lock that cannot be taken ends a mixed run with today's message, from the
    # real host-wide lock, and exit status 2; no suite is issued and every container copy goes.
    missing = tmp_path / "no-such-folder" / "guest.lock"
    harness = mixed_harness(lock=gate_suite.FileGuestLock(missing))
    status = run_cli(harness, "--gate", "close", inputs=mixed_raw(versions=MIXED_VERSIONS))

    assert status == 2
    assert harness.err.getvalue() == (
        "gate_suite: the lock that lets one gate at a time run in the macOS guest cannot be "
        f"taken, at {missing}: {os.strerror(errno.ENOENT)}\n")
    assert harness.processes.issued == []
    assert not any(p[0] == "tart" for p in harness.processes.probes)
    assert len(harness.workspaces.made) == 2
    assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made)
