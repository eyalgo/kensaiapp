"""Tests for what `core/prompts/gate_suite.md` carries, and what the skills do with the gate.

The gate tool's `run` call is carried as an executable block in the recipe alone. These tests pull
that block out of the file, fill its placeholders, and hand the resulting arguments to the real
`gate_suite.main` with the fake host `test_gate_suite.py` builds — so what runs is the written
call's own bytes, against the real tool's own resolution, readiness and execution, and nothing
starts a guest or a container. They also read the skills, which make no whole-suite run.

Held by review, not here: a complete repository inventory and a correct reading of every CI
configuration. No test establishes a run's understanding of arbitrary syntax; these tests prove the
calls and the evidence they carry.
"""

from __future__ import annotations

import contextlib
import dataclasses
import importlib.util
import json
import plistlib
import re
import shlex
import subprocess
import sys
import textwrap
import types
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

import chain_development as cd
import gate_suite
from test_deliver_change import empty_product
from test_gate_suite import (
    CARD_COMMAND,
    CHECK_INPUTS,
    CHECK_PATHS,
    CHECK_RECORD,
    CHECK_TRACKED,
    CI_NONE,
    CI_UNREADABLE,
    CheckHarness,
    DOES_NOT,
    forbidden_host,
    OWES,
    PROJECT,
    RESOLVES,
    WORKTREE,
    DASH,
    Harness,
    card_text,
    ci_readable,
    container_raw,
    guest_raw,
    mac_raw,
    raw_input,
    source,
    stage_record,
)

CORE_ROOT = Path(__file__).resolve().parent.parent
RECIPE = CORE_ROOT / "prompts" / "gate_suite.md"
INPUTS_FILE = "/private/tmp/gate-suite-inputs/inputs.json"
GATES = ("close",)
_BLOCK = re.compile(r"```sh (?P<label>[a-z-]+)\n(?P<body>.*?)```", re.DOTALL)
_REDIRECTS = {">", "2>", ">>", "2>>"}


def invocation_blocks(path: Path) -> dict[str, str]:
    """Every labelled executable block of the file, by label."""
    return {found["label"]: found["body"] for found in _BLOCK.finditer(path.read_text())}


def adopted_argv(label: str, gate: str, path: Path = RECIPE,
                 step: str = "close") -> list[str]:
    """The arguments the labelled block passes to `gate_suite.py`, its placeholders filled and its
    output redirections dropped."""
    body = invocation_blocks(path)[label].replace("\\\n", " ")
    values = {"<instance change worktree>": WORKTREE, "<project>": PROJECT, "<key>": "key1",
              "<gate>": gate, "<step>": step, "<inputs file>": INPUTS_FILE}
    for placeholder, value in values.items():
        body = body.replace(placeholder, value)
    tokens, kept, skip = shlex.split(body), [], False
    for token in tokens:
        if skip:
            skip = False
        elif token in _REDIRECTS:
            skip = True
        else:
            kept.append(token)
    script = next(position for position, token in enumerate(kept)
                  if token.endswith("/tools/gate_suite.py"))
    assert kept[script].startswith("<CORE>/")
    return kept[script + 1:]


def run_adopted(harness: Harness, label: str, gate: str, raw: dict | None = None,
                path: Path = RECIPE) -> int:
    if raw is not None:
        harness.files.files[Path(INPUTS_FILE)] = json.dumps(raw)
    return gate_suite.main(adopted_argv(label, gate, path), host=harness.host,
                           stdout=harness.out, stderr=harness.err)


_CHECK_BLOCK = re.compile(r"```sh\n(?P<body>[^`]*?gate_suite\.py\" check.*?)```", re.DOTALL)


def check_argv() -> list[str]:
    """The arguments the recipe's unlabelled check block passes to `gate_suite.py`, its placeholders
    filled with the check harness's files and its output redirections dropped."""
    found = _CHECK_BLOCK.search(RECIPE.read_text())
    assert found, "the recipe has no unlabelled check block"
    body = found["body"].replace("\\\n", " ")
    values = {"<instance change worktree>": WORKTREE, "<project>": PROJECT, "<key>": "key1",
              "<inputs file>": str(CHECK_INPUTS), "<paths file>": str(CHECK_PATHS),
              "<tracked-files list>": str(CHECK_TRACKED),
              "<decision-record file>": str(CHECK_RECORD)}
    for placeholder, value in values.items():
        body = body.replace(placeholder, value)
    kept, skip = [], False
    for token in shlex.split(body):
        if skip:
            skip = False
        elif token in _REDIRECTS:
            skip = True
        else:
            kept.append(token)
    script = next(at for at, token in enumerate(kept) if token.endswith("/tools/gate_suite.py"))
    assert kept[script].startswith("<CORE>/")
    return kept[script + 1:]


ENVIRONMENTS = {
    "guest": (guest_raw, "Environment: macos-guest — swift-guest"),
    "container": (container_raw, "Environment: container — python:3.12, arm64"),
    "mac": (mac_raw, "Environment: owners-mac — no CI"),
}


# --- the recipe's executable invocation -----------------------------------------------------------


@pytest.mark.parametrize("gate", GATES)
@pytest.mark.parametrize("environment", sorted(ENVIRONMENTS))
def test_shared_invocation_calls_real_gate_tool(gate, environment):
    make_raw, line = ENVIRONMENTS[environment]
    harness = Harness()

    status = run_adopted(harness, "invocation", gate, make_raw())

    assert status == 0
    assert harness.first_line == line
    [(argv, cwd)] = harness.processes.issued
    assert cwd == WORKTREE
    expected_head = {"guest": ["tart", "exec", "swift-guest"], "container": ["podman", "run"],
                     "mac": ["sh", "-c", CARD_COMMAND]}[environment]
    assert argv[:len(expected_head)] == expected_head
    assert "suite out" in harness.out.getvalue()


def test_the_invocation_carries_the_suites_own_exit_status():
    harness = Harness()
    harness.processes.suite = gate_suite.Completed(7, "boom\n", "bad\n")

    status = run_adopted(harness, "invocation", "close", mac_raw())

    assert status == 7
    assert harness.first_line == "Environment: owners-mac — no CI"
    assert "boom" in harness.out.getvalue() and "bad" in harness.err.getvalue()


def test_every_block_names_the_gate_tool_through_the_core_placeholder():
    blocks = invocation_blocks(RECIPE)

    assert set(blocks) == {"invocation", "invocation-owners-ask", "invocation-no-inputs"}
    for label in blocks:
        assert adopted_argv(label, "close")[0] == "run"


# --- the owner's ask is a separate input ----------------------------------------------------------


def test_shared_invocation_keeps_owner_authority_separate():
    # The sourced input and the product's own records cannot supply the ask.
    raw = container_raw()
    raw["owners_mac"] = raw["owners_ask"] = True
    raw["decisions"]["owners_mac"] = True
    harness = Harness()
    run_adopted(harness, "invocation", "close", raw)
    assert harness.first_line == "Environment: container — python:3.12, arm64"

    # A recorded choice of the owner's Mac is the product's own decision, not an ask.
    named = raw_input(override={"environment": "owners-mac", "source": source()})
    recorded = Harness()
    assert run_adopted(recorded, "invocation", "close", named) == 0
    assert recorded.first_line == "Environment: owners-mac — product's decision"
    assert recorded.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]

    # The owner's ask is the block that carries the explicit flag, and it needs no sourced input.
    asked = Harness()
    assert run_adopted(asked, "invocation-owners-ask", "close") == 0
    assert asked.first_line == "Environment: owners-mac — owner's ask"
    assert asked.processes.probes == []
    assert asked.processes.issued == [(["sh", "-c", CARD_COMMAND], WORKTREE)]


def test_shared_check_invocation_calls_the_real_check():
    argv = check_argv()
    assert argv[0] == "check"
    assert "--owners-mac" not in argv and "--gate" not in argv
    assert argv[argv.index("--decision-record") + 1] == str(CHECK_RECORD)
    cases = (
        (raw_input(languages=("python",), guest=None), 0, RESOLVES),
        (raw_input(languages=("python", "shell"), guest=None), 1, OWES),
        (raw_input(ci=CI_UNREADABLE, guest=None), 1, DOES_NOT),
    )
    for raw, status, answer in cases:
        harness = CheckHarness()
        stage_record(harness, None)
        harness.stage(raw)

        got = gate_suite.main(argv, check_host=harness.host, host_factory=forbidden_host,
                              stdout=harness.out, stderr=harness.err)

        assert got == status
        assert harness.out.getvalue().startswith(f"{answer} {DASH} ")
        assert harness.err.getvalue() == ""


def test_the_recipe_names_only_the_two_sources_of_the_owners_ask():
    text = RECIPE.read_text()

    assert "KENSAIAPP_GATE_OWNERS_MAC" in text
    assert "exactly `1`" in text
    assert "--owners-mac" in adopted_argv("invocation-owners-ask", "close")
    for label in ("invocation", "invocation-no-inputs"):
        assert "--owners-mac" not in adopted_argv(label, "close")


# --- failure and no-suite results keep the tool's own words ---------------------------------------


def test_shared_invocation_preserves_failure_and_no_suite_results():
    refused = Harness()
    assert run_adopted(refused, "invocation", "close", raw_input(ci=CI_UNREADABLE)) != 0
    assert refused.first_line.startswith("Environment: unresolved — the runner cannot be read")
    assert refused.processes.probes == [] and refused.processes.issued == []
    assert refused.err.getvalue().endswith(
        "The test command was not run, on the owner's Mac or anywhere else.\n")

    unreachable = Harness()
    unreachable.processes.when("tart", "list", result=gate_suite.ExecutableMissing("tart"))
    assert run_adopted(unreachable, "invocation", "close", guest_raw()) != 0
    assert unreachable.first_line == "Environment: macos-guest — swift-guest"
    assert unreachable.processes.issued == []

    none = Harness(card=card_text("none"))
    assert run_adopted(none, "invocation-no-inputs", "close") == 0
    assert none.first_line == "Environment: none — no suite"
    assert none.processes.probes == [] and none.processes.issued == []


# --- source-backed input of a form the tool has no name for ---------------------------------------


