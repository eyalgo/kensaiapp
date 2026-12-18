"""Gate characterization cases: test_gate_suite_container_cells_1."""

from __future__ import annotations

import dataclasses
import os
import shutil
from pathlib import Path
from unittest.mock import call
import pytest
import gate_suite
import subprocess

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    Harness,
    WORKTREE,
    container_raw,
)

from testing.test_gate_suite_findings_support import (
    resolve,
)

from testing.test_gate_suite_matrices_support import (
    CELL_REFS,
    CELL_TAGS,
    FakeWorkspaces,
    failed_line,
    matrix_files,
    matrix_harness,
    matrix_inputs,
    passed_line,
    CELL_CONTAINERS,
    CELL_DECLARATIONS,
)

from testing.test_gate_suite_scheduler_support import (
    IssuedOneAtATime,
    MatrixScheduler,
)


def positions(harness: Harness, kind: str, name: str) -> list[int]:
    return [index for index, event in enumerate(harness.events.log)
            if event[0] == kind and event[1] == name]

def test_three_cell_gate_proves_sources_overlap_and_status():
    for statuses, expected in (((0, 0, 0), 0), ((0, 1, 0), 1)):
        harness = matrix_harness(
            {ref: gate_suite.Completed(status, f"{ref} out\n", "")
             for ref, status in zip(CELL_REFS, statuses)})
        resolved = gate_suite.cells_of(resolve(matrix_inputs(), files=matrix_files()))
        assert [cell.sources[0].anchor for cell in resolved] == [
            f'python-version: "{tag}"' for tag in CELL_TAGS]

        result = harness.run(raw=matrix_inputs())

        log = harness.events.log
        issues, ends = positions(harness, "process", "issue"), positions(harness, "process", "end")
        assert len(issues) == len(ends) == 3 and max(issues) < min(ends)
        assert [event[2][-4] for event in log if event[:2] == ("process", "issue")] == list(
            CELL_REFS)
        assert result.environment_lines == tuple(CELL_DECLARATIONS) and result.status == expected
        results = [passed_line(text) if status == 0 else failed_line(text, status)
                   for text, status in zip(CELL_CONTAINERS, statuses)]
        assert harness.out.getvalue().splitlines()[-3:] == results

def test_a_matrix_issued_one_at_a_time_fails_and_does_not_hang():
    # CP-1846, CP-1849: one worker is the fault as the processes see it.
    harness = matrix_harness(one_at_a_time=True)

    with pytest.raises(IssuedOneAtATime):
        harness.run(raw=matrix_inputs())

    assert positions(harness, "process", "issue")
    assert positions(harness, "process", "end") == []
    assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made)

def test_matrix_replays_streams_and_results_in_cell_order():
    harness = matrix_harness({
        CELL_REFS[0]: gate_suite.Completed(0, "first out\n", "first err\n"),
        CELL_REFS[1]: gate_suite.Completed(3, "second out\nsecond more", "second err"),
        CELL_REFS[2]: gate_suite.Completed(0, "third out", "third err\n")})

    status = harness.run(raw=matrix_inputs())

    assert status.status == 3
    out, err = harness.out.getvalue(), harness.err.getvalue()
    assert out.splitlines()[:3] == CELL_DECLARATIONS
    assert out == ("\n".join(CELL_DECLARATIONS) + "\nfirst out\nsecond out\nsecond more"
                   "third out\n" + passed_line(CELL_CONTAINERS[0]) + "\n"
                   + failed_line(CELL_CONTAINERS[1], 3) + "\n" + passed_line(CELL_CONTAINERS[2])
                   + "\n")
    assert err == "first err\nsecond errthird err\n"
    # Every declaration was written before the first probe, the first copy or the first output.
    log = harness.events.log
    written = [index for index, event in enumerate(log)
               if event[:2] == ("stdout", "write") and event[2].startswith("Environment:")]
    first_work = min(positions(harness, "process", "probe")
                     + positions(harness, "workspace", "make"))
    assert len(written) == 3 and max(written) < first_work
    # Each cell ran its own private copy, with the card's command and its own image.
    assert [(argv[4], argv[-4:]) for argv, _ in harness.processes.issued] == [
        (f"{path}:/work", [reference, "sh", "-c", CARD_COMMAND])
        for path, reference in zip(harness.workspaces.made, CELL_REFS)]
    assert [cwd for _, cwd in harness.processes.issued] == harness.workspaces.made
    assert not any(line.startswith("Environment:") for line in out.splitlines()[3:])

