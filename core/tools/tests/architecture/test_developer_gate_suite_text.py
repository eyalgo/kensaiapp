"""What the developer's skill (development-implementation) says about the whole-suite run.

These tests read the skill's `SKILL.md` and every phase prompt beside it: the developer makes no
whole-suite run, its closing marker declares no suite lines, and a task's gate is never the card's
whole `Test command:`. They moved here from `core/tools/test_gate_suite_consumers.py` with every
assertion unchanged.
"""

from __future__ import annotations

import re
from pathlib import Path

from testing.test_closing_commit_support import printed

CORE_ROOT = Path(__file__).resolve().parents[3]


def unwrapped(text: str) -> str:
    """The prose with its line wrapping undone, so a sentence is matched whatever its wrap."""
    return " ".join(text.split())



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
    """The closing marker's body template: the fenced block under the `**Body:**` bullet, as the
    `close` phase prints it."""
    [body] = re.findall(r"- \*\*Body:\*\*\n\n```\n(.*?)\n```", printed("close"), re.DOTALL)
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
