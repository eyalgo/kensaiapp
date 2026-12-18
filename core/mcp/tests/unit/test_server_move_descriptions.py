"""Tests for the description of each move tool.

Every test here is in process. The move asker is a checked mock handed through `move_tools`, so
no launcher runs.
"""

from __future__ import annotations

from unittest.mock import create_autospec

import pytest
from kensai_mcp.domain.journey.journey_moves import MOVES, MoveAsker, MoveDeclaration
from kensai_mcp.entrypoints.kensaiapp.server import move_tools
from kensai_mcp.entrypoints.kensaiapp.server_move_descriptions import MOVE_DESCRIPTIONS


def _tool(declaration: MoveDeclaration):
    asker = create_autospec(MoveAsker, spec_set=True, instance=True)
    (tool,) = move_tools((declaration,), asker, default_root=None)
    return tool


@pytest.mark.parametrize("move", MOVES, ids=lambda move: move.skill)
def test_a_description_says_the_tool_asks_the_launcher_and_does_not_wait(move):
    tool = _tool(MoveDeclaration(move.skill, move.seat, ()))

    assert f"the {move.seat} agent" in tool.description
    assert "asks the skill launcher" in tool.description
    assert "to start the " + move.skill + " skill" in tool.description
    assert "without waiting for the run" in tool.description
    assert "started" in tool.description
    assert "refused" in tool.description


def test_the_descriptions_keys_are_exactly_the_skills_of_the_move_set():
    assert set(MOVE_DESCRIPTIONS) == {move.skill for move in MOVES}