def test_shared_input_contract_accepts_source_backed_unfamiliar_ci():
    harness = Harness()
    pipeline = Path(WORKTREE) / "ops/pipeline.kdl"
    harness.files.files[pipeline] = 'stage "check" {\n  runner "macos-14"\n}\n'
    raw = guest_raw()
    raw["ci"] = {"finding": "readable", "runners": [{
        "platform": "macos", "source": source("ops/pipeline.kdl", 'runner "macos-14"')}]}

    assert run_adopted(harness, "invocation", "close", raw) == 0
    assert harness.first_line == "Environment: macos-guest — swift-guest"

    # The same fact with an anchor the file does not hold never resolves the environment.
    forged = Harness()
    forged.files.files[pipeline] = 'stage "check" {}\n'
    assert run_adopted(forged, "invocation", "close", raw) != 0
    assert forged.first_line.startswith("Environment: unresolved")
    assert forged.processes.issued == []


def test_an_omitted_ci_answer_is_never_no_ci():
    raw = guest_raw()
    del raw["ci"]
    harness = Harness()

    assert run_adopted(harness, "invocation", "close", raw) != 0
    assert harness.first_line.startswith("Environment: unresolved — the runner cannot be read")

    explicit = Harness()
    assert run_adopted(explicit, "invocation", "close", raw_input(ci=CI_NONE)) == 0
    assert explicit.first_line == "Environment: owners-mac — no CI"


# --- the recipe's own form ------------------------------------------------------------------------


def test_the_recipe_is_a_versioned_prompt_that_points_into_core_only_by_placeholder():
    text = RECIPE.read_text()

    assert re.match(r'---\nversion: "\d+\.\d+\.\d+"\n---\n', text)
    assert not re.findall(r"(?<![<>\w/.])core/", text)
    assert not re.findall(r"system/projects/[a-z]", text)
    assert "<CORE>/tools/gate_suite.py" in text
    assert "<CORE>/doctrine/engineering/languages/" in text


# --- one caller, and who records the evidence (CP-2225) -------------------------------------------


def test_the_recipe_names_the_close_as_its_one_caller():
    text = unwrapped(RECIPE.read_text())

    assert "**One caller runs the suite through this file: the close.**" in text
    assert "`<gate>` the gate, `close`, `<step>` the step, `close`," in text
    assert "no run the walk launches is given the variable" in text
    assert "the close runs the whole suite through Step 5's call, and no task runs it" in text
    for gone in ("Five callers", "Each copies", "development-code-integrity",
                 "development-security", "dependency-repair", "tobiishi-seal",
                 "`code-integrity`", "the calling skill's gate", "the calling skill's chain step",
                 "the seal's product", "managed walk's launch context",
                 "The chain sets it only", "The engine sets or removes",
                 "where the calling skill says", "the calling skill."):
        assert gone not in text, gone


def test_the_recipe_names_both_evidence_readers():
    [paragraph] = [unwrapped(block) for block in RECIPE.read_text().split("\n\n")
                   if block.startswith("**Two record the evidence")]

    assert "(`development-plan`) records the evidence of Steps 3 and 4 in its instruction" in (
        paragraph)
    assert "(`development-implementation`) records the same evidence in `gate_inputs.md`" in (
        paragraph)
    assert "The close reads whichever of the two the change holds." in paragraph


def test_the_recipe_blocks_are_accepted_for_the_close():
    cases = (("invocation", Harness(), mac_raw()),
             ("invocation-owners-ask", Harness(), None),
             ("invocation-no-inputs", Harness(card=card_text("none")), None))

    for label, harness, raw in cases:
        assert run_adopted(harness, label, "close", raw) == 0, label


# ==================================================================================================
# The developer's skill (development-implementation)
# ==================================================================================================

DEVELOPER_SKILL = (CORE_ROOT.parent / "skills" / "developer" / ".claude" / "skills"
                   / "development-implementation" / "SKILL.md")
DEVELOPER_PROMPTS = DEVELOPER_SKILL.parent / "prompts"


def developer_files() -> list[Path]:
    """The developer skill's text: `SKILL.md` and every phase prompt, found on disk."""
    return [DEVELOPER_SKILL, *sorted(DEVELOPER_PROMPTS.glob("*.md"))]


def developer_text() -> str:
    return "\n".join(path.read_text() for path in developer_files())


# --- the developer makes no whole-suite run (CP-2215, CP-2226) ------------------------------------


def developer_marker_body() -> str:
    """The closing marker's body template: the fenced block under the `**Body:**` bullet."""
    [body] = re.findall(r"- \*\*Body:\*\*\n\n```\n(.*?)\n```", DEVELOPER_SKILL.read_text(),
                        re.DOTALL)
    return body


def developer_paragraph(opening: str) -> str:
    """The one paragraph or list line of the developer skill that opens with `opening`."""
    [paragraph] = [line.strip() for line in developer_text().splitlines()
                   if line.strip().startswith(opening)]
    return paragraph


def test_developer_skill_issues_no_whole_suite_run():
    text = developer_text()
    calls = [block for block in re.findall(r"```(?:sh|bash)[^\n]*\n(.*?)```", text, re.DOTALL)
             if 'gate_suite.py" run' in block]
    assert calls == []
    flat = unwrapped(text)
    for instruction in ("run the test command", "Run the test command", "Run the test command**",
                        "the diff and the suite the product already has",
                        "the closing run goes through the gate tool",
                        "The closing run goes through the gate tool"):
        assert instruction not in flat, instruction
    assert "It never runs the card's whole `Test command:`" in flat
    for lane_step in ("1. **Baseline green**", "3. **Green again**"):
        step = developer_paragraph(lane_step)
        assert "project.md" not in step, lane_step
    assert "Never run the card's whole `Test command:` here." in developer_paragraph(
        "1. **Baseline green**")


def test_developer_marker_template_declares_no_suite_lines():
    body = developer_marker_body()

    for prefix in ("Suite:", "Environment:", "Whole-suite run:", "Failing:"):
        assert not [line for line in body.splitlines() if line.startswith(prefix)], prefix
    assert "The test command was not run." not in body
    assert "The environment was not ready." not in body
    for kept in ("Deferred:", "Language resolution:", "Step 1b review:",
                 "Developer Review Notes"):
        assert [line for line in body.splitlines() if line.startswith(kept)], kept
    assert body.startswith("Deferred:")


def test_developer_records_gate_inputs_on_a_change_with_no_plan():
    paragraph = developer_paragraph("**On a change with no plan, record the gate environment")

    for stated in ("gate_inputs.md", "one `## Gate environment inputs` section",
                   "one JSON block", "<CORE>/prompts/gate_suite.md` Steps 1, 3 and 4",
                   "with no owner's ask", '`"guest": null`', "before the closing marker",
                   "`developer: <key> — gate inputs`",
                   "On a card reading `Test command: none` write none.",
                   "A change with a plan written writes none either"):
        assert stated in paragraph, stated


def test_developer_task_gate_is_never_the_whole_suite():
    paragraph = developer_paragraph("**Where the run holds no unit-tier command, every suite")

    assert "is narrower than the whole suite" in paragraph
    assert "No task runs the card's whole `Test command:`." in paragraph
    assert "is not run as written: run the task's own tests by their ids in its place" in paragraph
    assert "`Task <N> gate narrowed — " in paragraph
    assert "- Task N gate narrowed — " in developer_marker_body()


# ==================================================================================================
# The code-integrity run (development-code-integrity)
# ==================================================================================================

INTEGRITY_SKILL = (CORE_ROOT.parent / "skills" / "senior-engineer" / ".claude" / "skills"
                   / "development-code-integrity" / "SKILL.md")

# --- code integrity makes no whole-suite run (CP-2218) --------------------------------------------


def test_integrity_skill_issues_no_whole_suite_run():
    text = INTEGRITY_SKILL.read_text()
    calls = [block for block in re.findall(r"```(?:sh|bash)[^\n]*\n(.*?)```", text, re.DOTALL)
             if 'gate_suite.py" run' in block]
    assert calls == []
    flat = unwrapped(text)
    for instruction in ("full-card run", "Run the suite", "Run the suite again",
                        "issue it through the gate tool",
                        "goes through the gate tool"):
        assert instruction not in flat, instruction
    for stated in ("never run the card's whole `Test command:`",
                   "Run the tests this review adds, fixes or reaches by their ids",
                   "Where the card names a unit-tier command, you may run that too",
                   "**Run the tests first**", "**Run the same tests again.**",
                   "Run the tests (§ *How the tests get run*, below), then commit the tests",
                   "A card reading `Test command: none` is a product with"):
        assert stated in flat, stated


def test_integrity_report_carries_no_environment_or_whole_suite_lines():
    text = unwrapped(INTEGRITY_SKILL.read_text())

    for gone in ("Environment:", "Whole-suite run", "## Whole-suite runs",
                 "environment-not-ready", "The test command was not run.",
                 "refused or could not reach its environment"):
        assert gone not in text, gone
    assert "line after the title declares `Integrity: pass` or `Integrity: stopped`" in text


def test_integrity_deferrals_read_no_failing_line():
    text = unwrapped(INTEGRITY_SKILL.read_text())

    assert "Failing:" not in text
    assert "the test's own location. The closing marker names no failing case." in text


def test_integrity_interactive_runner_discovery_is_preserved():
    text = INTEGRITY_SKILL.read_text()

    assert "infer the project's test runner from the codebase" in text
    assert "gate_suite.py" not in text[text.index("**Interactive mode:** infer"):
                                       text.index("**Language packets")]


# ==================================================================================================
# The security run (development-security)
# ==================================================================================================

SECURITY_SKILL = (CORE_ROOT.parent / "skills" / "senior-engineer" / ".claude" / "skills"
                  / "development-security" / "SKILL.md")


SECURITY_PROMPT = SECURITY_SKILL.parent / "prompts" / "rich.md"


# --- security makes no whole-suite run (CP-2219) --------------------------------------------------


def test_security_skill_issues_no_whole_suite_run():
    for path in (SECURITY_SKILL, SECURITY_PROMPT):
        text = path.read_text()
        calls = [block for block in re.findall(r"```(?:sh|bash)[^\n]*\n(.*?)```", text, re.DOTALL)
                 if 'gate_suite.py" run' in block]
        assert calls == [], path.name
        flat = unwrapped(text)
        for instruction in ("Run the suite through the gate tool", "the suite call",
                            "Prove it with the suite", "§ *The suite*",
                            "<CORE>/prompts/gate_suite.md"):
            assert instruction not in flat, (path.name, instruction)
    assert "This skill makes no run of the card's `Test command:`." in unwrapped(
        SECURITY_SKILL.read_text())