def git(checkout: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(checkout), *args], capture_output=True, text=True,
                          check=True)
    return done.stdout.rstrip("\n")

def make_repository(root: Path) -> tuple[Path, Path]:
    main = root / "main"
    main.mkdir()
    git(main, "init", "-q", "-b", "trunk")
    git(main, "config", "user.email", "a@example.com")
    git(main, "config", "user.name", "A")
    (main / "tracked.txt").write_text("committed\n")
    git(main, "add", "tracked.txt")
    git(main, "commit", "-q", "-m", "one")
    linked = root / "linked"
    git(main, "worktree", "add", "-q", "-b", "side", str(linked))
    return main, linked

def test_cell_workspaces_keep_current_inputs_and_writes_private(tmp_path):
    main, linked = make_repository(tmp_path)
    copies = gate_suite.CheckoutCopies(gate_suite._RealFiles())
    for checkout in (main, linked):
        (checkout / "tracked.txt").write_text("edited since the commit\n")
        (checkout / "untracked.txt").write_text("not committed\n")
        head = git(checkout, "rev-parse", "HEAD")
        with copies.checkout(str(checkout)) as first, copies.checkout(str(checkout)) as second:
            first, second = Path(first), Path(second)
            assert first != second and checkout not in (first, second)
            for copy_ in (first, second):
                assert (copy_ / "tracked.txt").read_text() == "edited since the commit\n"
                assert (copy_ / "untracked.txt").read_text() == "not committed\n"
                assert (copy_ / ".git").is_dir()
                assert git(copy_, "status", "--porcelain").splitlines() == [
                    " M tracked.txt", "?? untracked.txt"]
            # A write in one cell reaches neither the other cell nor the original checkout.
            (first / "out.txt").write_text("written by a suite\n")
            git(first, "add", "tracked.txt")
            git(first, "commit", "-q", "-m", "made in a cell")
            assert not (second / "out.txt").exists() and not (checkout / "out.txt").exists()
            assert git(second, "rev-parse", "HEAD") == head == git(checkout, "rev-parse", "HEAD")
            assert git(first, "rev-parse", "HEAD") != head
        assert not first.exists() and not second.exists()
        assert (checkout / "tracked.txt").read_text() == "edited since the commit\n"

def test_cell_workspaces_keep_a_nested_repository_whole_in_either_checkout(tmp_path):
    # Design B and T8: a copy keeps the checkout's current inputs, the untracked included. Only the
    # checkout's own `.git` is replaced, as the guest copy replaces it (`^./.git`): a repository
    # nested inside the checkout is an input like any other and keeps its git data.
    main, linked = make_repository(tmp_path)
    copies = gate_suite.CheckoutCopies(gate_suite._RealFiles())
    for checkout in (main, linked):
        inner = checkout / "fixtures" / "inner"
        inner.mkdir(parents=True)
        git(inner, "init", "-q", "-b", "inner")
        with copies.checkout(str(checkout)) as copied:
            nested = Path(copied) / "fixtures" / "inner"
            assert (nested / ".git").is_dir(), checkout.name
            assert Path(git(nested, "rev-parse", "--show-toplevel")).resolve() == (
                nested.resolve()), checkout.name

