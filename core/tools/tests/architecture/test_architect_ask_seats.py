"""Layer-6 pins on the seats that may ask the architect, and on the flow that answers them.

The seats are derived, never listed: `kensai.domain.architect_ask.ASKERS` names the steps whose runs
may ask the architect, and `CHANGE_STEPS` maps each step to the skill that runs it. A third asker
the domain module gains is held to these rules the day it lands. The pins read the committed prose,
collapse its whitespace, and anchor on a command token, an identifier or a few words of a sentence,
never on a whole wrapped line, so a reflow does not fail a test and a deleted rule does.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import pytest

import chain_development
from kensai.domain.architect_ask import ASKERS

_REPO = Path(__file__).resolve().parents[4]
_SECTION = "Asking the architect, for a cycle between parts"
_ASK_PLACE = "--architect-ask-place <key>"
_REQUIRED_TEST = "The required architecture test"
_FLOW = _REPO / "core" / "doctrine" / "flow" / "development_flow.md"
_HALTS = _REPO / "core" / "doctrine" / "flow" / "step_outcome_contract.md"


@dataclass(frozen=True)
class Seat:
    step_id: str
    skill: str
    path: Path
    text: str
    section_text: str


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def _read(path: Path) -> str:
    return _collapse(path.read_text("utf-8"))


def _skill_file(skill: str) -> Path:
    found = sorted(_REPO.glob(f"skills/*/.claude/skills/{skill}/SKILL.md"))
    assert len(found) == 1, f"{skill}: {found}"
    return found[0]


def _seat(step_id: str, skill: str, path: Path) -> Seat:
    """The seat's section sits in one file among its `SKILL.md` and its prompts. A seat whose
    section sits in a prompt has all of them as its text, so a whole-skill check misses none."""
    files = [path, *sorted((path.parent / "prompts").glob("*.md"))]
    headed = [file for file in files
              if re.search(rf"^#{{3,4}} {re.escape(_SECTION)}$", file.read_text("utf-8"), re.M)]
    assert len(headed) == 1, f"{skill}: {_SECTION} is headed in {headed}"
    read = [path] if headed[0] == path else files
    text = " ".join(_read(file) for file in read)
    return Seat(step_id, skill, path, text, _read(headed[0]))


def _seats() -> list[Seat]:
    return [_seat(step.id, step.skill, _skill_file(step.skill))
            for step in chain_development.CHANGE_STEPS if step.id in ASKERS]


_SEATS = _seats()
_EACH_SEAT = pytest.mark.parametrize("seat", _SEATS, ids=[seat.step_id for seat in _SEATS])


def _section(seat: Seat) -> str:
    """The seat's own section on asking, up to the next heading of its level or above."""
    match = re.search(rf"#{{3,4}} {re.escape(_SECTION)} (.*?)(?= #{{2,4}} |$)", seat.section_text)
    assert match, f"{seat.skill} has no section {_SECTION}"
    return match.group(1)


def _skill(step_id: str) -> Path:
    step = next(step for step in chain_development.CHANGE_STEPS if step.id == step_id)
    return _skill_file(step.skill)


def _assert_holds(path: Path, anchors: tuple[str, ...]) -> None:
    text = _read(path)
    for anchor in anchors:
        assert anchor in text, f"{path.relative_to(_REPO)} lacks: {anchor}"


@_EACH_SEAT
def test_each_asker_skill_names_the_ask_place_the_cycle_and_the_ending(seat):
    section = _section(seat)

    assert _ASK_PLACE in section, seat.skill
    assert "two or more parts" in section, seat.skill
    assert "uncommitted" in section, seat.skill
    assert "The ask is the run's last act" in section, seat.skill
    assert "makes no commit" in section, seat.skill
    assert "`halt_report.md`" in section, seat.skill
    assert "Then end the run" in section, seat.skill


def test_the_askers_are_read_from_the_domain_module_not_listed():
    steps = {step.id: step.skill for step in chain_development.CHANGE_STEPS}

    assert {seat.step_id for seat in _SEATS} == set(ASKERS)
    assert {seat.skill for seat in _SEATS} == {steps[asker] for asker in ASKERS}


def test_development_implementation_states_the_inside_part_break_and_its_log():
    skill = _skill("implementation")
    review = skill.parent / "prompts" / "review.md"

    _assert_holds(review, (
        "Breaking an import cycle inside one part is layout",
        "layout is the developer's latitude in every registered language",
        "the modules of the cycle, each import removed or moved, and where any code moved to",
        "A cycle whose modules lie in two or more parts is topology",
    ))
    _assert_holds(skill.parent / "prompts" / "closing_commit.md",
                  ("- Cycle broken inside <the part> — modules:", "imports:", "code moved:"))


def test_development_design_states_the_amendment_and_both_first_words():
    skill = _skill("design")
    design = skill.parent / "prompts" / "design.md"

    _assert_holds(design, (
        "### An amendment on an ask of the architect",
        "amends `change_design.md`, and does not write it afresh",
        "Keep the first words of `Publishes text:` and `Needs a plan:`",
        "halts the walk `no-amendment`",
    ))
    _assert_holds(skill, ("An amendment on an ask of the architect",
                          "keeps the first word of each"))


def test_the_three_skills_each_state_their_part_of_the_required_test():
    design = _skill("design").parent / "prompts" / "design.md"
    plan = _skill("plan").parent / "prompts" / "plan.md"
    review = _skill("implementation").parent / "prompts" / "review.md"

    _assert_holds(design, ("Name the required architecture test where the change owes one",
                           "The required architecture test gets its own row", _REQUIRED_TEST))
    _assert_holds(plan, ("The required architecture test is a task", _REQUIRED_TEST))
    _assert_holds(review, ("names a required architecture test for a unit", _REQUIRED_TEST))


def test_development_flow_holds_the_new_paragraphs_anchors():
    _assert_holds(_FLOW, (
        "An ask of the architect sends the walk back to Stage 2, once on a change",
        "the chain's `--architect-ask-place <key>` command",
        "`implementation` and `code-integrity`",
        "halts `cross-part-cycle-remains`",
        "`<step> asked the architect — turned down: <why>`",
        "`<last step run> landed — back to <asker>`",
        "No other stage runs between the ask and the return",
        "keeps the first words of its `Publishes text:` and `Needs a plan:` lines",
        "halts the walk `no-amendment`",
        "kept per change, across every walk of it",
        "the chain answers the ask of the architect first",
    ))


def test_the_halts_table_holds_both_new_rows():
    _assert_holds(_HALTS, (
        "| `cross-part-cycle-remains — <step> asked the architect again on <key>: <reason>` |",
        "| `no-amendment — <what was not amended>` |",
        "`cross-part-cycle-remains` and `no-amendment`",
    ))
