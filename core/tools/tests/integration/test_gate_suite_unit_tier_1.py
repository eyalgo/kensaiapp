"""Gate characterization cases: test_gate_suite_unit_tier_1."""

from __future__ import annotations

from pathlib import Path
import pytest
import gate_suite
import io

from testing.test_gate_suite_checks_support import (
    CLOSING_LINE,
    ReadOnlyFiles,
    forbidden_host,
)

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    Harness,
    TOKEN,
    WORKTREE,
    card_text,
    container_raw,
    guest_raw,
    mac_raw,
)

from testing.test_gate_suite_findings_support import (
    CI_UNREADABLE,
    FakeFiles,
    PROJECT,
    raw_input,
)

from testing.test_gate_suite_installs_support import (
    SUITE_127,
    UNIT_TIER,
    assert_no_whole_suite_line,
    assert_one_whole_suite_line,
    cell_harness,
    run_cells,
    stating_no_install,
    unit_tier_card,
    whole_suite,
    with_installs,
)

from testing.test_gate_suite_matrices_support import (
    matrix_harness,
    matrix_inputs,
)

from testing.test_gate_suite_resources_support import (
    run_cli,
)


def test_unit_tier_reader_cuts_the_trailing_comment():
    card = unit_tier_card('uv run --locked pytest -m "not slow"   <!-- unit tier -->')
    assert gate_suite.read_card_unit_tier(card) == 'uv run --locked pytest -m "not slow"'

@pytest.mark.parametrize("line, command", [
    ("**Unit-tier command:** `pytest tests/unit`", "pytest tests/unit"),
    ("Unit-tier command: pytest tests/unit", "pytest tests/unit"),
    ("**Unit-tier command:** `a` && `b`", "`a` && `b`"),
])
def test_unit_tier_reader_reads_bold_and_plain_labels_and_unwraps_one_backtick_pair(line, command):
    assert gate_suite.read_card_unit_tier(card_text() + line + "\n") == command

@pytest.mark.parametrize("card", [
    unit_tier_card("None"), unit_tier_card("NONE"), unit_tier_card("`none`"), unit_tier_card(""),
    unit_tier_card("   <!-- nothing named -->"), card_text(),
], ids=["None", "NONE", "backticked", "empty", "comment-only", "no-line"])
def test_unit_tier_reader_names_none(card):
    assert gate_suite.read_card_unit_tier(card) is None

@pytest.mark.parametrize("command", ["none", "None", "NONE", "`none`"])
def test_unit_tier_reader_ignores_the_field_on_a_card_with_no_command(command):
    assert gate_suite.read_card_unit_tier(unit_tier_card(command=command)) is None

def test_unit_tier_reader_names_the_command_on_a_card_with_no_test_command_line():
    card = f"**Product path:** .claude\n**Unit-tier command:** {UNIT_TIER}\n"
    assert gate_suite.read_card_unit_tier(card) == UNIT_TIER

def unit_tier_call(card: str | None):
    """`unit-tier` through the CLI over a read-only files collaborator, with a run host that must
    never be built. Returns (status, standard output, standard error)."""
    files = FakeFiles({} if card is None
                      else {Path(WORKTREE) / "system/projects/demo/project.md": card})
    out, err = io.StringIO(), io.StringIO()
    status = gate_suite.main(
        ["unit-tier", "--worktree", WORKTREE, "--project", PROJECT],
        unit_tier_host=gate_suite.UnitTierHost(files=ReadOnlyFiles(files)),
        host_factory=forbidden_host, stdout=out, stderr=err)
    return status, out.getvalue(), err.getvalue()

def test_unit_tier_command_prints_the_named_command_alone():
    assert unit_tier_call(unit_tier_card(f"`{UNIT_TIER}`")) == (0, f"{UNIT_TIER}\n", "")

@pytest.mark.parametrize("card", [card_text(), unit_tier_card("none"),
                                  unit_tier_card(command="none")],
                         ids=["no-line", "none", "no-test-command"])
def test_unit_tier_command_exits_1_when_the_card_names_none(card):
    assert unit_tier_call(card) == (
        1, "", f"gate_suite: project {PROJECT} names no unit-tier command on its card.\n")

def test_unit_tier_command_exits_2_without_a_readable_card():
    assert unit_tier_call(None) == (
        2, "", f"gate_suite: project {PROJECT} has no readable card in {WORKTREE}\n")

def test_unit_tier_command_builds_no_run_host():
    # `forbidden_host` raises if the command asks for the host that holds processes and the path
    # contract, and the command is given no change key.
    assert unit_tier_call(unit_tier_card())[0] == 0

def test_the_real_unit_tier_host_can_only_read():
    assert type(gate_suite.build_unit_tier_host().files) is gate_suite.ReadOnlyFiles

def carding(harness: Harness, card: str) -> Harness:
    harness.files.files[Path(WORKTREE) / "system/projects/demo/project.md"] = card
    return harness