@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its mode")
def test_a_cell_workspace_that_cannot_be_copied_leaves_no_folder(tmp_path):
    # Design B: a workspace is removed on failure as on success, a failed copy included — the error
    # is the caller's to report (`_CopyFailed`), and nothing is left behind for it. The copy's own
    # error names where it was copying to, which is how the test finds the folder.
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    unreadable = checkout / "unreadable.txt"
    unreadable.write_text("no one may read this\n")
    unreadable.chmod(0)
    copies = gate_suite.CheckoutCopies(gate_suite._RealFiles())
    try:
        with pytest.raises(shutil.Error) as failed:
            with copies.checkout(str(checkout)):
                pytest.fail("a copy that failed was entered")
    finally:
        unreadable.chmod(0o600)
    (_, destination, _), = failed.value.args[0]
    folder = Path(destination).parent
    assert folder.name.startswith(gate_suite.CELL_PREFIX) and not folder.exists()

def test_the_real_host_runs_each_cell_in_a_private_copy():
    # CP-773, CP-774: the host a real `run` builds can run a matrix, each cell in a copy of its own.
    assert isinstance(gate_suite.build_host().workspaces, gate_suite.CheckoutCopies)

def test_cell_workspaces_cleanup_on_every_exit():
    # A suite that passes and one that fails: every copy is let go once the suites are done.
    for failing in ({}, {CELL_REFS[1]: gate_suite.Completed(5, "", "")}):
        harness = matrix_harness(failing)
        outcome = harness.run(raw=matrix_inputs())
        assert outcome.status == (5 if failing else 0)
        assert len(harness.workspaces.made) == 3
        assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made)
        end = max(positions(harness, "process", "end"))
        assert all(index > end for index in positions(harness, "workspace", "release"))

    # A copy that fails to be made: the ones already made are let go, no suite is issued.
    harness = matrix_harness()
    harness.workspaces.fail_making_at = 2
    outcome = harness.run(raw=matrix_inputs())
    assert outcome.status == gate_suite.REFUSAL_STATUS and not outcome.suite_issued
    assert harness.processes.issued == []
    assert sorted(harness.workspaces.released) == sorted(harness.workspaces.made)
    assert len(harness.workspaces.made) == 2
    assert harness.err.getvalue() == (
        f"gate_suite: this run's checkout could not be copied to a private folder for the run in "
        f"{CELL_CONTAINERS[2]}.\nThe copy reported: No space left on device\n"
        f"{gate_suite.CLOSING_LINE}\n")
    assert harness.out.getvalue() == "\n".join(CELL_DECLARATIONS) + "\n"

    # A copy that cannot be removed is named, and the suites' results stand.
    harness = matrix_harness()
    harness.workspaces.fail_release_of = {"/scratch/cell-1"}
    outcome = harness.run(raw=matrix_inputs())
    assert outcome.status == 0
    assert harness.err.getvalue() == (
        f"gate_suite: the private copy of this run's checkout for the run in "
        f"{CELL_CONTAINERS[1]}, at /scratch/cell-1, could not be removed.\n")
    assert sorted(harness.workspaces.released) == ["/scratch/cell-0", "/scratch/cell-2"]

def test_matrix_waits_for_all_cells_and_returns_first_failure_in_cell_order():
    cases = [((0, 0, 0), 0), ((0, 5, 1), 5), ((7, 0, 0), 7), ((0, 0, 9), 9), ((2, 3, 4), 2)]
    for statuses, expected in cases:
        harness = matrix_harness({ref: gate_suite.Completed(status, "", "")
                                  for ref, status in zip(CELL_REFS, statuses)})
        outcome = harness.run(raw=matrix_inputs())
        assert outcome.status == expected and outcome.suite_issued
        # Every cell was issued and finished, whatever an earlier one returned.
        assert len(harness.processes.issued) == 3
        assert len(positions(harness, "process", "end")) == 3
        assert [cell.status for cell in outcome.cells] == list(statuses)
        assert [cell.target.tag for cell in outcome.cells] == list(CELL_TAGS)
        assert outcome.environment_lines == tuple(CELL_DECLARATIONS)

