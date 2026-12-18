"""Layer 6 — the plan skill makes every task of a plan name what it cites.

A developer run is handed one task's block with the parts its `**Cites:**` block names, so a task
shape the plan template shows without that block is a task the slice command refuses. Every case
reads the committed files.
"""

from __future__ import annotations

import re
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[4] / "skills"
PLAN_SKILL = SKILLS / "tech-lead" / ".claude" / "skills" / "development-plan"
TEMPLATE = PLAN_SKILL / "references" / "tl_instruction_template.md"
PLAN_PROMPT = PLAN_SKILL / "prompts" / "plan.md"

GRAMMAR_POINTER = "§ *What a task cites*"


def text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def task_blocks() -> list[str]:
    """Each `### Task N` block of the template, up to the next such block."""
    return re.split(r"(?m)^(?=### Task N:)", text(TEMPLATE))[1:]


def cites_entries(block: str) -> list[str]:
    """The entry lines of the block's `**Cites:**` block, which follows `**Dependencies:**`."""
    lines = block.splitlines()
    dependencies = next(i for i, line in enumerate(lines) if line.startswith("**Dependencies:**"))
    assert lines[dependencies + 1] == "**Cites:**", lines[dependencies + 1]
    entries = []
    for line in lines[dependencies + 2:]:
        if not line.startswith("- "):
            break
        entries.append(line)
    return entries


def section(document: str, heading: str) -> str:
    """The text under the one line reading `heading`, up to the next heading of its level."""
    level = len(heading) - len(heading.lstrip("#"))
    assert document.splitlines().count(heading) == 1, heading
    after = document.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"(?m)^#{{1,{level}}} |^---$", after)[0]


def test_every_task_shape_in_the_template_carries_a_cites_block() -> None:
    standard, review_verified, relocation, no_code = (cites_entries(b) for b in task_blocks())

    assert "- design § 1. Change Summary" in standard
    assert "- design § <heading text>" in standard
    assert "- spec <rule identifier>" in standard
    assert any(entry.startswith("- spec none — ") for entry in review_verified)
    for preserving in (relocation, no_code):
        assert "- design § 3. Layout Plan" in preserving
        assert "- spec § Invariants (characterization contract)" in preserving
    for every in (standard, review_verified, relocation, no_code):
        assert "- design § 1. Change Summary" in every

    for variant in ("already-green shape", "red-at-baseline shape"):
        comment = next(
            line for line in text(TEMPLATE).splitlines()
            if line.startswith("<!--") and variant in line
        )
        assert "`**Cites:**` block is the standard block's" in comment


def test_the_template_shows_the_zero_form() -> None:
    assert "- spec none — <why no rule of the spec bears on this task>" in text(TEMPLATE)


def test_plan_md_states_the_grammar_once() -> None:
    prompt = text(PLAN_PROMPT)
    grammar = section(prompt, "### What a task cites")

    for stated in (
        "right after the task's `**Dependencies:**` line",
        "`- design <target>` or `- spec <target>`",
        "`§ <heading text>`",
        "`- **<identifier>:**`",
        "`none — <why>`",
        "Every numbered part of the design",
        "Every task cites the design's § 1",
        "It refuses the task",
    ):
        assert stated in grammar, stated
    assert "\n### What a task cites\n" in prompt.split("\n## Task Structure\n", 1)[1]
    assert prompt.count("`- design <target>` or `- spec <target>`") == 1
    assert GRAMMAR_POINTER in section(prompt, "### Step 3 — Write tl_instruction.md")
    rules = section(prompt, "## Critical Rules")
    assert "**Every task names its citations.**" in rules
    assert GRAMMAR_POINTER in text(TEMPLATE)
    assert "`- design <target>`" not in text(TEMPLATE)


DESIGN_SKILL = SKILLS / "architect" / ".claude" / "skills" / "development-design"


def test_the_design_skill_requires_the_units_cites_block() -> None:
    prompt = text(DESIGN_SKILL / "prompts" / "design.md")
    written = section(prompt, "### Step 6 — Write change_design.md")
    cold_read = section(prompt, "### Step 7 — Cold-read pass")
    check_11 = next(line for line in cold_read.splitlines() if line.startswith("11. "))
    rule = next(
        line for line in text(DESIGN_SKILL / "SKILL.md").splitlines()
        if line.startswith("- **Decide and stamp `Needs a plan:`.**")
    )

    for stated in ("`**Cites:**`", "§ Records this change makes false", GRAMMAR_POINTER):
        assert stated in written, stated
    assert "`**Cites:**`" in check_11
    assert "`**Cites:**`" in rule

    for name in ("change_design_template.md", "change_design_template.preserving.md"):
        lines = text(DESIGN_SKILL / "references" / name).split("\n---\n")[1].splitlines()
        language = next(i for i, x in enumerate(lines) if x.startswith("**Language resolution:**"))
        assert lines[language + 1] == "**Cites:**", name
        assert lines[language + 2] == "- design § 1. Change Summary", name
        assert any("only on `Needs a plan: no`" in line for line in lines), name
    docs_template = text(DESIGN_SKILL / "references" / "change_design_template.preserving_docs.md")
    assert "**Cites:**" not in docs_template
