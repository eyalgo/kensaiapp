"""Checks of which tools the journey server lists for a role and a seat stamp, made without
starting it as its own process.

Most tests hand `build_server` a role and an environment, run it over in-memory streams and read
the tools it lists, one of them over a copy of the skills' launcher.md files with one seat changed.
One test parses the files `SERVER_SOURCES` names and holds where the two are read: only
`build_server` uses the `seat` module, only `main` reads the process's environment, which it
hands to `build_server`, and the functions that build the tools name no seat, role or environment.
"""

from __future__ import annotations

import ast
import io
import json
import shutil
from pathlib import Path

import pytest
from kensai_mcp.entrypoints.kensaiapp.server import build_server
from server_test_support import (
    ALL_TOOLS,
    INITIALIZE,
    LISTED_READING_TOOLS,
    PM_MOVES,
    REPO_ROOT,
    SEED_ITEMS_COMMAND,
    SERVER_SOURCES,
    STAMP,
)

# `build_server` over in-memory streams.


def _listing(
    role: str | None, environment: dict[str, str], skills_root: Path, tmp_path: Path
) -> list[str]:
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": INITIALIZE},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ]
    incoming = io.StringIO("".join(json.dumps(request) + "\n" for request in requests))
    outgoing = io.StringIO()

    build_server(
        incoming=incoming,
        outgoing=outgoing,
        diagnostics=io.StringIO(),
        launcher=tmp_path / "launcher.sh",
        launchers_folder=tmp_path / "launchers",
        seed_items_command=SEED_ITEMS_COMMAND,
        skills_root=skills_root,
        working_directory=None,
        role=role,
        environment=environment,
    ).serve()

    replies = [json.loads(line) for line in outgoing.getvalue().splitlines()]
    return [tool["name"] for tool in replies[1]["result"]["tools"]]


@pytest.mark.parametrize("role", ["developer", "PM", "pmm", ""])
def test_other_roles_list_exactly_the_three_reading_tools(role, tmp_path):
    assert _listing(role, {}, REPO_ROOT, tmp_path) == LISTED_READING_TOOLS


def test_a_whitespace_stamp_is_no_stamp(tmp_path):
    names = _listing("pm", {STAMP: "   "}, REPO_ROOT, tmp_path)

    assert names == [*LISTED_READING_TOOLS, *PM_MOVES]


def test_an_empty_stamp_with_no_role_lists_every_tool(tmp_path):
    assert _listing(None, {STAMP: ""}, REPO_ROOT, tmp_path) == ALL_TOOLS


def test_any_non_blank_stamp_with_no_role_lists_nothing(tmp_path):
    assert _listing(None, {STAMP: "anything"}, REPO_ROOT, tmp_path) == []


def test_a_move_left_out_at_start_stays_out_of_its_roles_listing(tmp_path):
    skills_root = tmp_path / "skills-root"
    for launcher_md in (REPO_ROOT / "skills").glob("*/.claude/skills/*/launcher.md"):
        target = skills_root / launcher_md.relative_to(REPO_ROOT)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(launcher_md, target)
    opened = next(skills_root.glob("skills/*/.claude/skills/shukuba-open/launcher.md"))
    text = opened.read_text(encoding="utf-8")
    assert "**Agent:** pm" in text
    opened.write_text(text.replace("**Agent:** pm", "**Agent:** architect", 1), encoding="utf-8")

    names = _listing("pm", {}, skills_root, tmp_path)

    assert names == [
        *LISTED_READING_TOOLS,
        *(move for move in PM_MOVES if move != "ask_shukuba_open"),
    ]


# Where the role and the stamp are read.


def _modules() -> dict[str, ast.Module]:
    return {
        name: ast.parse(path.read_text(encoding="utf-8"))
        for name, path in SERVER_SOURCES.items()
    }


def _owners(tree: ast.Module, matches) -> set[str]:
    """The top-level function or class each matching reference sits in, `<module>` for the rest.

    An import statement is not a reference."""
    owners: set[str] = set()
    for statement in tree.body:
        if isinstance(statement, ast.Import | ast.ImportFrom):
            continue
        owner = (
            statement.name
            if isinstance(statement, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef)
            else "<module>"
        )
        if any(matches(node) for node in ast.walk(statement)):
            owners.add(owner)
    return owners


def _is_seat(node: ast.AST) -> bool:
    """A use of the imported `seat` module, which is always read through one of its names, such
    as `seat.verdict`. A local variable called `seat` is a seat's name and is not it."""
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "seat"
    )


def _is_environment_read(node: ast.AST) -> bool:
    if isinstance(node, ast.Attribute):
        return node.attr in ("environ", "getenv")
    return isinstance(node, ast.Name) and node.id in ("environ", "getenv")


def test_only_build_server_reads_the_role_and_the_stamp():
    modules = _modules()

    for name, tree in modules.items():
        seat_owners = _owners(tree, _is_seat)
        assert seat_owners <= ({"build_server"} if name == "server.py" else set()), name
        environment_owners = _owners(tree, _is_environment_read)
        assert environment_owners <= ({"main"} if name == "server.py" else set()), name
    assert _owners(modules["server.py"], _is_seat) == {"build_server"}
    assert _owners(modules["server.py"], _is_environment_read) == {"main"}

    server = modules["server.py"]

    def handed_on(function_name: str, callee: str) -> list[str]:
        function = next(
            statement
            for statement in server.body
            if isinstance(statement, ast.FunctionDef) and statement.name == function_name
        )
        return [
            ast.unparse(keyword.value)
            for call in ast.walk(function)
            if isinstance(call, ast.Call)
            and isinstance(call.func, ast.Name)
            and call.func.id == callee
            for keyword in call.keywords
            if keyword.arg == "environment"
        ]

    # `main` hands the process's environment to `run`, and `run` hands what it was given on.
    assert handed_on("main", "run") == ["os.environ"]
    assert handed_on("run", "build_server") == ["environment"]
    readers = {
        "server_tools",
        "journey_tools",
        "change_step_tools",
        "move_tools",
        "_move_tool",
        "launcher_tools",
        "_start_tool",
        "_stop_or_preview_tool",
        "_launcher_tool",
    }
    for statement in server.body:
        if isinstance(statement, ast.FunctionDef) and statement.name in readers:
            names = {node.id for node in ast.walk(statement) if isinstance(node, ast.Name)}
            names |= {node.arg for node in ast.walk(statement) if isinstance(node, ast.arg)}
            assert not names & {"seat", "role", "environment", "environ"}, statement.name
