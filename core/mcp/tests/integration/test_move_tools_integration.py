"""Tests for the move tools in the server that read the repository's own files: the real
`launcher.md` of each move, and the server's module files.

Every test here is in process. The move asker is a checked mock handed through `move_tools`, so
no launcher runs.
"""

from __future__ import annotations

import ast

from kensai_mcp.domain.journey.journey_moves import MOVES
from kensai_mcp.entrypoints.kensaiapp.server import move_tool_name
from server_test_support import LAUNCHER_TOOLS, REPO_ROOT, SERVER_SOURCES, _list_tools


def test_the_listed_move_tools_are_one_per_move_in_the_order_of_moves_then_the_seven(tmp_path):
    names, diagnostics = _list_tools(REPO_ROOT, tmp_path)

    assert names[3 : 3 + len(MOVES)] == [move_tool_name(move.skill) for move in MOVES]
    assert names[3 + len(MOVES) :] == list(LAUNCHER_TOOLS)
    assert diagnostics == ""


# --- The server starts no run of its own ---


def _imported_modules(module: str) -> set[str]:
    """The top-level modules a file of this folder imports, read from its source on disk."""
    tree = ast.parse(SERVER_SOURCES[f"{module}.py"].read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_the_server_and_the_moves_module_import_no_subprocess_and_no_run_starter():
    for module in ("server", "journey_moves"):
        assert "subprocess" not in _imported_modules(module), module
    for module in ("server", "journey_moves", "launcher_call"):
        starters = {
            name
            for name in _imported_modules(module)
            if name in {"agent_run", "detached_run"} or "chain" in name
        }
        assert starters == set(), module