def test_security_keeps_a_bump_and_a_hole_fix_for_the_close_to_prove():
    for path in (SECURITY_SKILL, SECURITY_PROMPT):
        flat = unwrapped(path.read_text())
        for resting_on_a_result in ("undone", "green suite", "suite green", "suite stays green",
                                    "keeps the suite green", "a red suite"):
            assert resting_on_a_result not in flat, (path.name, resting_on_a_result)
    skill = unwrapped(SECURITY_SKILL.read_text())
    assert ("A major bump and a hole fix are each kept, and their proof is the close's "
            "whole-suite run") in skill
    assert "`close-suite-red`, with the fix still on the branch for the owner." in skill
    assert "The close's whole-suite run, after this review, is its proof" in unwrapped(
        SECURITY_PROMPT.read_text())


def test_security_report_shape_holds_no_whole_suite_section():
    text = SECURITY_SKILL.read_text()
    [shape] = re.findall(r"```markdown\n(.*?)\n```", text, re.DOTALL)

    assert "## Not checked" in shape
    assert "a suite that would not run" not in shape
    for gone in ("## Whole-suite runs", "Whole-suite run:", "Environment:"):
        assert gone not in text, gone


# ==================================================================================================
# The dependency repair (dependency-repair)
# ==================================================================================================

REPAIR_SKILL = (CORE_ROOT.parent / "skills" / "senior-engineer" / ".claude" / "skills"
                / "dependency-repair" / "SKILL.md")
REPAIR_INTELLIGENCE = REPAIR_SKILL.parent / "intelligence" / "claude.md"
REPAIR_RULES = CORE_ROOT / "prompts" / "senior_engineer_repair_dependencies.md"
LATER_RULING = ("A later ruling stands beside them: the owner ruled on 2026-11-28 that the close "
                "alone runs the suite, so that ruling governs ruling 2's condition on the suite.")


def repair_rules_outside_the_quoted_ruling() -> str:
    """The shared repair prompt's own prose, with every block-quoted line left out."""
    lines = REPAIR_RULES.read_text().splitlines()
    return unwrapped("\n".join(line for line in lines if not line.startswith(">")))


# --- the repair makes no whole-suite run (CP-2220) ------------------------------------------------


def test_repair_skill_issues_no_whole_suite_run():
    text = REPAIR_SKILL.read_text()
    calls = [block for block in re.findall(r"```(?:sh|bash)[^\n]*\n(.*?)```", text, re.DOTALL)
             if "gate_suite.py" in block]
    assert calls == []
    flat = unwrapped(text)
    for gone in ("<CORE>/prompts/gate_suite.md", "§ *The suite*", "## The suite", "## Suite",
                 "Environment:", "suite green", "green suite", "suite is green", "suite is red",
                 "Run the suite", "the suite call", "Step 4 undid", "major bump Step 4 undoes",
                 "On `unmerged` stop here"):
        assert gone not in flat, gone
    for stated in ("### 4. No suite run",
                   "This skill makes no run of the card's `Test command:`",
                   "A bump it takes stays, a major bump included, and nothing here undoes it.",
                   "Re-run the audit once the repairs are in, and keep that output.",
                   "- **`stopped`** — the report lists a question for the owner;",
                   "- **`merged`** — nothing is asked.",
                   "A report from before the close ran the whole suite may read `unmerged`",
                   "Repair: <stopped | merged>",
                   '--merge-context "dependency-repair <key>"',
                   "- **Merge with no suite run of its own**, product repository first,",
                   "- **After `unmerged`** the allowed repairs are only on that report's branch"):
        assert stated in flat, stated
    reason = unwrapped(REPAIR_INTELLIGENCE.read_text())
    assert "apply a fixed ladder of answers, write the report, merge" in reason
    for gone in ("run the suite", "merge on green"):
        assert gone not in reason, gone
    description = text[text.index("description: >-"):text.index("when_to_use:")]
    assert "It makes no suite run" in unwrapped(description)
    assert ": " not in unwrapped(description.removeprefix("description: >-"))


def test_repair_rules_hold_no_bump_to_a_suite_result():
    prose = repair_rules_outside_the_quoted_ruling()

    for resting_on_a_result in ("suite is green", "suite stays green", "green suite", "red suite",
                                "a red suite means", "turned the suite red", "bump is undone"):
        assert resting_on_a_result not in prose, resting_on_a_result
    for stated in ("A repair is yours to make only when both hold:",
                   "**No repair makes a suite run of its own.**",
                   "Where the fixed release is a **major** version, it is taken, and the suite's "
                   "verdict on it is the close's (§ *The edge of a repair*).",
                   "There is no fixed release yet, or adapting the code to a major bump is more "
                   "than matching a renamed identifier.",
                   "- Take a dependency fix outside the edge: an ADR or product record edited "
                   "(the exception record excepted), or a redesign.",
                   "- Take a fix a record blocks. - Write an exception"):
        assert stated in prose, stated


def test_repair_prompt_keeps_the_quoted_ruling_and_states_the_later_one():
    text = REPAIR_RULES.read_text()
    quoted = unwrapped("\n".join(line.removeprefix(">") for line in text.splitlines()
                                 if line.startswith(">")))

    assert ("2. The repair may: bump a lockfile to the audit's fixed release; match a renamed "
            "identifier; take a major bump only with the suite green.") in quoted
    assert LATER_RULING in repair_rules_outside_the_quoted_ruling()


# ==================================================================================================
# The seal's suite run (tobiishi-seal)
# ==================================================================================================

SEAL_SKILL = (CORE_ROOT.parent / "skills" / "pm" / ".claude" / "skills" / "tobiishi-seal"
              / "SKILL.md")
SEAL_DATE = "2026-10-14"


class ActionFiles:
    """The seal action's file port over a dict: the real action bytes run with nothing on disk."""

    def __init__(self, files: dict[Path, str]) -> None:
        self.files = files
        self.directories: list[Path] = []

    def read(self, path: Path) -> str:
        return self.files[path]

    def write(self, path: Path, content: str) -> None:
        self.files[path] = content

    def exists(self, path: Path) -> bool:
        return path in self.files

    def ensure_directory(self, path: Path) -> None:
        self.directories.append(path)


class ActionProcesses:
    """The seal action's process port: every call succeeds and is recorded."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def run(self, argv: list[str], *, cwd: Path):
        self.calls.append(argv)
        stdout = "0123abc\n" if "rev-parse" in argv else ""
        return types.SimpleNamespace(returncode=0, stdout=stdout, stderr="")


def unwrapped(text: str) -> str:
    """The prose with its line wrapping undone, so a sentence is matched whatever its wrap."""
    return " ".join(text.split())


def seal_action_module():
    """The `caller-seal-action` block of the seal skill, executed as the module it is."""
    text = SEAL_SKILL.read_text()
    found = re.search(r"<!-- caller-seal-action -->\n```python\n(.*?)\n```", text, re.DOTALL)
    assert found, "the seal skill has no caller-seal-action block"
    module = types.ModuleType("seal_action_under_test")
    exec(compile(found.group(1) + "\n", str(SEAL_SKILL), "exec"), module.__dict__)
    return module


NOT_HANDED = object()


def seal_setup(deferred: list[str] = (), environ: dict[str, str] | None = None,
               stray: str | None = None, size_record: object = NOT_HANDED):
    """The real action over fake ports, not yet run. Returns (the action, the files port, the
    process port, the sealed folder, the configuration path). `size_record` is the entry the
    configuration carries, none by default."""
    module = seal_action_module()
    worktree = Path("/work/instance-worktree")
    root = Path("system/projects/demo/journey/tobiishi")
    folder = worktree / root / "trail" / "key1"
    configuration = Path("/stable/action-config.json")
    seeded = {} if stray is None else {folder / "close_verdict.md": stray}
    handed = {} if size_record is NOT_HANDED else {"size_record": size_record}
    files = ActionFiles({
        folder / "change_request.md": "# Request\n",
        **seeded,
        configuration: json.dumps({
            "contract": {"instance_worktree": str(worktree), "project": "demo", "key": "key1"},
            "bookkeeping": {"date": SEAL_DATE, "deferred": list(deferred),
                            "directional": "Finish-line: demo — progress: seal", "surface": "Codex",
                            "co_authored_by": "model <noreply@example.invalid>",
                            "reasoning_effort": "high"},
            "builder": "/stable/commit_builder.py", "evidence": "/stable/seal-evidence.json",
            **handed}),
    })
    processes = ActionProcesses()
    action = module.SealAction(files=files, processes=processes, environ=dict(environ or {}))
    return action, files, processes, folder, configuration


def seal_world(deferred: list[str] = (), environ: dict[str, str] | None = None,
               stray: str | None = None):
    """Run the real action over fake ports. Returns (the files port, the process calls, the sealed
    folder). `environ` is the environment handed in, none by default; `stray` seeds a
    `close_verdict.md` in the destination, as if the move had brought one across."""
    action, files, processes, folder, configuration = seal_setup(deferred, environ, stray)
    action.seal(configuration)
    return files, processes.calls, folder


def run_seal_action(deferred: list[str] = ()):
    """Run the real action over fake ports; return (the sealed request text, the process calls)."""
    files, calls, folder = seal_world(deferred)
    return files.files[folder / "change_request.md"], calls


CLOSE_LINE = "close passed — 5 scenarios passed at 1a2b3c4"
SEALED_FOLDER = "system/projects/demo/journey/tobiishi/trail/key1"


def staged_by(calls: list[list[str]]) -> list[str]:
    """What the seal commit's `--add` named."""
    (commit,) = [argv for argv in calls if "commit" in argv and "--add" in argv]
    names = commit[commit.index("--add") + 1:]
    return names[:next((i for i, name in enumerate(names) if name.startswith("--")), len(names))]


def seal_environment(line: str) -> dict[str, str]:
    return {cd.CLOSE_VERDICT_VARIABLE: line}


def test_the_action_writes_the_handed_line_into_the_sealed_folder_and_stages_it():
    files, calls, folder = seal_world(environ=seal_environment(CLOSE_LINE))

    assert files.files[folder / "close_verdict.md"] == CLOSE_LINE + "\n"
    assert f"{SEALED_FOLDER}/close_verdict.md" in staged_by(calls)


def test_a_value_with_trailing_newlines_is_written_with_exactly_one():
    files, _calls, folder = seal_world(
                                       environ=seal_environment(CLOSE_LINE + "\n\n\n"))

    assert files.files[folder / "close_verdict.md"] == CLOSE_LINE + "\n"