def test_matrix_not_ready_declares_every_cell_and_probes_once():
    scenarios = [
        (lambda p: p.when("podman", "info", result=gate_suite.ExecutableMissing("podman")),
         "gate_suite: podman was not found on PATH."),
        (lambda p: (p.when("podman", "info", result=gate_suite.Completed(1, "", "no socket\n")),
                    p.when("podman", "machine", result=gate_suite.Completed(0, "stopped\n", ""))),
         "gate_suite: the Podman machine is not running."),
        (lambda p: p.when("podman", "info", result=gate_suite.Completed(1, "", "no socket\n")),
         "gate_suite: Podman cannot be reached."),
    ]
    for script, message in scenarios:
        harness = matrix_harness()
        script(harness.processes)
        result = harness.run(raw=matrix_inputs())
        assert result.status == gate_suite.REFUSAL_STATUS
        assert harness.out.getvalue() == "\n".join(CELL_DECLARATIONS) + "\n"
        assert harness.err.getvalue().count(message) == 1
        assert harness.err.getvalue().endswith(f"{gate_suite.CLOSING_LINE}\n")
        assert harness.processes.issued == [] and harness.workspaces.made == []
        assert len([p for p in harness.processes.probes if p[:2] == ["podman", "info"]]) == 1
        assert result.environment_lines == tuple(CELL_DECLARATIONS)

def test_matrix_declarations_exclude_suite_environment_spoofs():
    spoof = f"Environment: container {DASH} python:9.9, arm64"
    harness = matrix_harness({
        CELL_REFS[0]: gate_suite.Completed(0, f"{spoof}\nreal output\n", f"{spoof}\n"),
        CELL_REFS[1]: gate_suite.Completed(4, spoof, ""),
        CELL_REFS[2]: gate_suite.Completed(0, "fine\n", "")})

    result = harness.run(raw=matrix_inputs())

    assert result.status == 4
    assert result.environment_lines == tuple(CELL_DECLARATIONS)
    assert harness.out.getvalue().count(spoof) == 2
    # The result lines follow the output, each on a line of its own, though the last cell's
    # output ended without a newline.
    assert harness.out.getvalue().splitlines()[-3:] == [
        passed_line(CELL_CONTAINERS[0]), failed_line(CELL_CONTAINERS[1], 4),
        passed_line(CELL_CONTAINERS[2])]

def test_singleton_execution_keeps_its_output_and_collaborator_calls():
    harness = Harness()
    harness.workspaces = FakeWorkspaces(harness.events)
    harness.host = dataclasses.replace(harness.host, workspaces=harness.workspaces)
    harness.processes.suite = gate_suite.Completed(0, "suite out\n", "")

    outcome = harness.run(raw=container_raw())

    line = f"Environment: container {DASH} python:3.12, arm64"
    assert harness.out.getvalue() == f"{line}\nsuite out\n"
    assert outcome.status == 0 and outcome.cells == ()
    assert outcome.environment_lines == (line,)
    assert harness.workspaces.made == [] and len(harness.processes.issued) == 1
    assert harness.processes.issued[0][1] == WORKTREE
    assert [p for p in harness.processes.probes] == [["podman", "info"]]