@pytest.mark.parametrize("step", [None, "sealing", ""], ids=["missing", "unknown", "empty"])
def test_run_refuses_a_missing_or_unknown_step(step):
    harness = Harness(card=unit_tier_card())

    with pytest.raises(SystemExit) as refused:
        run_cli(harness, "--gate", "close", "--owners-mac", step=step)

    assert refused.value.code == 2
    assert harness.processes.issued == [] and harness.out.getvalue() == ""

def test_run_gate_refuses_a_step_it_does_not_know():
    harness = Harness(card=unit_tier_card())
    with pytest.raises(ValueError):
        harness.run(raw=mac_raw(), step="sealing")
    assert harness.processes.issued == []

@pytest.mark.parametrize("status", [0, 1], ids=["green", "red"])
def test_whole_suite_line_ends_stderr_on_a_green_and_a_red_run(status):
    harness = Harness(card=unit_tier_card())
    harness.processes.suite = gate_suite.Completed(status, "suite out\n", "warn\n")

    result = harness.run(raw=mac_raw())

    assert result.status == status
    assert harness.err.getvalue() == f"warn\n{whole_suite()}\n"
    assert_one_whole_suite_line(harness)

def test_whole_suite_line_starts_its_own_line():
    harness = Harness(card=unit_tier_card())
    harness.processes.suite = gate_suite.Completed(0, "", "no final newline")
    harness.run(raw=mac_raw())
    assert harness.err.getvalue() == f"no final newline\n{whole_suite()}\n"

@pytest.mark.parametrize("raw", [mac_raw, container_raw, guest_raw],
                         ids=["mac", "container", "guest"])
def test_a_run_on_a_unit_tier_card_issues_the_test_command(raw):
    harness = Harness(card=unit_tier_card())

    result = harness.run(raw=raw())

    [(argv, _cwd)] = harness.processes.issued
    assert CARD_COMMAND in argv[-1] and UNIT_TIER not in " ".join(argv)
    assert result.command == CARD_COMMAND
    assert_one_whole_suite_line(harness)

def _failed_stage(harness: Harness, stage: str) -> None:
    harness.processes.suite = gate_suite.Completed(97, "", f"{TOKEN} {stage}\n")

def _unissued_run(case: str) -> Harness:
    card = unit_tier_card()
    if case == "no-test-command":
        harness = Harness(card=unit_tier_card(command="none"))
        harness.run(raw=mac_raw())
    elif case == "refused":
        harness = Harness(card=card)
        harness.run(raw=raw_input(ci=CI_UNREADABLE))
    elif case == "unreachable":
        harness = Harness(card=card)
        harness.processes.when("tart", "list", result=gate_suite.ExecutableMissing("tart"))
        harness.run(raw=guest_raw())
    elif case == "guest-copy-failed":
        harness = Harness(card=card)
        harness.processes.pipe_result = gate_suite.Completed(1, "", "tar: broke\n")
        harness.run(raw=guest_raw())
    elif case == "no-install":
        harness = Harness(card=card)
        stating_no_install(harness, "python", "Container")
        harness.run(raw=container_raw())
    elif case == "failed-install":
        harness = Harness(card=card)
        with_installs(harness, "python", container="`i-py`")
        _failed_stage(harness, "install python")
        harness.run(raw=container_raw())
    else:
        harness = Harness(card=card + "**Dependencies command:** dep\n")
        _failed_stage(harness, "dependencies")
        harness.run(raw=container_raw())
    return harness

@pytest.mark.parametrize("case", [
    "no-test-command", "refused", "unreachable", "guest-copy-failed",
    "no-install", "failed-install", "failed-dependencies"])
def test_no_whole_suite_line_when_nothing_was_issued(case):
    harness = _unissued_run(case)

    assert_no_whole_suite_line(harness)
    said = harness.out.getvalue() + harness.err.getvalue()
    assert CLOSING_LINE in said or "Environment: none" in said

def test_a_not_ready_run_that_exited_127_writes_the_line():
    harness = Harness(card=unit_tier_card())
    harness.processes.suite = SUITE_127

    result = harness.run(raw=container_raw())

    assert result.not_ready.cause is gate_suite.NotReadyCause.TEST_TOOL_NOT_FOUND
    assert_one_whole_suite_line(harness)

def test_an_owners_ask_run_writes_the_line():
    harness = Harness(card=unit_tier_card())
    harness.run(owners_ask=True)
    assert_one_whole_suite_line(harness)

def test_a_matrix_run_writes_one_line_for_the_whole_call():
    every_cell = carding(matrix_harness(), unit_tier_card())
    every_cell.run(raw=matrix_inputs())
    assert len(every_cell.processes.issued) == 3
    assert_one_whole_suite_line(every_cell)

    one_not_ready = cell_harness(container="`c-py`", results={
        "python:3.11": gate_suite.Completed(97, "", f"{TOKEN} install python\n")})
    result = run_cells(carding(one_not_ready, unit_tier_card()))
    assert [cell.not_ready is not None for cell in result.cells] == [True, False, False]
    assert_one_whole_suite_line(one_not_ready)

@pytest.mark.parametrize("side", ["Container", "Guest"])
def test_a_matrix_whose_one_kind_of_cell_issued_writes_the_line(side):
    # The other kind states no install, so only this kind's cells ran the command.
    other = "Guest" if side == "Container" else "Container"
    harness = carding(cell_harness(), unit_tier_card())
    stating_no_install(harness, "python", other)

    run_cells(harness)

    assert_one_whole_suite_line(harness)

