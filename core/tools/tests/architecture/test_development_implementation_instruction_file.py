"""The developer skill names each kind of change's instruction file."""

from __future__ import annotations

from pathlib import Path

_REPO = Path(__file__).resolve().parents[4]
DEVELOPMENT_IMPLEMENTATION = "developer/.claude/skills/development-implementation"


def _development_implementation_text() -> str:
    skill = _REPO / "skills" / DEVELOPMENT_IMPLEMENTATION / "SKILL.md"
    return " ".join(skill.read_text(encoding="utf-8").split())


def _whole_skill_text() -> str:
    """`SKILL.md` and every file under its `prompts/`, whitespace collapsed."""
    folder = _REPO / "skills" / DEVELOPMENT_IMPLEMENTATION
    files = [folder / "SKILL.md", *sorted((folder / "prompts").glob("*.md"))]
    return " ".join(" ".join(path.read_text(encoding="utf-8").split()) for path in files)


def test_development_implementation_names_the_request_as_a_small_units_instruction():
    text = _development_implementation_text()

    assert "**A small change has no plan.**" in text
    assert "Its `change_request.md` **Request** is the instruction." in text
    assert "`<CORE>/doctrine/flow/development_flow.md` § *The small lane*" in text
    assert ("Stage 5 on a small change, which has no plan: the chain launches it after passing "
            "`red-behaviour` and `content`, with the change's `change_request.md` as its "
            "instruction") in text
    assert "On a small change the chain created the branch and worktree itself, before this run" \
        in text


def test_development_implementation_does_not_halt_for_absent_plan_design_and_spec_on_a_small_unit():
    text = _development_implementation_text()

    assert "The absence of the three is never a halt." in text
    assert ("The startup gate that checks the `tl_instruction.md` path checks the "
            "`change_request.md` path in its place") in text
    assert ("take the instruction (`tl_instruction.md`, through the slice command; on a small "
            "change, `change_request.md`; on a change whose design needs no plan, "
            "`change_design.md`, through `unit`; § *Which file is the instruction*)") in text
    # The gate stands for every other unit.
    assert ("| `tl_instruction.md` not found on a full-lane change whose design's `Needs a plan:` "
            "line is not `no` |") in text
    assert "The `tl_instruction.md` path from the launch prompt must resolve" in text


def test_development_implementation_keeps_the_same_closing_marker_on_a_small_unit():
    text = _development_implementation_text()

    assert "The run closes with the same closing marker, carrying the same declared lines, as on " \
           "every change (its form comes with the close)." in text
    whole = _whole_skill_text()
    assert whole.count("- **Subject:** `developer: <key> — implementation complete`") == 1
    assert whole.count("Deferred: task <N> — <the blocked case> — <record>") == 1