@pytest.mark.parametrize("environ", [
    pytest.param({}, id="absent"),
    pytest.param(seal_environment(""), id="empty"),
    pytest.param(seal_environment("  \n\t\n"), id="whitespace-only"),
])
def test_an_empty_blank_or_absent_value_writes_no_file_and_seals_as_today(environ):
    files, calls, folder = seal_world(environ=environ)

    assert folder / "close_verdict.md" not in files.files
    assert staged_by(calls) == [f"{SEALED_FOLDER}/change_request.md"]


def test_a_handed_line_overwrites_a_stray_file_that_came_across_in_the_move():
    files, _calls, folder = seal_world(environ=seal_environment(CLOSE_LINE),
                                       stray="an earlier line\n")

    assert files.files[folder / "close_verdict.md"] == CLOSE_LINE + "\n"


def test_a_stray_file_is_moved_like_any_other_when_no_line_is_handed():
    files, calls, folder = seal_world(stray="an earlier line\n")

    assert files.files[folder / "close_verdict.md"] == "an earlier line\n"
    assert f"{SEALED_FOLDER}/close_verdict.md" not in staged_by(calls)


# --- the seal runs no suite and writes the close's record (CP-2221, CP-2213) ----------------------

CLOSE_RECORD = ("Whole-suite run: close — pytest tests/\n"
                "Environment: owners-mac — no CI\n"
                "close passed — whole suite green at 1a2b3c4; 1 scenario passed at 1a2b3c4")


def test_the_action_seals_with_no_environment_line():
    deferred = ["Deferred: task 8 — blocked — decision.md",
                "Deferred: task 2 — depends on task 8 — decision.md"]

    sealed, _calls = run_seal_action(deferred)

    assert sealed == ("# Request\n\n"
                      f"**Sealed:** {SEAL_DATE} — sealed with deferrals; merged to `main` via "
                      "`--no-ff`.\n" + "".join(line + "\n" for line in deferred))


def test_seal_skill_issues_no_gate_call():
    text = SEAL_SKILL.read_text()
    calls = [block for block in re.findall(r"```(?:sh|bash)[^\n]*\n(.*?)```", text, re.DOTALL)
             if "gate_suite.py" in block]
    assert calls == []
    flat = unwrapped(text)
    for gone in ("gate_suite", "Suite:", "Failing:", "Environment: ",
                 "environment_line", "whole_suite_line", "Whole-suite run: seal",
                 "and run the suite",
                 "then run the suite", "advance/suite", "no-suite call", "passing line"):
        assert gone not in flat, gone
    step = text[text.index("### Step 1a"):text.index("### Step 1b")]
    assert step.startswith("### Step 1a — Take main's advance\n")
    assert "commit_builder.py\" --repo \"$WORKTREE\" advance --from main" in step
    assert "This step runs no suite and calls no gate tool" in unwrapped(step)


def test_the_action_writes_a_multi_line_close_record_unchanged():
    files, calls, folder = seal_world(environ=seal_environment(CLOSE_RECORD + "\n\n"))

    assert files.files[folder / "close_verdict.md"] == CLOSE_RECORD + "\n"
    assert f"{SEALED_FOLDER}/close_verdict.md" in staged_by(calls)

    handed_none, _calls, folder = seal_world()
    assert folder / "close_verdict.md" not in handed_none.files


# --- a seal handed no record of the close's whole-suite run refuses (CP-2234, CP-2235) ------------

CHECK_CARD = Path("/work/instance/system/projects/demo/project.md")
SEAL_COMMAND = "pytest tests/"
RECORD_LESS = [pytest.param({}, id="absent"),
               pytest.param(seal_environment(""), id="empty"),
               pytest.param(seal_environment("  \n\t\n"), id="blank")]
HANDED_NO_RECORD = "The seal was handed no record of the close's whole-suite run."
NOTHING_MOVED = "Nothing was advanced, joined, sealed, merged or removed."
NAMES_A_COMMAND = (
    f"{HANDED_NO_RECORD} The project card on `main` reads `Test command: {{command}}`. On a card "
    "that names a command, the seal takes a change to `main` only with the record of the "
    "close's whole-suite run. "
    f"{NOTHING_MOVED} Walk the change again. Its close runs the whole suite once, and a close "
    "that passes hands the seal the record.")
EMPTY_VALUE = (
    f"{HANDED_NO_RECORD} The project card on `main` has a `Test command:` line with an empty "
    "value. An empty value names no command, and only `none` says that the product has no whole "
    f"suite. {NOTHING_MOVED} Write the whole suite's command on that line, or `none` for a "
    "product with no suite, then walk the change again.")
CARD_UNREADABLE = (
    f"{HANDED_NO_RECORD} The project card on `main` cannot be read, so the seal cannot tell "
    f"whether the product has a whole suite. {NOTHING_MOVED} Make the project card on `main` "
    "readable, with a `Test command:` line that names the whole suite or reads `none`, then "
    "walk the change again.")
NO_COMMAND_LINE = (
    f"{HANDED_NO_RECORD} The project card on `main` has no `Test command:` line, so the seal "
    f"cannot tell whether the product has a whole suite. {NOTHING_MOVED} Add a `Test command:` "
    "line to that card that names the whole suite or reads `none`, then walk the change again.")


@contextlib.contextmanager
def close_check_module():
    """The `caller-close-check` block of the seal skill, executed as the module it is."""
    text = SEAL_SKILL.read_text()
    found = re.search(r"<!-- caller-close-check -->\n```python\n(.*?)\n```", text, re.DOTALL)
    assert found, "the seal skill has no caller-close-check block"
    module = types.ModuleType("seal_close_check_under_test")
    exec(compile(found.group(1) + "\n", str(SEAL_SKILL), "exec"), module.__dict__)
    yield module


@pytest.fixture
def close_check():
    with close_check_module() as module:
        yield module


def refusal_of(block, card: str | None, environ: dict[str, str]) -> str | None:
    """The block's answer on a card holding `card`, `None` for one that cannot be read."""
    files = create_autospec(block.Files, spec_set=True, instance=True)
    files.read.return_value = card
    return block.CloseCheck(files=files, environ=environ).refusal(CHECK_CARD)


@pytest.mark.parametrize("environ", RECORD_LESS)
def test_close_check_refuses_with_no_record_on_a_card_naming_a_command(close_check, environ):
    card = card_text(f"`{SEAL_COMMAND}`   <!-- the project's own suite -->")

    assert refusal_of(close_check, card, environ) == NAMES_A_COMMAND.format(command=SEAL_COMMAND)


def test_close_check_reads_the_card_it_is_handed(close_check):
    files = create_autospec(close_check.Files, spec_set=True, instance=True)
    files.read.return_value = card_text(SEAL_COMMAND)

    close_check.CloseCheck(files=files, environ={}).refusal(CHECK_CARD)

    assert files.mock_calls == [call.read(CHECK_CARD)]


@pytest.mark.parametrize("record", [
    pytest.param("close passed — Test command: none; 1 scenario passed at 1a2b3c4",
                 id="behave-alone"),
    pytest.param(f"close passed — see Whole-suite run: close — {SEAL_COMMAND}", id="mid-line"),
    pytest.param(f"  Whole-suite run: close — {SEAL_COMMAND}", id="indented"),
    pytest.param(f"Whole-suite run: seal — {SEAL_COMMAND}", id="another-step"),
])
def test_close_check_refuses_a_record_with_no_whole_suite_line(close_check, record):
    answer = refusal_of(close_check, card_text(SEAL_COMMAND), seal_environment(record))

    assert answer == NAMES_A_COMMAND.format(command=SEAL_COMMAND)


@pytest.mark.parametrize("card, expected", [
    pytest.param(None, CARD_UNREADABLE, id="unreadable"),
    pytest.param("# Project Context\n", NO_COMMAND_LINE, id="no-line"),
    pytest.param("", NO_COMMAND_LINE, id="empty-card"),
])
def test_close_check_refuses_a_card_it_cannot_read_or_with_no_command_line(close_check, card,
                                                                           expected):
    assert refusal_of(close_check, card, {}) == expected


@pytest.mark.parametrize("line", [
    "**Test command:**", "**Test command:**   <!-- not chosen yet -->", "**Test command:** ``",
])
def test_close_check_refuses_an_empty_value_and_quotes_no_command(close_check, line):
    answer = refusal_of(close_check, f"{line}\n", {})

    assert answer == EMPTY_VALUE
    assert "reads `Test command:" not in answer


def test_close_check_passes_a_record_carrying_the_whole_suite_line(close_check):
    card = card_text(SEAL_COMMAND)
    assert "Unit-tier command:" not in card

    assert refusal_of(close_check, card, seal_environment(CLOSE_RECORD)) is None


def test_close_check_no_record_refusal_ties_the_record_to_no_command(close_check):
    head = (f"{HANDED_NO_RECORD} The project card on `main` reads "
            f"`Test command: {SEAL_COMMAND}`. ")
    tail = (f" {NOTHING_MOVED} Walk the change again. Its close runs the whole suite once, and a "
            "close that passes hands the seal the record.")

    answer = refusal_of(close_check, card_text(SEAL_COMMAND), {})

    assert answer.startswith(head)
    assert answer.endswith(tail)
    rule = answer[len(head):-len(tail)]
    assert rule.endswith(".")
    assert "." not in rule[:-1]
    for pointing_back in (SEAL_COMMAND, "that command", "this command", "the command",
                          "only after its close has run"):
        assert pointing_back not in rule.lower()
    assert answer.count(SEAL_COMMAND) == 1


def test_close_check_passes_a_whole_suite_record_whatever_command_it_names(close_check):
    record = "Whole-suite run: close — pytest tests/a/"

    assert refusal_of(close_check, card_text("pytest tests/b/"), seal_environment(record)) is None


@pytest.mark.parametrize("environ", [
    *RECORD_LESS, pytest.param(seal_environment(CLOSE_RECORD), id="carrying-the-line")])
@pytest.mark.parametrize("value", ["none", "None", "NONE"])
def test_close_check_passes_a_none_card_whatever_the_record(close_check, value, environ):
    assert refusal_of(close_check, card_text(value), environ) is None


def test_close_check_variable_and_prefix_equal_the_chains_and_the_gates(close_check):
    assert close_check.CLOSE_VERDICT_VARIABLE == cd.CLOSE_VERDICT_VARIABLE
    assert close_check.WHOLE_SUITE_PREFIX == gate_suite.whole_suite_line(
        gate_suite.WholeSuiteStep.CLOSE, "")


