"""Shared role bootstraps must offer a usable read path for each supported provider.

These are instruction-contract checks, not a prediction of a model's behaviour.
The existing read-first hook suite separately exercises Claude's enforcement.
"""

from __future__ import annotations

from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[4]
_TEMPLATE = _ROOT / "core/templates/role-templates/agent_template.md"
_AGENTS = sorted((_ROOT / "skills").glob("*/.claude/agents/*.md"))
_BOOTSTRAPS = [
    path for path in [_TEMPLATE, *_AGENTS]
    if "**Global loader**" in path.read_text()
]


@pytest.mark.parametrize("path", _BOOTSTRAPS, ids=lambda path: path.stem)
def test_role_bootstrap_scopes_read_tools_to_provider(path):
    paragraphs = path.read_text().split("\n\n")
    instruction = next(p for p in paragraphs if p.startswith("Before doing anything else"))
    assert "Read these in full, in order" in instruction
    assert "In Claude Code," in instruction
    assert "In Codex," in instruction
    claude, codex = instruction.split("In Codex,", 1)
    assert "with the `Read` tool" in claude
    assert "A `cat` in `Bash` does not count" in claude
    assert "every call other than `Read`, `Grep` or `Glob` is refused" in claude
    assert "`exec_command`" in codex
    assert "read-only" in codex
    assert "in full before doing other work" in codex


def test_role_bootstraps_follow_the_template_read_instruction():
    def instruction(path):
        return next(
            p for p in path.read_text().split("\n\n")
            if p.startswith("Before doing anything else")
        )

    assert _BOOTSTRAPS, "No shared role bootstraps were discovered"
    for path in _BOOTSTRAPS:
        assert instruction(path) == instruction(_TEMPLATE), path
