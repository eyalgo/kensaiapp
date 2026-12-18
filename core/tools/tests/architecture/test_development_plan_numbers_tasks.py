"""Layer 6 — the plan skill numbers a fresh plan's tasks from 1 with no gap.

A developer run is handed the plan's tasks by their numbers, and a number that was skipped reads
as a task gone missing, so the plan skill's text has to say how a fresh plan is numbered. Every
case reads the committed files.
"""

from __future__ import annotations

from pathlib import Path

PLAN_PROMPT = (
    Path(__file__).resolve().parents[4]
    / "skills" / "tech-lead" / ".claude" / "skills" / "development-plan" / "prompts" / "plan.md"
)


def flat(text: str) -> str:
    return " ".join(text.split())


def section(start: str, end: str) -> str:
    """The text between two headings of the prompt, whitespace collapsed."""
    return flat(PLAN_PROMPT.read_text(encoding="utf-8").split(start, 1)[1].split(end, 1)[0])


def test_a_fresh_plan_numbers_its_tasks_from_1_with_no_gap() -> None:
    step = section("\n### Step 3 — ", "\n### Step 4 — ")
    rules = flat(PLAN_PROMPT.read_text(encoding="utf-8").split("\n## Critical Rules\n", 1)[1])

    assert (
        "A plan written afresh numbers its tasks `### Task 1`, `### Task 2`, … upward with no "
        "number skipped"
    ) in step
    assert "A fresh plan numbers them from 1 with no number skipped" in rules


def test_the_amendment_rule_stays() -> None:
    step = section("\n### Step 3 — ", "\n### Step 4 — ")

    assert "Number each new task after the last task the plan already holds" in step
    assert "Renumber no task" in step