@pytest.mark.parametrize("card", [
    "**Test command:** pytest tests/\n",
    "**Test command:** `pytest tests/`\n",
    "**Test command:** pytest tests/   <!-- the suite -->\n",
    "**Test command:** pytest tests/ <!-- a comment left open\n",
    "Test command: pytest tests/\n",
    "  **Test command:** pytest tests/\n",
    "**Test command:** `a` && `b`\n",
    "**Test command:** first\n**Test command:** second\n",
    "**Test command:**\n**Test command:** second\n",
    "**Test command:** none\n",
    "**Test command:** NONE   <!-- no code -->\n",
    "**Test command:** `none`\n",
    "**Test command:**\n",
    "# Project Context\n",
])
def test_close_check_reads_a_card_line_as_the_gate_does(close_check, card):
    read = gate_suite.read_card_command(card)

    answer = refusal_of(close_check, card, {})

    if read is not None and read.lower() == "none":
        assert answer is None
    elif read is not None:
        assert answer == NAMES_A_COMMAND.format(command=read)
    else:
        assert answer in (EMPTY_VALUE, NO_COMMAND_LINE)


def test_close_check_files_reads_none_for_a_card_it_cannot_read(close_check, tmp_path):
    (tmp_path / "not-utf8.md").write_bytes(b"\xff\xfe**Test command:** none\n")
    (tmp_path / "card.md").write_text("**Test command:** pytest — all\n", encoding="utf-8")
    files = close_check.Files()

    assert files.read(tmp_path / "missing.md") is None
    assert files.read(tmp_path / "not-utf8.md") is None
    assert files.read(tmp_path) is None
    assert files.read(tmp_path / "card.md") == "**Test command:** pytest — all\n"


def test_close_check_main_exits_by_the_refusal(close_check, tmp_path, monkeypatch, capsys):
    card = tmp_path / "project.md"
    card.write_text(card_text(SEAL_COMMAND), encoding="utf-8")

    monkeypatch.setenv(cd.CLOSE_VERDICT_VARIABLE, CLOSE_RECORD)
    assert close_check.main(["--card", str(card)]) == 0
    assert capsys.readouterr() == ("", "")

    monkeypatch.delenv(cd.CLOSE_VERDICT_VARIABLE)
    assert close_check.main(["--card", str(card)]) == 1
    assert capsys.readouterr() == ("", NAMES_A_COMMAND.format(command=SEAL_COMMAND) + "\n")

    monkeypatch.setattr(sys, "argv", [str(tmp_path / "caller-close-check.py")])  # test-isolation: allowed — the block reads its program name from the process's argv[0] and takes no argument to hand one through
    for arguments in ([], ["--card"], [str(card)], ["--other", str(card)],
                      ["--card", str(card), "extra"]):
        assert close_check.main(arguments) == 1, arguments
        assert capsys.readouterr() == (
            "", "usage: caller-close-check.py --card <the project card on main>\n"), arguments


def seal_step_one() -> str:
    text = SEAL_SKILL.read_text()
    return text[text.index("### Step 1 —"):text.index("### Step 1a")]


def test_seal_step_one_runs_the_close_check_before_the_advance(close_check):
    step = seal_step_one()
    [command] = [block for block in re.findall(r"```bash\n(.*?)```", step, re.DOTALL)
                 if "caller-close-check.py" in block]
    tokens = shlex.split(textwrap.dedent(command).replace("\\\n", " "))
    assert tokens == ["<CORE>/tools/locked_python.sh", "/absolute/stable/caller-close-check.py",
                      "--card", "$REPO_ROOT/system/projects/<project>/project.md"]
    flat = unwrapped(step)
    assert "write the close-check block (§ *Runnable caller recipes*)" in flat
    assert "**or the close check refuses**" in flat
    [halt] = [paragraph for paragraph in step.split("\n\n")
              if paragraph.startswith("**Halt** (`deliver-precondition-failed`)")]
    assert "quoting what the block printed, whole" in unwrapped(halt)

    whole = unwrapped(SEAL_SKILL.read_text())
    for gone in ("seals as it otherwise would, with no refusal",
                 "A run handed no record writes none and refuses nothing for its absence",
                 "This run judges nothing in it"):
        assert gone not in whole, gone
    assert "writes no `files_and_lines.md`, and refuses nothing for its absence." in whole
    assert "It seals with no refusal only on a project card on `main` that reads" in whole
    assert "Step 1 refuses it for that absence unless" in whole

    source = re.search(r"<!-- caller-close-check -->\n```python\n(.*?)\n```",
                       SEAL_SKILL.read_text(), re.DOTALL).group(1)
    assert "gate_suite" not in source
    assert "subprocess" not in source
    assert not hasattr(close_check, "Processes")


# --- the size record a small unit's seal writes ------------------------------------------------

LANE_VARIABLE = "KENSAIAPP_LANE"
SIZE_RECORD = "files_and_lines.md"
SIZE_KEY = "key1"
SIZE_FOLDER = f"system/projects/demo/journey/tobiishi/{SIZE_KEY}"
# A commit builder stand-in: stages the declared `--add` paths on top of what is already staged and
# commits with plain git, so the real action's own bytes run against a real repository.
STAND_IN_BUILDER = textwrap.dedent("""\
    import subprocess
    import sys

    argv = sys.argv[1:]
    repo = argv[argv.index("--repo") + 1]
    added = []
    for name in argv[argv.index("--add") + 1:]:
        if name.startswith("--"):
            break
        added.append(name)
    subject = argv[argv.index("--subject") + 1]
    subprocess.run(["git", "-C", repo, "add", *added], check=True)
    subprocess.run(["git", "-C", repo, "commit", "-q", "-m", subject], check=True)
    """)


def _git_in(repo: Path, *arguments: str) -> str:
    import subprocess
    return subprocess.run(["git", "-C", str(repo), *arguments], check=True, capture_output=True,
                          text=True).stdout


def _fixture_repository(root: Path, name: str, changes: dict[str, str]) -> Path:
    """A git repository with `main` holding one three-line file and the branch `key1` checked out,
    holding `changes` and a change folder, so its diff against `main` touches several files."""
    repo = root / name
    repo.mkdir()
    _git_in(repo, "init", "-q", "-b", "main")
    _git_in(repo, "config", "core.hooksPath", "/dev/null")
    _git_in(repo, "config", "user.name", "t")
    _git_in(repo, "config", "user.email", "t@example.invalid")
    (repo / "base.txt").write_text("one\ntwo\nthree\n")
    _git_in(repo, "add", "base.txt")
    _git_in(repo, "commit", "-q", "-m", "root")
    _git_in(repo, "checkout", "-q", "-b", SIZE_KEY)
    for relative, text in {"base.txt": "only\n", **changes}.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_text(text)
    _git_in(repo, "add", "-A")
    _git_in(repo, "commit", "-q", "-m", "the change")
    return repo


def _instance_fixture(tmp_path: Path) -> Path:
    return _fixture_repository(tmp_path, "instance", {
        "code/a.py": "x = 1\ny = 2\n", f"{SIZE_FOLDER}/change_request.md": "# Request\n"})


def _numstat(repo: Path) -> str:
    return _git_in(repo, "diff", "--numstat", f"main...{SIZE_KEY}")


def _seal_a_real_fixture(tmp_path: Path, monkeypatch, instance: Path, delivery_repos: list[str],
                         product: Path | None = None) -> Path:
    """Run the seal action's own bytes, its own `Files` and `Processes`, over the real instance
    repository (and the real product one), handing it the size record the `caller-delivery` block's
    `Caller` reads from the real worktrees. Returns the sealed folder."""
    for name, value in (("NAME", "t"), ("EMAIL", "t@example.invalid")):
        monkeypatch.setenv(f"GIT_AUTHOR_{name}", value)
        monkeypatch.setenv(f"GIT_COMMITTER_{name}", value)
    builder = tmp_path / "builder.py"
    builder.write_text(STAND_IN_BUILDER)
    contract = {"instance_worktree": str(instance), "project": "demo", "key": SIZE_KEY,
                "delivery_repos": delivery_repos, "product_worktree": str(product or instance)}
    with delivery_caller_module() as block:
        size_record = block.Caller(files=block.Files(tmp_path), processes=block.Processes(),
                                   environ=SMALL_ENVIRONMENT).size_record(contract)
    configuration = tmp_path / "configuration.json"
    configuration.write_text(json.dumps({
        "contract": contract, "size_record": size_record,
        "bookkeeping": {"date": SEAL_DATE, "deferred": [], "directional":
                        "Finish-line: demo — progress: seal", "surface": "Codex",
                        "co_authored_by": "model <noreply@example.invalid>",
                        "reasoning_effort": "high"},
        "builder": str(builder), "evidence": str(tmp_path / "evidence.json")}))
    module = seal_action_module()
    module.SealAction(files=module.Files(), processes=module.Processes(),
                      environ={}).seal(configuration)
    return instance / "system/projects/demo/journey/tobiishi/trail" / SIZE_KEY


def test_a_small_unit_seal_writes_the_size_record_equal_to_the_branchs_numstat(
        tmp_path, monkeypatch):
    instance = _instance_fixture(tmp_path)
    expected = _numstat(instance)

    folder = _seal_a_real_fixture(tmp_path, monkeypatch, instance, ["instance"])

    assert (folder / SIZE_RECORD).read_text() == "Repository: instance\n" + expected
    assert "base.txt" in expected and "code/a.py" in expected
    assert f"trail/{SIZE_KEY}/{SIZE_RECORD}" in _git_in(
        instance, "show", "--name-only", "--format=", "HEAD")


def test_a_product_in_its_own_repository_adds_a_product_block_after_the_instances(
        tmp_path, monkeypatch):
    instance = _instance_fixture(tmp_path)
    product = _fixture_repository(tmp_path, "product", {"app/b.py": "z = 3\n"})
    expected = ("Repository: instance\n" + _numstat(instance)
                + "Repository: product\n" + _numstat(product))

    folder = _seal_a_real_fixture(tmp_path, monkeypatch, instance, ["product", "instance"],
                                  product)

    assert (folder / SIZE_RECORD).read_text() == expected
    assert "app/b.py" in expected


