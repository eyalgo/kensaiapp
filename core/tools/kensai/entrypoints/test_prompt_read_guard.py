"""Tests of the Claude PreToolUse guard that stops a developer run opening its phase prompts itself."""

from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from kensai.entrypoints.prompt_read_guard import run

REASON = (
    "prompt_read_guard: the development-implementation prompts are handed out by "
    "phase_prompt.py — ask it for the phase"
)
SKILL = Path("skills/developer/.claude/skills/development-implementation")
DEVELOPER = {"KENSAIAPP_SEAT": "developer", "KENSAIAPP_PHASE_LEDGER": "/runs/a.phases.jsonl"}


@pytest.fixture
def tree(tmp_path: Path) -> Path:
    """A product-shaped folder: a `core/` and, beside it, the skill with its prompts."""
    (tmp_path / "core").mkdir()
    skill = tmp_path / SKILL
    (skill / "prompts").mkdir(parents=True)
    (skill / "intelligence").mkdir()
    (skill / "prompts" / "build.md").write_text("the build prompt\n")
    (skill / "intelligence" / "plan.md").write_text("an intelligence file\n")
    return tmp_path


def _decide(tree: Path, payload: object, environ: dict | None = None) -> dict | None:
    """Run the guard on `payload`; the decision it printed, or `None` for silence."""
    stdout = io.StringIO()
    stdin = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    run(stdin, DEVELOPER if environ is None else environ, core_root=tree / "core", stdout=stdout)
    printed = stdout.getvalue()
    return json.loads(printed) if printed else None


def _read(path: Path | str) -> dict:
    return {"tool_name": "Read", "tool_input": {"file_path": str(path)}}


def _grep(path: Path | str) -> dict:
    return {"tool_name": "Grep", "tool_input": {"pattern": "x", "path": str(path)}}


def _bash(command: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


def _denied(decision: dict | None) -> bool:
    assert decision is not None
    output = decision["hookSpecificOutput"]
    assert output["hookEventName"] == "PreToolUse"
    assert output["permissionDecision"] == "deny"
    assert output["permissionDecisionReason"] == REASON
    return True


def test_a_read_of_a_guarded_prompt_is_denied(tree):
    assert _denied(_decide(tree, _read(tree / SKILL / "prompts" / "build.md")))


def test_a_read_through_a_symlinked_copy_is_denied(tree):
    plugin = tree / "plugin-copy"
    plugin.symlink_to(tree / SKILL, target_is_directory=True)

    assert _denied(_decide(tree, _read(plugin / "prompts" / "build.md")))


def test_a_grep_over_the_folder_or_the_skill_is_denied(tree):
    skill = tree / SKILL
    for path in (skill / "prompts", skill / "prompts" / "build.md", skill):
        assert _denied(_decide(tree, _grep(path)))
    assert _decide(tree, _grep(skill / "intelligence")) is None


def test_a_bash_read_of_a_guarded_prompt_is_denied(tree):
    name = "development-implementation/prompts"
    assert _denied(_decide(tree, _bash(f"cat /pins/p/skills/{name}/build.md")))
    assert _denied(_decide(tree, _bash(f"grep -r x /pins/p/skills/{name}")))


def test_a_bash_read_of_another_copy_passes(tree):
    other = f".worktrees/2026-01-01_a-change/{SKILL}/prompts/build.md"

    assert _decide(tree, _bash(f"cat /repo/{other}")) is None


def test_another_seat_passes(tree):
    environ = {**DEVELOPER, "KENSAIAPP_SEAT": "senior-engineer"}

    assert _decide(tree, _read(tree / SKILL / "prompts" / "build.md"), environ) is None


def test_no_ledger_passes(tree):
    environ = {"KENSAIAPP_SEAT": "developer"}

    assert _decide(tree, _read(tree / SKILL / "prompts" / "build.md"), environ) is None


def test_the_program_call_passes(tree):
    command = (
        '"/pins/p/core/tools/locked_python.sh" '
        '"/pins/p/core/tools/kensai/entrypoints/phase_prompt.py" build '
        '--instance-root "/repo" --project dev-skills --key 2026-01-01_a-change'
    )

    assert _decide(tree, _bash(command)) is None


def test_a_payload_that_does_not_parse_is_silence(tree):
    assert _decide(tree, b"not json") is None
    assert _decide(tree, b'["a list"]') is None
    assert _decide(tree, {"tool_name": "Read", "tool_input": "a string"}) is None


def test_a_read_of_some_other_file_passes(tree):
    assert _decide(tree, _read(tree / SKILL / "SKILL.md")) is None
    assert _decide(tree, _read(tree / SKILL / "intelligence" / "plan.md")) is None
    assert _decide(tree, {"tool_name": "Edit", "tool_input": {"file_path": "x"}}) is None


def test_settings_wire_the_guard_on_read_grep_and_bash():
    settings = json.loads(
        (Path(__file__).resolve().parents[4] / ".claude" / "settings.json").read_text()
    )
    entries = [
        entry
        for entry in settings["hooks"]["PreToolUse"]
        if entry.get("matcher") == "Read|Grep|Bash"
    ]

    commands = [hook["command"] for entry in entries for hook in entry["hooks"]]
    assert any(
        "core/tools/locked_python.sh" in command
        and "core/tools/kensai/entrypoints/prompt_read_guard.py" in command
        and command.index("locked_python.sh")
        < command.index("kensai/entrypoints/prompt_read_guard.py")
        for command in commands
    )


def test_a_read_or_grep_of_another_copy_passes(tree):
    # CP-1012: a read of another copy of the skill — under a change worktree — passes, by Read and
    # by Grep alike, not only by a Bash command.
    other = tree / ".worktrees" / "2026-01-01_a-change" / SKILL / "prompts"
    other.mkdir(parents=True)
    (other / "build.md").write_text("the product's own copy\n")

    assert _decide(tree, _read(other / "build.md")) is None
    assert _decide(tree, _grep(other)) is None
    assert _decide(tree, _grep(other.parent)) is None