def test_the_scheduler_breaks_a_gate_no_one_else_can_reach():
    scheduler = MatrixScheduler()
    gate = scheduler.gate(2)
    refused: list[str] = []

    def enter(name: str) -> None:
        try:
            gate.wait()
        except IssuedOneAtATime:
            refused.append(name)
            raise

    # Leaving the broken pool raises too, once both calls have ended.
    with pytest.raises(IssuedOneAtATime):
        with scheduler.pool(1) as pool:
            running, queued = pool.submit(enter, "running"), pool.submit(enter, "queued")
            with pytest.raises(IssuedOneAtATime):
                running.result()
    assert sorted(refused) == ["queued", "running"]
    assert running.done and queued.done
    # Broken stays broken: even a wait whose condition holds raises.
    already_set = scheduler.signal()
    already_set.set()
    with pytest.raises(IssuedOneAtATime):
        already_set.wait()

    # Two workers can fill a gate of two, which then serves a second pair; a set signal stays set.
    scheduler = MatrixScheduler()
    gate, signal_ = scheduler.gate(2), scheduler.signal()
    with scheduler.pool(2) as pool:
        for _pair in range(2):
            first, second = pool.submit(gate.wait), pool.submit(gate.wait)
            assert (first.result(), second.result()) == (None, None)
        signal_.set()
        assert pool.submit(signal_.wait).result() is None
    signal_.wait()

    # The only running call waits for a signal while the caller waits for that call.
    scheduler = MatrixScheduler()
    signal_ = scheduler.signal()
    with pytest.raises(IssuedOneAtATime):
        with scheduler.pool(1) as pool:
            waiting = pool.submit(signal_.wait)
            with pytest.raises(IssuedOneAtATime):
                waiting.result()
    assert waiting.done

def test_the_scheduler_breaks_a_stall_a_finished_call_leaves():
    # Whichever order the threads run in, the last of them to act, the call that returns included,
    # leaves two calls at a gate of three and the caller waiting on one of them.
    scheduler = MatrixScheduler()
    gate = scheduler.gate(3)
    with pytest.raises(IssuedOneAtATime):
        with scheduler.pool(3) as pool:
            first, second = pool.submit(gate.wait), pool.submit(gate.wait)
            third = pool.submit(lambda: "left without waiting")
            with pytest.raises(IssuedOneAtATime):
                first.result()
    assert first.done and second.done and third.done

def test_the_scheduler_breaks_a_wait_no_pool_could_end():
    # CP-1846: a tool that issues the suites itself, outside the pool it was handed, waits in its
    # first suite for the others, which nothing is left to issue.
    with pytest.raises(IssuedOneAtATime):
        MatrixScheduler().gate(2).wait()

class PoolsContract:
    """What `Host.pools` promises, run against the real adapter and the fake. It leaves overlap
    out, so neither run can hang."""

    def make_pool(self, workers: int):
        raise NotImplementedError

    def test_result_returns_the_calls_value(self):
        with self.make_pool(2) as pool:
            assert pool.submit(lambda: "value").result() == "value"

    def test_positional_and_keyword_arguments_reach_the_call(self):
        def call(*args, **kwargs):
            return args, kwargs

        with self.make_pool(1) as pool:
            work = pool.submit(call, 1, 2, call="named like submit's own", cwd="/w")
            assert work.result() == ((1, 2), {"call": "named like submit's own", "cwd": "/w"})

    def test_a_calls_exception_is_raised_again_at_result(self):
        failure = OSError("the call failed")

        def call():
            raise failure

        with self.make_pool(1) as pool:
            work = pool.submit(call)
            with pytest.raises(OSError) as raised:
                work.result()
        assert raised.value is failure

    def test_leaving_the_pool_has_run_every_submitted_call(self):
        ran: list[int] = []
        with self.make_pool(2) as pool:
            for number in range(5):
                pool.submit(ran.append, number)
        assert sorted(ran) == list(range(5))

    def test_leaving_raises_nothing_for_a_failed_call_nobody_asked_about(self):
        ran: list[str] = []

        def call():
            ran.append("ran")
            raise OSError("nobody asks")

        with self.make_pool(1) as pool:
            pool.submit(call)
        assert ran == ["ran"]

class TestFakePools(PoolsContract):
    def make_pool(self, workers: int):
        return MatrixScheduler().pool(workers)

class TestRealPools(PoolsContract):
    def make_pool(self, workers: int):
        return gate_suite.ThreadPools().pool(workers)

def test_the_real_host_takes_its_pools_from_the_thread_pool_adapter():
    assert isinstance(gate_suite.build_host().pools, gate_suite.ThreadPools)