@pytest.mark.parametrize("environ", [
    pytest.param({}, id="absent"),
    pytest.param({LANE_VARIABLE: ""}, id="empty"),
    pytest.param({LANE_VARIABLE: "full"}, id="full"),
    pytest.param({LANE_VARIABLE: "Small"}, id="another-spelling"),
])
def test_absent_empty_and_full_lane_values_write_no_size_record(environ):
    files, calls, folder = seal_world(environ=environ)

    assert folder / SIZE_RECORD not in files.files
    assert staged_by(calls) == [f"{SEALED_FOLDER}/change_request.md"]
    assert not [argv for argv in calls if "diff" in argv]


@pytest.mark.parametrize("handed", [
    pytest.param(42, id="number"),
    pytest.param(["Repository: instance\n"], id="list"),
    pytest.param(True, id="boolean"),
])
def test_an_action_handed_a_malformed_size_record_refuses_before_anything_moves(handed):
    _action, files, _processes, _folder, configuration = seal_setup(size_record=handed)
    module = seal_action_module()
    processes = create_autospec(module.Processes, spec_set=True, instance=True)
    action = module.SealAction(files=files, processes=processes, environ={})
    written_before = dict(files.files)

    with pytest.raises(ValueError):
        action.seal(configuration)

    assert processes.mock_calls == []
    assert files.directories == []
    assert files.files == written_before


def test_the_blocks_lane_variable_equals_the_chains():
    with delivery_caller_module() as caller_block:
        assert caller_block.LANE_VARIABLE == cd.LANE_VARIABLE
        assert caller_block.LANE_SMALL == cd.LANE_SMALL
    action_block = seal_action_module()
    assert not hasattr(action_block, "LANE_VARIABLE")
    assert not hasattr(action_block, "LANE_SMALL")


# --- the size record is read by the caller's preparation, before delivery starts ----------------

E2E_SEAL_DELIVERY = CORE_ROOT / "tools" / "tests" / "e2e" / "test_tobiishi_seal_delivery.py"
SEALED_SIZE_RECORD = ("system/projects/example/journey/tobiishi/trail/{key}/" + SIZE_RECORD)
SMALL_ENVIRONMENT = {LANE_VARIABLE: "small"}


def seal_e2e_module():
    """The e2e seal fixtures, loaded by file path: their directory is not on `sys.path`."""
    spec = importlib.util.spec_from_file_location("seal_e2e_fixtures", E2E_SEAL_DELIVERY)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextlib.contextmanager
def delivery_caller_module():
    """The `caller-delivery` block of the seal skill, executed as the module it is. Its dataclass
    needs the module registered in `sys.modules` while it runs, so it is removed afterwards."""
    text = SEAL_SKILL.read_text()
    found = re.search(r"<!-- caller-delivery -->\n```python\n(.*?)\n```", text, re.DOTALL)
    assert found, "the seal skill has no caller-delivery block"
    module = types.ModuleType("seal_caller_under_test")
    sys.modules[module.__name__] = module
    try:
        exec(compile(found.group(1) + "\n", str(SEAL_SKILL), "exec"), module.__dict__)
        yield module
    finally:
        sys.modules.pop(module.__name__, None)


@pytest.fixture
def delivery_block():
    with delivery_caller_module() as module:
        yield module


@pytest.fixture
def e2e():
    return seal_e2e_module()


@pytest.fixture(autouse=True)
def no_ambient_seal_variables(monkeypatch):
    """The seal action runs as a child of `deliver_change.py` and inherits the environment, so a
    test that drives delivery hands the lane through the caller's `environ` and nothing else."""
    monkeypatch.delenv(cd.CLOSE_VERDICT_VARIABLE, raising=False)
    monkeypatch.delenv(LANE_VARIABLE, raising=False)


def checked_processes(block, refuse=lambda argv: None):
    """A checked mock of the block's `Processes` that runs the real one, except where `refuse`
    answers a call itself."""
    real = block.Processes()
    port = create_autospec(block.Processes, spec_set=True, instance=True)

    def run(argv, *, cwd):
        answer = refuse(argv)
        return answer if answer is not None else real.run(argv, cwd=cwd)

    port.run.side_effect = run
    return port


def issued(port) -> list[list[str]]:
    return [call.args[0] for call in port.run.call_args_list]


def small_caller(block, managed, processes=None, environ=SMALL_ENVIRONMENT):
    managed.save()
    return block.Caller(files=block.Files(managed.root),
                        processes=processes or block.Processes(), environ=dict(environ))


def branch_numstat(e2e, worktree) -> str:
    return e2e.git(worktree, "diff", "--numstat", f"main...{e2e.KEY}").stdout


def sealed_record(e2e, managed) -> str:
    return e2e.git(managed.scenario.repos["instance"], "show",
                   "main:" + SEALED_SIZE_RECORD.format(key=e2e.KEY)).stdout


def test_a_small_seal_with_the_product_in_its_own_repository_completes_with_the_size_record(
        tmp_path, delivery_block, e2e):
    managed = e2e.Managed(tmp_path, fixed=True)
    worktrees = managed.scenario.worktrees
    expected = ("Repository: instance\n" + branch_numstat(e2e, worktrees["instance"])
                + "Repository: product\n" + branch_numstat(e2e, worktrees["product"]))
    caller = small_caller(delivery_block, managed)

    prepared = caller.prepare(managed.config_path)
    outcome = caller.deliver(prepared)

    assert outcome["status"] == "ok", outcome
    assert outcome["observations"]["stdout"] == (
        "delivery: complete\ndelivered: product,instance\ncleanup: complete\n")
    assert outcome["observations"]["exit"] == 0
    assert sealed_record(e2e, managed) == expected
    effects = [event for event in managed.log() if not e2e.read_only(event)]
    seal = effects[1]
    assert seal["product_disk"] is False
    assert seal["product_ref"][0] == 1
    assert seal["product_registrations"][0] == 0
    assert str(worktrees["product"]) not in seal["product_registrations"][1]
    assert ["seal" if "commit" in event["argv"] else
            next(role for role, repo in managed.scenario.repos.items()
                 if str(repo) == event["argv"][1])
            for event in effects] == ["product", "seal", "instance"]


def test_a_small_seal_with_the_product_inside_the_instance_writes_no_product_block(
        tmp_path, delivery_block, e2e):
    managed = e2e.Managed(tmp_path)
    expected = "Repository: instance\n" + branch_numstat(e2e, managed.worktree)
    caller = small_caller(delivery_block, managed)

    outcome = caller.deliver(caller.prepare(managed.config_path))

    assert outcome["status"] == "ok", outcome
    assert outcome["observations"]["stdout"] == (
        "delivery: complete\ndelivered: instance\ncleanup: complete\n")
    assert sealed_record(e2e, managed) == expected
    assert "Repository: product" not in sealed_record(e2e, managed)


def test_an_empty_product_branch_ends_the_record_at_the_product_line(
        tmp_path, delivery_block, e2e):
    managed = e2e.Managed(tmp_path, fixed=True)
    empty_product(managed.scenario)
    expected = "Repository: instance\n" + branch_numstat(e2e, managed.worktree) \
        + "Repository: product\n"
    caller = small_caller(delivery_block, managed)

    outcome = caller.deliver(caller.prepare(managed.config_path))

    assert outcome["status"] == "ok", outcome
    assert outcome["observations"]["stdout"] == (
        "delivery: complete\ndelivered: instance\nempty: product\ncleanup: complete\n")
    assert outcome["observations"]["exit"] == 0
    assert sealed_record(e2e, managed) == expected


@pytest.mark.parametrize("git_error", ["fatal: bad revision", ""], ids=["git-printed", "silent"])
@pytest.mark.parametrize("role", ["product", "instance"])
def test_a_failed_read_halts_before_anything_is_merged(
        tmp_path, delivery_block, e2e, role, git_error):
    managed = e2e.Managed(tmp_path, fixed=True)
    worktree = str(managed.scenario.worktrees[role])

    def fail_the_chosen_read(argv):
        if argv[:3] == ["git", "-C", worktree] and "diff" in argv and "--numstat" in argv:
            return subprocess.CompletedProcess(argv, 128, "", git_error + "\n")
        return None

    processes = checked_processes(delivery_block, fail_the_chosen_read)
    caller = small_caller(delivery_block, managed, processes)

    with pytest.raises(OSError) as refused:
        caller.prepare(managed.config_path)
    outcome = caller.refuse(managed.config_path, refused.value)

    assert outcome["status"] == "halt"
    assert outcome["halt_reason"] == "deliver-precondition-failed"
    detail = (f"the size record could not be read for the {role} repository, because git diff "
              f"--numstat main...{e2e.KEY} exited 128 in its change worktree"
              + (f": {git_error}" if git_error else ""))
    # Equality, not containment: with git silent the message ends at "worktree", never ": ".
    assert outcome["observations"]["stderr"] == f"preparation refused before delivery: {detail}"
    assert detail in Path(outcome["halt_report"]).read_text()
    assert not [argv for argv in issued(processes) if "--contract" in argv]
    for name, repo in managed.scenario.repos.items():
        assert e2e.git(repo, "rev-parse", "main").stdout.strip() == managed.scenario.tips[name]
        assert managed.scenario.worktrees[name].is_dir()
        assert e2e.git(repo, "show-ref", "--verify", "--quiet",
                       f"refs/heads/{e2e.KEY}").returncode == 0
    [directory] = tmp_path.glob("seal-caller-*")
    assert list(directory.iterdir()) == []


@pytest.mark.parametrize("environ", [
    pytest.param({}, id="absent"),
    pytest.param({LANE_VARIABLE: ""}, id="empty"),
    pytest.param({LANE_VARIABLE: "full"}, id="full"),
    pytest.param({LANE_VARIABLE: "Small"}, id="another-spelling"),
])
def test_a_seal_not_told_small_reads_no_numbers(tmp_path, delivery_block, e2e, environ):
    managed = e2e.Managed(tmp_path, fixed=True)
    processes = checked_processes(delivery_block)
    caller = small_caller(delivery_block, managed, processes, environ)

    prepared = caller.prepare(managed.config_path)

    configuration = json.loads((prepared.directory / "action-config.json").read_text())
    assert "size_record" in configuration and configuration["size_record"] is None
    assert not [argv for argv in issued(processes) if "diff" in argv]


