"""Gate characterization cases: test_gate_suite_cli_1."""

from __future__ import annotations

import dataclasses
import os
from pathlib import Path
from unittest.mock import create_autospec
import pytest
import gate_suite
from gate_suite import EnvironmentKind
import json

from testing.test_gate_suite_execution_support import (
    CARD_COMMAND,
    DASH,
    Harness,
    TOKEN,
    WORKTREE,
    container_raw,
    mac_raw,
)

from testing.test_gate_suite_findings_support import (
    CI_UNREADABLE,
    CORE,
    raw_input,
    resolve,
)

from testing.test_gate_suite_resources_support import (
    run_cli,
)


def test_the_cli_runs_a_gate_and_returns_the_suite_status():
    harness = Harness()
    harness.processes.suite = gate_suite.Completed(5, "out\n", "")
    assert run_cli(harness, "--gate", "close", inputs=mac_raw()) == 5
    assert harness.first_line == f"Environment: owners-mac {DASH} no CI"

def test_the_cli_owner_option_needs_no_inputs():
    harness = Harness()
    assert run_cli(harness, "--gate", "close", "--owners-mac") == 0
    assert harness.first_line == f"Environment: owners-mac {DASH} owner's ask"

def test_the_cli_owner_ask_is_not_read_from_the_input_json():
    harness = Harness()
    raw = container_raw()
    raw["owners_mac"] = True
    raw["owners_ask"] = True
    assert run_cli(harness, "--gate", "close", inputs=raw) == 0
    assert harness.first_line.startswith("Environment: container")

def asked_by_launch(harness: Harness, value: str) -> Harness:
    harness.host = dataclasses.replace(
        harness.host, environ={gate_suite.OWNERS_MAC_VARIABLE: value})
    return harness

def test_the_cli_takes_the_launch_contexts_ask_without_the_option():
    # A walk started with the ask, on a product whose CI cannot be read: the run that called the
    # tool skipped the recipe's Step 2 and passed its evidence instead of `--owners-mac`.
    harness = asked_by_launch(Harness(), "1")
    assert run_cli(harness, "--gate", "close", inputs=raw_input(ci=CI_UNREADABLE)) == 0
    assert harness.first_line == f"Environment: owners-mac {DASH} owner's ask"
    assert harness.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]

    no_inputs = asked_by_launch(Harness(), "1")
    assert run_cli(no_inputs, "--gate", "close") == 0
    assert no_inputs.first_line == f"Environment: owners-mac {DASH} owner's ask"

@pytest.mark.parametrize("evidence", [{"ci": "linux"}, "{bad", None])
def test_the_ask_reads_no_evidence_handed_in_beside_it(evidence):
    harness = asked_by_launch(Harness(), "1")
    path = Path("/tmp/inputs.json")
    if evidence is not None:
        harness.files.files[path] = evidence if isinstance(evidence, str) else json.dumps(evidence)
    argv = ["--gate", "close", "--inputs", str(path)]
    assert run_cli(harness, *argv) == 0
    assert harness.first_line == f"Environment: owners-mac {DASH} owner's ask"

    flagged = Harness()
    if evidence is not None:
        flagged.files.files[path] = harness.files.files[path]
    assert run_cli(flagged, *argv, "--owners-mac") == 0
    assert flagged.first_line == f"Environment: owners-mac {DASH} owner's ask"

@pytest.mark.parametrize("value", ["", "0", "true", "yes", " 1", "1\n"])
def test_the_launch_context_asks_only_with_exactly_1(value):
    harness = asked_by_launch(Harness(), value)
    assert run_cli(harness, "--gate", "close", inputs=raw_input(ci=CI_UNREADABLE)) != 0
    assert harness.first_line.startswith("Environment: unresolved")
    assert harness.processes.issued == []

def test_a_host_given_no_environment_reads_no_ask_from_the_process(monkeypatch):
    monkeypatch.setenv(gate_suite.OWNERS_MAC_VARIABLE, "1")
    harness = Harness()
    assert run_cli(harness, "--gate", "close", inputs=raw_input(ci=CI_UNREADABLE)) != 0
    assert harness.first_line.startswith("Environment: unresolved")

def test_the_real_host_is_given_the_process_environment():
    assert gate_suite.build_host().environ is os.environ

def test_cli_refuses_missing_card_or_path_contract():
    no_card = Harness()
    no_card.files.files.pop(Path(WORKTREE) / "system/projects/demo/project.md")
    assert run_cli(no_card, "--gate", "close", "--owners-mac") != 0
    assert no_card.out.getvalue() == "" and no_card.processes.issued == []
    assert no_card.err.getvalue().startswith("gate_suite: ")

    no_command = Harness(card="**Product path:** .claude\n")
    assert run_cli(no_command, "--gate", "close", "--owners-mac") != 0
    assert no_command.processes.issued == [] and no_command.out.getvalue() == ""

    broken = Harness()

    def refuse(worktree, project, key):
        raise gate_suite.ContractError("missing-project-doc: no project.md")

    pools = create_autospec(gate_suite.ThreadPools, spec_set=True, instance=True)
    broken.host = gate_suite.Host(files=broken.files, contract=refuse, processes=broken.processes,
                                  new_token=lambda: TOKEN, core_root=CORE,
                                  guest_lock=broken.lock, guest_job=broken.guest_job,
                                  pools=pools)
    assert run_cli(broken, "--gate", "close", "--owners-mac") != 0
    assert pools.mock_calls == []
    assert broken.out.getvalue() == "" and broken.processes.issued == []
    assert "missing-project-doc" in broken.err.getvalue()

def test_the_cli_refuses_an_unreadable_inputs_file_and_an_unknown_gate():
    harness = Harness()
    assert run_cli(harness, "--gate", "close", "--inputs", "/nope.json") != 0
    assert harness.processes.issued == [] and harness.out.getvalue() == ""
    with pytest.raises(SystemExit):
        run_cli(Harness(), "--gate", "sealing")

def test_pure_resolution_issues_no_subprocess():
    # The resolver is called with no host at all; a subprocess would have nothing to run on.
    assert resolve(raw_input()).kind is EnvironmentKind.CONTAINER
