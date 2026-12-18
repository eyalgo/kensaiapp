"""Checks of the journey server's text and of two of its modules, made without starting the server.

One test reads every Python file under `core/mcp/`, the server's and its tests' alike, and fails on
the retired phrase that counts the reading tools as two. The others parse walk_states_reading and
refine_reports_reading and hold that each takes exactly its own ports from
`kensai_mcp.ports.journey`. They refuse in either module an import of subprocess or os, a
from-import of the journey adapter or of a name from datetime, and an attribute named now, utcnow
or today.
"""

from __future__ import annotations

import ast

import pytest
from server_test_support import MCP_DIR, SERVER_SOURCES

# The package's own text.


def test_no_file_of_the_package_holds_the_retired_two_reading_tools_phrase():
    retired = " ".join(("two", "reading", "tools"))

    holders = [
        path.name
        for path in sorted(MCP_DIR.rglob("*.py"))
        if retired in path.read_text(encoding="utf-8", errors="replace")
    ]

    assert holders == []


# What the two new modules import.


def _imports(module: str) -> tuple[set[str], dict[str, set[str]]]:
    tree = ast.parse(SERVER_SOURCES[f"{module}.py"].read_text(encoding="utf-8"))
    plain: set[str] = set()
    named: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            plain.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            named.setdefault(node.module or "", set()).update(alias.name for alias in node.names)
    return plain, named


def test_walk_states_reading_takes_exactly_the_change_state_files_port_and_refine_reports_reading_takes_exactly_the_journey_files_port_and_takes_launcher_process_from_launcher_call():
    _, walk_states = _imports("walk_states_reading")
    _, refine_reports = _imports("refine_reports_reading")

    assert walk_states["kensai_mcp.ports.journey"] == {"ChangeStateFiles"}
    assert refine_reports["kensai_mcp.ports.journey"] == {"JourneyFiles"}
    assert refine_reports["kensai_mcp.domain.journey.launcher_call"] == {"LauncherProcess"}


@pytest.mark.parametrize("module", ["walk_states_reading", "refine_reports_reading"])
def test_neither_new_module_imports_an_adapter_subprocess_os_or_the_clock(module):
    plain, named = _imports(module)
    source = ast.parse(SERVER_SOURCES[f"{module}.py"].read_text(encoding="utf-8"))
    clock_reads = [
        node
        for node in ast.walk(source)
        if isinstance(node, ast.Attribute) and node.attr in {"now", "utcnow", "today"}
    ]

    assert "subprocess" not in plain and "os" not in plain
    assert "subprocess" not in named and "os" not in named and "datetime" not in named
    assert "kensai_mcp.adapters.journey" not in named
    assert "journey" not in named.get("kensai_mcp.adapters", set())
    assert clock_reads == []
