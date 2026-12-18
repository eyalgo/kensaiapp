"""Gate characterization cases: test_gate_suite_handed_card_1."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from unittest.mock import call, create_autospec
import pytest
import gate_suite

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    Harness,
    WORKTREE,
    card_text,
    container_raw,
    guest_raw,
    mac_raw,
)

from testing.test_gate_suite_findings_support import (
    PROJECT,
)

from testing.test_gate_suite_installs_support import (
    assert_no_whole_suite_line,
    assert_one_whole_suite_line,
    cell_harness,
    composed,
    run_cells,
    unit_tier_card,
    with_dependencies,
)


HANDED_COMMAND = "uv run --locked pytest core/tools/ core/launchers/"

CARD_PATH = Path(WORKTREE) / "system/projects/demo/project.md"

RAW_BY_KIND = {"container": container_raw, "guest": guest_raw}

def run_handed(harness: Harness, card: str, raw: dict, **replaced):
    """`run_gate_on_card` over the harness's own host and streams, handed `card`."""
    arguments = {"gate": "close", "step": "close", "card": card, "worktree": WORKTREE,
                 "project": PROJECT, "key": "key1", "inputs": raw, "owners_ask": False,
                 "host": harness.host, "out": harness.out, "err": harness.err, **replaced}
    return gate_suite.run_gate_on_card(**arguments)

def test_run_gate_on_card_issues_the_handed_cards_command():
    harness = Harness(card=card_text("echo picked-by-the-worktree"))

    result = run_handed(harness, card_text(HANDED_COMMAND), mac_raw())

    assert harness.processes.issued == [(gate_suite.mac_argv(HANDED_COMMAND), WORKTREE)]
    assert result.command == HANDED_COMMAND

def test_run_gate_on_card_needs_no_card_in_the_worktree():
    harness = Harness()
    del harness.files.files[CARD_PATH]

    result = run_handed(harness, card_text(HANDED_COMMAND), mac_raw())

    assert harness.processes.issued == [(gate_suite.mac_argv(HANDED_COMMAND), WORKTREE)]
    assert (result.command, result.suite_issued) == (HANDED_COMMAND, True)

def test_run_gate_on_card_hands_the_path_contract_its_worktree_project_and_key():
    harness = Harness()
    contract = create_autospec(gate_suite._real_contract, spec_set=True,
                               return_value=harness.contract)
    harness.host = dataclasses.replace(harness.host, contract=contract)

    run_handed(harness, card_text(HANDED_COMMAND), mac_raw())

    assert contract.mock_calls == [call(WORKTREE, PROJECT, "key1")]

def test_run_gate_on_card_issues_nothing_for_a_handed_none_card():
    harness = Harness()

    result = run_handed(harness, card_text("none"), mac_raw())

    assert harness.processes.issued == [] and result.suite_issued is False
    assert harness.out.getvalue().startswith(f"Environment: none {DASH} ")

@pytest.mark.parametrize("kind", ["container", "guest"])
def test_run_gate_on_card_runs_the_handed_cards_dependencies_command(kind):
    harness = Harness(card=with_dependencies("dep-of-the-worktree"))

    run_handed(harness, with_dependencies("dep-handed"), RAW_BY_KIND[kind]())

    [(argv, _cwd)] = harness.processes.issued
    assert composed(("dependencies", "dep-handed")) in argv[-1]
    assert "dep-of-the-worktree" not in argv[-1]

@pytest.mark.parametrize("line", [
    "**Dependencies command:** none\n", "**Dependencies command:**\n", "",
], ids=["none", "empty", "no-line"])
@pytest.mark.parametrize("kind", ["container", "guest"])
def test_run_gate_on_card_runs_no_dependencies_command_the_handed_card_does_not_name(kind, line):
    harness = Harness(card=with_dependencies("dep-of-the-worktree"))

    run_handed(harness, card_text() + line, RAW_BY_KIND[kind]())

    [(argv, _cwd)] = harness.processes.issued
    assert argv[-1].endswith(CARD_COMMAND)
    assert "dep-of-the-worktree" not in argv[-1] and "dependencies" not in argv[-1]

def test_run_gate_on_card_runs_the_handed_cards_dependencies_command_in_every_matrix_cell():
    harness = cell_harness(dependencies="dep-of-the-worktree")
    handed = with_dependencies("dep-handed")

    def handed_run(*, raw, **_ignored):
        return run_handed(harness, handed, raw)

    harness.run = handed_run
    run_cells(harness)

    argvs = [argv for argv, _cwd in harness.processes.issued]
    assert {argv[0] for argv in argvs} == {"podman", "tart"}
    assert all("dep-handed" in argv[-1] and "dep-of-the-worktree" not in argv[-1]
               for argv in argvs)

@pytest.mark.parametrize("worktree_card, handed, writes", [
    (card_text(), unit_tier_card(), True),
    (unit_tier_card(), card_text(), False),
], ids=["only-the-handed-card-names-one", "only-the-worktrees-card-names-one"])
def test_run_gate_on_card_writes_the_whole_suite_line_by_the_handed_card(
        worktree_card, handed, writes):
    harness = Harness(card=worktree_card)

    run_handed(harness, handed, mac_raw())

    if writes:
        assert_one_whole_suite_line(harness)
    else:
        assert_no_whole_suite_line(harness)

@pytest.mark.parametrize("card", [
    "**Product path:** .claude\n", "**Test command:**\n",
    "**Test command:**   <!-- only a comment -->\n",
], ids=["no-line", "empty", "comment-only"])
def test_run_gate_on_card_refuses_a_card_with_no_test_command(card):
    harness = Harness()

    with pytest.raises(gate_suite.GateError) as refused:
        run_handed(harness, card, mac_raw())

    assert str(refused.value) == (
        f"project {PROJECT}: the card it was handed has no readable `Test command:`")
    assert harness.processes.issued == [] and harness.out.getvalue() == ""

def test_run_gate_refuses_a_missing_card_before_asking_for_the_paths():
    harness = Harness()
    del harness.files.files[CARD_PATH]

    contract = create_autospec(gate_suite._real_contract, spec_set=True,
                               side_effect=gate_suite.ContractError("no paths"))
    harness.host = dataclasses.replace(harness.host, contract=contract)

    with pytest.raises(gate_suite.GateError) as refused:
        harness.run(raw=mac_raw())

    assert str(refused.value) == (
        f"project {PROJECT} has no readable `Test command:` on its card in {WORKTREE}")
    assert contract.mock_calls == []