def test_a_matrix_run_that_issued_nowhere_writes_no_line():
    failed = f"{TOKEN} install python\n"
    every_install_failed = cell_harness(container="`c-py`", guest="`g-py`", results={
        name: gate_suite.Completed(97, "", failed)
        for name in ("python:3.11", "python:3.12", "guest-0")})
    run_cells(carding(every_install_failed, unit_tier_card()))
    assert len(every_install_failed.processes.issued) == 3
    assert_no_whole_suite_line(every_install_failed)

    no_install = carding(cell_harness(), unit_tier_card())
    for side in ("Container", "Guest"):
        stating_no_install(no_install, "python", side)
    run_cells(no_install)
    assert no_install.processes.issued == []
    assert_no_whole_suite_line(no_install)

    # The containers are submitted (none states an install) and the macOS cell then stops.
    stopped_after = carding(cell_harness(), unit_tier_card())
    stating_no_install(stopped_after, "python", "Container")
    stopped_after.processes.pipe_result = gate_suite.Completed(1, "", "tar: broke\n")
    result = run_cells(stopped_after)
    assert stopped_after.processes.pipes and stopped_after.processes.issued == []
    assert result.status == 1
    assert_no_whole_suite_line(stopped_after)

    refused_before = carding(matrix_harness(), unit_tier_card())
    refused_before.processes.when("podman", "info",
                                  result=gate_suite.ExecutableMissing("podman"))
    refused_before.run(raw=matrix_inputs())
    assert_no_whole_suite_line(refused_before)

@pytest.mark.parametrize("card", [card_text(), unit_tier_card("none")],
                         ids=["no-line", "none"])
@pytest.mark.parametrize("suite", [
    gate_suite.Completed(0, "suite out\n", "warn\n"),
    gate_suite.Completed(1, "suite out\n", "no final newline"),
], ids=["green", "red"])
def test_a_card_naming_no_unit_tier_prints_no_new_line(card, suite):
    harness = Harness(card=card)
    harness.processes.suite = suite

    harness.run(raw=mac_raw())

    assert harness.err.getvalue() == suite.stderr
    assert_no_whole_suite_line(harness)

def test_a_127_run_and_a_matrix_on_a_card_naming_no_unit_tier_print_no_new_line():
    not_found = Harness()
    not_found.processes.suite = SUITE_127
    not_found.run(raw=container_raw())
    assert not_found.err.getvalue() == (
        "sh: 1: pytest: not found\n"
        "gate_suite: the environment was not ready for the suite in python:3.12, arm64, because "
        "the test command exited 127, the status the shell gives a command it cannot find.\n")
    assert_no_whole_suite_line(not_found)

    matrix = matrix_harness()
    matrix.run(raw=matrix_inputs())
    assert matrix.err.getvalue() == ""
    assert_no_whole_suite_line(matrix)

REMOVED_NAMES = ("developer", "code-integrity", "seal", "implementation", "security", "repair")

def test_run_accepts_only_the_close_gate_and_step():
    harness = Harness()
    harness.processes.suite = gate_suite.Completed(5, "", "")

    assert run_cli(harness, "--gate", "close", inputs=mac_raw(), step="close") == 5

    for name in REMOVED_NAMES:
        for gate, step in ((name, "close"), ("close", name)):
            refused_harness = Harness()
            with pytest.raises(SystemExit) as refused:
                run_cli(refused_harness, "--gate", gate, "--owners-mac", step=step)
            assert refused.value.code == 2
            assert refused_harness.processes.issued == []

@pytest.mark.parametrize("step", ["close", "member"])
def test_whole_suite_line_names_the_step_and_command(step):
    named = gate_suite.WholeSuiteStep.CLOSE if step == "member" else step

    line = gate_suite.whole_suite_line(named, "pytest tests/")

    assert line == f"Whole-suite run: close {DASH} pytest tests/"

def test_run_gate_writes_the_close_line_only_on_a_unit_tier_card():
    unit_tier = Harness(card=unit_tier_card())
    unit_tier.run(gate="close", step="close", raw=mac_raw())
    plain = Harness()
    plain.run(gate="close", step="close", raw=mac_raw())

    assert_one_whole_suite_line(unit_tier, "close")
    assert_no_whole_suite_line(plain)

def test_issued_the_command():
    def ran(harness: Harness, raw: dict):
        return harness.run(gate="close", step="close", raw=raw)

    not_found = Harness()
    not_found.processes.suite = SUITE_127
    failed_install = Harness()
    with_installs(failed_install, "python", container="`i-py`")
    _failed_stage(failed_install, "install python")

    assert gate_suite.issued_the_command(ran(Harness(), mac_raw())) is True
    assert gate_suite.issued_the_command(ran(not_found, container_raw())) is True
    refused = ran(Harness(), raw_input(ci=CI_UNREADABLE))
    assert gate_suite.issued_the_command(refused) is False
    assert gate_suite.issued_the_command(ran(failed_install, container_raw())) is False