@pytest.mark.parametrize("environ", [
    pytest.param({}, id="launched-by-hand"),
    pytest.param({LANE_VARIABLE: "full"}, id="full"),
])
def test_a_seal_not_told_small_delivers_and_commits_no_size_record(
        tmp_path, delivery_block, e2e, environ):
    managed = e2e.Managed(tmp_path, fixed=True)
    caller = small_caller(delivery_block, managed, environ=environ)

    outcome = caller.deliver(caller.prepare(managed.config_path))

    assert outcome["status"] == "ok", outcome
    assert outcome["observations"]["stdout"] == (
        "delivery: complete\ndelivered: product,instance\ncleanup: complete\n")
    added = e2e.git(managed.scenario.repos["instance"], "log", "main", "--diff-filter=A",
                    "--name-only", "--format=", "--",
                    SEALED_SIZE_RECORD.format(key=e2e.KEY)).stdout
    assert added == ""


def test_the_size_record_paragraph_says_the_numbers_are_read_before_delivery_starts():
    text = SEAL_SKILL.read_text()
    start = text.index("On a small change the chain also tells this run")
    paragraph = text[start:text.index("\n\n", start)]

    assert "before delivery starts" in unwrapped(paragraph)


# --- the login job the swift packet publishes, read by the tool, run through the adopted call ----

_GUEST_JOB_EXAMPLE = re.compile(r"```xml\n(?P<body>.*?)\n *```", re.DOTALL)
_PACKET = CORE_ROOT / "doctrine" / "engineering" / "languages" / "swift" / "environment.md"
_GUEST_NAME = "kensai-macos"
_PRODUCTS_ROOT = "/h/products"
_INSTANCE_REPOSITORY = "/h/kensai/host-instance"
_CLOSING = "The test command was not run, on the owner's Mac or anywhere else."


class _PublishedJob(gate_suite.GuestJob):
    """The packet's own login job, its placeholders filled the way the owner fills them, read
    through the tool's own reader."""

    def __init__(self) -> None:
        found = _GUEST_JOB_EXAMPLE.search(_PACKET.read_text())
        assert found, "the swift packet publishes no login job for the guest"
        self.text = (textwrap.dedent(found["body"]).replace("<path to tart>", "/h/.local/bin/tart")
                     .replace("<products root>", _PRODUCTS_ROOT)
                     .replace("<instance repository>", _INSTANCE_REPOSITORY)
                     .replace("<instance>", "host-instance"))

    def guest(self):
        return gate_suite.guest_from_arguments(
            plistlib.loads(self.text.encode())["ProgramArguments"])


def published_guest() -> gate_suite.Guest:
    return _PublishedJob().guest()


def macos_input() -> dict:
    """A plan for a macOS CI, as the recipe has it written: it gives no guest."""
    return raw_input(ci=ci_readable("macos"), guest=None)


def with_published_job(harness: Harness) -> Harness:
    harness.host = dataclasses.replace(harness.host, guest_job=_PublishedJob())
    return harness


def running_guest(harness: Harness) -> Harness:
    """The host's guest is up: `tart list` shows it running."""
    harness.processes.when("tart", "list", result=gate_suite.Completed(
        0, json.dumps([{"Name": _GUEST_NAME, "State": "running"}]), ""))
    return harness


@pytest.mark.parametrize("gate", GATES)
def test_published_guest_example_runs_two_worktrees_for_every_gate(gate):
    guest = published_guest()
    assert guest.name == _GUEST_NAME and len(guest.shares) == 2
    folders = (f"{_PRODUCTS_ROOT}/widget-app/.worktrees/k1",
               f"{_INSTANCE_REPOSITORY}/.worktrees/k2")
    guests = ("/Volumes/My Shared Files/products/widget-app/.worktrees/k1",
              "/Volumes/My Shared Files/host-instance/.worktrees/k2")
    for folder, in_guest in zip(folders, guests):
        harness = with_published_job(running_guest(Harness(run_folder=folder)))

        status = run_adopted(harness, "invocation", gate, macos_input())

        assert status == 0
        assert harness.first_line == f"Environment: macos-guest {DASH} {_GUEST_NAME}"
        # The suite builds in a copy streamed from the host onto the guest's own disk, removed
        # after the suite.
        scratch = "/tmp/kensaiapp-gate-suite-tok123"
        assert harness.processes.probes[-3:] == [
            ["tart", "exec", _GUEST_NAME, "sh", "-c",
             f"test -f {shlex.quote(in_guest + '/.gate_suite_token_tok123')}"],
            ["tart", "exec", _GUEST_NAME, "sh", "-c", "command -v python3"],
            ["tart", "exec", _GUEST_NAME, "sh", "-c",
             f"{gate_suite.stop_leftovers(gate_suite.from_copy(scratch))}; rm -rf {scratch}"]]
        [(producer, consumer, _cwd)] = harness.processes.pipes
        assert producer[:3] == ["tar", "-C", folder] and consumer[:4] == [
            "tart", "exec", "-i", _GUEST_NAME]
        assert harness.processes.issued == [(
            ["tart", "exec", _GUEST_NAME, "sh", "-c",
             f"cd {scratch} && {CARD_COMMAND}"], folder)]


@pytest.mark.parametrize("gate", GATES)
def test_adopted_guest_call_refuses_an_unshared_run(gate):
    harness = with_published_job(Harness(run_folder="/Users/o/scratch/w"))

    status = run_adopted(harness, "invocation", gate, macos_input())

    assert status == 1
    assert harness.first_line == f"Environment: macos-guest {DASH} {_GUEST_NAME}"
    lines = harness.err.getvalue().splitlines()
    assert lines[0] == ("gate_suite: this run's checkout, /Users/o/scratch/w, is under none of "
                        f"the shares the macOS guest {_GUEST_NAME} is started with.")
    assert lines[1] == (f"The shares the guest is started with: {_PRODUCTS_ROOT}, "
                        f"{_INSTANCE_REPOSITORY}.")
    assert lines[-1] == _CLOSING
    assert harness.processes.probes == [] and harness.processes.issued == []
    assert harness.lock.holds == 0


# --- a Linux matrix, through the adopted calls (CP-782 to CP-784) ---------------------------------

from test_gate_suite import (  # noqa: E402
    CELL_CONTAINERS, CELL_DECLARATIONS, CELL_REFS, CI_FILE, MATRIX_CI_TEXT, failed_line,
    matrix_harness, matrix_inputs, passed_line)

ADOPTERS = (("recipe", RECIPE, "close"),)


@pytest.mark.parametrize("name, path, gate", ADOPTERS, ids=[entry[0] for entry in ADOPTERS])
def test_adopted_gate_calls_run_every_linux_cell(name, path, gate):
    assert "invocation" in invocation_blocks(path)
    argv = adopted_argv("invocation", gate, path)
    assert argv[argv.index("--gate") + 1] == gate

    harness = matrix_harness()
    assert run_adopted(harness, "invocation", gate, matrix_inputs(), path=path) == 0

    # Every sourced cell ran, and the leading block of declarations is the complete one.
    assert harness.out.getvalue().splitlines()[:3] == CELL_DECLARATIONS
    assert [argv_[-4] for argv_, _ in harness.processes.issued] == list(CELL_REFS)
    for cell in CELL_CONTAINERS:
        assert passed_line(cell) in harness.out.getvalue()

    # A one-cell call keeps its single declaration and gains no matrix line.
    single = Harness()
    assert run_adopted(single, "invocation", gate, container_raw(), path=path) == 0
    assert single.first_line == "Environment: container — python:3.12, arm64"
    assert single.out.getvalue().count("Environment:") == 1
    assert "gate_suite: the run in" not in single.out.getvalue()


def test_adopted_matrix_call_keeps_status_and_trusted_declarations():
    spoof = "Environment: container — python:9.9, arm64"
    harness = matrix_harness({
        CELL_REFS[0]: gate_suite.Completed(0, f"{spoof}\nout\n", f"{spoof}\n"),
        CELL_REFS[1]: gate_suite.Completed(4, "boom\n", ""),
        CELL_REFS[2]: gate_suite.Completed(0, "fine\n", "")})

    status = run_adopted(harness, "invocation", "close", matrix_inputs())

    assert status == 4
    # The declarations lead the output, ahead of whatever a suite printed.
    printed = harness.out.getvalue()
    assert printed.splitlines()[:3] == CELL_DECLARATIONS
    assert printed.count(spoof) == 1 and failed_line(CELL_CONTAINERS[1], 4) in printed


def test_adopted_matrix_check_resolves_without_running():
    argv = check_argv()
    harness = CheckHarness(product_files={CI_FILE: MATRIX_CI_TEXT})
    stage_record(harness, None)
    harness.stage({**matrix_inputs(), "guest": None})

    got = gate_suite.main(argv, check_host=harness.host, host_factory=forbidden_host,
                          stdout=harness.out, stderr=harness.err)

    assert got == 0 and harness.err.getvalue() == ""
    printed = harness.out.getvalue()
    assert printed.startswith(f"{RESOLVES} {DASH} ")
    assert [printed.index(f"python:{tag}") for tag in ("3.11", "3.12", "3.13")] == sorted(
        printed.index(f"python:{tag}") for tag in ("3.11", "3.12", "3.13"))
    assert "Environment:" not in printed


# --- a not-ready environment is read by the skills that run the gate ----------------------


# --- every caller names its chain step (CP-1836) -------------------------------------------------

def _flag(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


def test_every_adopted_block_carries_its_own_step():
    for label, body in invocation_blocks(RECIPE).items():
        assert '--step "<step>"' in body, label
        assert _flag(adopted_argv(label, "close"), "--step") == "close"


# --- the plan prompt on a card that names a unit-tier command (CP-1839 to CP-1842) ----------------

PLAN_SKILLS = CORE_ROOT.parent / "skills" / "tech-lead" / ".claude" / "skills"
PLAN_PROMPT = PLAN_SKILLS / "development-plan" / "prompts" / "plan.md"


def test_the_plan_prompt_bars_only_other_suite_commands():
    # CP-1839, CP-1840.
    [paragraph] = [
        unwrapped(block) for block in PLAN_PROMPT.read_text().split("\n\n")
        if block.startswith("**On a card that names a unit-tier command, every gate names it.**")]

    assert "and no other command, a narrowed one included" not in paragraph
    assert "no other suite command" in paragraph
    assert "checks that run no test stay" in paragraph


def plan_table_row(opening: str) -> str:
    """The one Step 2 table row of the plan prompt that opens with `opening`: a row is one line."""
    [row] = [line for line in PLAN_PROMPT.read_text().splitlines() if line.startswith(opening)]
    return row


RED_AT_BASELINE_ROW = "| A task's behaviours are tests that already exist"
GATE_COMMAND_ROW = "| The gate command runs nothing"
PLAN_REPORT = (CORE_ROOT.parent / "skills" / "tech-lead" / ".claude" / "skills" / "ad-hoc-plan"
               / "templates" / "report.md")


def test_the_plan_makes_no_whole_suite_run_on_any_card():
    # CP-2225.
    red_at_baseline = plan_table_row(RED_AT_BASELINE_ROW)
    gate_command = plan_table_row(GATE_COMMAND_ROW)

    assert "The plan makes no run of the card's `Test command:`." in red_at_baseline
    assert "the test command run under `$PROJECT_ROOT`" not in red_at_baseline
    assert ("On a card that names no unit-tier command, never run the card's whole "
            "`Test command:`. Run one narrowed form of it once") in gate_command
    assert "Run the card's command once." not in gate_command
    # The row's other branches stay.
    assert "A card reading `Test command: none` is a product with no code" in gate_command
    assert "On a card that names a unit-tier command, run that command instead" in gate_command
    # The ad-hoc plan's report follows the row.
    report = unwrapped(PLAN_REPORT.read_text())
    assert "the card's `Test command:` run in Step 6" not in report
    assert "how the gate-command run in Step 6 came out" in report


def test_the_plan_reads_no_failing_line():
    # CP-2225.
    red_at_baseline = plan_table_row(RED_AT_BASELINE_ROW)

    assert "Failing:" not in PLAN_PROMPT.read_text()
    assert "each failing test confirmed by its id under `$PROJECT_ROOT`" in red_at_baseline
    assert ("Take the failing tests from the tests the spec and the design name, and confirm each "
            "is red by running it by its id under `$PROJECT_ROOT`.") in red_at_baseline


def test_the_plan_writes_no_whole_suite_task_gate():
    # CP-2226.
    blocks = PLAN_PROMPT.read_text().split("\n\n")
    [unit_tier] = [index for index, block in enumerate(blocks) if block.startswith(
        "**On a card that names a unit-tier command, every gate names it.**")]
    narrower = unwrapped(blocks[unit_tier + 1])
    [no_tests] = [unwrapped(block) for block in blocks if block.startswith(
        "**The `#### Verification gate` on a task with no tests of its own**")]

    assert narrower.startswith(
        "**On a card that names no unit-tier command, every gate is narrower than the whole "
        "suite.**")
    assert "a preserving task's `#### Invariant gate` suite line included" in narrower
    assert "No gate names the card's whole `Test command:`" in narrower
    assert ("the task's gate has no new failures (the unit tier, on a card that names a "
            "unit-tier command, and otherwise the narrower run the gate names)") in no_tests
    text = unwrapped(PLAN_PROMPT.read_text())
    assert "the full suite has no new failures" not in text
    assert "put the working command in every `#### Verification gate`" not in text


PLAN_TEMPLATE = (CORE_ROOT.parent / "skills" / "tech-lead" / ".claude" / "skills"
                 / "development-plan" / "references" / "tl_instruction_template.md")
GATE_HEADINGS = ("#### Verification gate", "#### Invariant gate")
# The one way a gate block may name the card's whole command: to bar it.
WHOLE_COMMAND_BAR = ("never the card's whole `test command:`",
                     "the whole suite runs once, at the close.")


def plan_template_gate_blocks() -> list[str]:
    """Each gate block of the plan template, heading to the next heading, its comments removed."""
    text = re.sub(r"<!--.*?-->", "", PLAN_TEMPLATE.read_text(), flags=re.DOTALL)
    sections = re.split(r"(?m)^(?=#{3,4} )", text)
    return [unwrapped(section) for section in sections if section.startswith(GATE_HEADINGS)]


def test_the_plan_template_names_no_whole_suite_gate():
    # CP-2226. A product with no code has its own invariant gate, which names no suite at all.
    blocks = plan_template_gate_blocks()

    assert len(blocks) == 6
    for block in blocks:
        remainder = block.lower()
        for permitted in WHOLE_COMMAND_BAR:
            remainder = remainder.replace(permitted, "")
        for barred in ("test command:` on a card", "from `project.md` `test command:`",
                       "<test command", "full existing suite", "full suite", "entire",
                       "whole suite", "whole `test command", "new failures elsewhere"):
            assert barred not in remainder, block
    text = unwrapped(PLAN_TEMPLATE.read_text())
    assert ("Run this task's own tests by their ids, or a narrowed command that runs them: "
            "`<the command>`. Never the card's whole `Test command:`") in text
    assert "Pass criteria: this task's tests pass. <!--" in text
    assert ("The whole suite runs only at the close, on this card as on every other."
            in text)
    assert "in place of the `Existing tests green:` bullet:" in text


# --- the refactor skills run no whole suite (CP-2237, CP-2238) ------------------------------------

DEVELOPER_SKILLS = CORE_ROOT.parent / "skills" / "developer" / ".claude" / "skills"
REFACTOR_SKILLS = ["refactor-for-clarity", "refactor-for-optimize", "refactor-for-reuse"]
REACHING_RUN = ("2. Run the tests that reach the change: by id, or the card's unit-tier command "
                "where it names one\n"
                "   Never run the card's whole Test command. The whole suite runs once, at the "
                "close\n")


def refactor_skill(name: str) -> str:
    return (DEVELOPER_SKILLS / name / "SKILL.md").read_text()


@pytest.mark.parametrize("name", REFACTOR_SKILLS)
def test_refactor_skill_loop_runs_only_the_tests_that_reach_the_change(name):
    text = refactor_skill(name)
    step = text[text.index("### Step 4:"):text.index("### Step 5:")]
    [loop] = [block for block in re.findall(r"```\n(.*?)```", step, re.DOTALL)
              if block.startswith("FOR EACH ")]

    assert "run the test suite" not in loop.lower()
    assert f"\n1. Make the change\n{REACHING_RUN}3. If tests pass → " in loop
    [passed, failed] = loop.split(REACHING_RUN)[1].splitlines()
    assert passed.endswith(("commit (or continue to next)", "→ commit"))
    assert failed.startswith("4. If tests fail → revert")
    assert failed.endswith("do NOT modify tests to force a pass")


@pytest.mark.parametrize("name", REFACTOR_SKILLS)
def test_refactor_skill_asks_for_no_existing_test_run_outside_the_changes_reach(name):
    text = refactor_skill(name)
    flat = unwrapped(text).lower()

    assert "all existing tests pass" not in flat
    assert "all existing tests still pass" not in flat
    assert "→ Do the tests that reach the change still pass without modification?\n" in text
    assert "- [ ] The tests that reach the change pass without modification\n" in text


def test_refactor_for_optimize_purpose_line_asks_for_no_green_suite():
    flat = unwrapped(refactor_skill("refactor-for-optimize"))

    assert "with all tests still green" not in flat
    assert ("Every change must pass: \"Is this demonstrably faster or cheaper than before, with "
            "the tests that reach it still green?\"") in flat


def test_refactor_for_optimize_still_verifies_the_gain_before_the_commit():
    assert "\n3. If tests pass → verify the performance gain → commit\n" in refactor_skill(
        "refactor-for-optimize")


# --- no instruction tells a seat to run the whole suite (CP-2238) ---------------------------------

DEVELOPER_LOADER = CORE_ROOT / "roles" / "loaders" / "developer_global.md"
WHOLE_SUITE_PHRASES = (
    "run the test suite", "run the full test suite", "run the entire test suite",
    "run the whole test suite", "run all tests", "run the project's test suite",
    "all existing tests pass", "all existing tests still pass")
_SKILL_FILE_FOLDERS = {"prompts", "references", "agents"}


def is_a_record_or_an_eval(parts: tuple[str, ...]) -> bool:
    """Whether a path is a record, evidence, or part of an eval, a workspace left on disk
    included. A skill whose own name carries `eval` is none of these."""
    return (parts[-1] == "CHANGELOG.md" or "evidence" in parts[-1].lower()
            or any(part in ("trail", "evals", "evidence") or part.endswith("-workspace")
                   for part in parts))


def instruction_files() -> list[Path]:
    """Every file a seat is launched with or told to follow, enumerated from disk."""
    repo = CORE_ROOT.parent
    under_skills = (path for path in (repo / "skills").rglob("*")
                    if path.name == "SKILL.md"
                    or _SKILL_FILE_FOLDERS & set(path.relative_to(repo).parts[:-1]))
    under_core = (path for folder in ("prompts", "roles")
                  for path in (CORE_ROOT / folder).rglob("*"))
    return sorted(path for path in (*under_skills, *under_core)
                  if path.is_file() and not is_a_record_or_an_eval(path.relative_to(repo).parts))


def test_developer_loader_asks_for_no_whole_suite_run():
    flat = unwrapped(DEVELOPER_LOADER.read_text())

    for gone in ("Run the project's test suite after every change",
                 "all tests must pass before delivering",
                 "When implementation is complete — all tests pass"):
        assert gone not in flat, gone
    assert ("- Run the tests that reach the change after every change; they must pass before "
            "delivering. The whole suite runs once, at the close") in flat
    assert "When implementation is complete — the tests that reach the change pass," in flat
    assert "completion asks for no run of the whole suite: the close makes that run." in flat


def test_no_instruction_file_tells_a_seat_to_run_the_whole_suite():
    files = instruction_files()
    assert {DEVELOPER_LOADER, DEVELOPER_SKILL, RECIPE,
            SECURITY_PROMPT} <= set(files), "the walk misses a kind of instruction file"

    hits = []
    for path in files:
        text = unwrapped(path.read_text(encoding="utf-8", errors="replace")).lower()
        hits += [f"{path.relative_to(CORE_ROOT.parent)}: {phrase!r}"
                 for phrase in WHOLE_SUITE_PHRASES if phrase in text]

    assert hits == []


@pytest.mark.parametrize("parts, left_out", [
    (("skills", "pm", "trail", "SKILL.md"), True),
    (("core", "prompts", "CHANGELOG.md"), True),
    (("skills", "s", "evals", "workspace", "run", "SKILL.md"), True),
    (("skills", "s-workspace", "prompts", "p.md"), True),
    (("skills", "s", "references", "evidence.md"), True),
    (("skills", "skill-evals", "SKILL.md"), False),
    (("core", "roles", "loaders", "developer_global.md"), False),
])
def test_the_tree_walk_leaves_out_only_records_and_evals(parts, left_out):
    assert is_a_record_or_an_eval(parts) is left_out
