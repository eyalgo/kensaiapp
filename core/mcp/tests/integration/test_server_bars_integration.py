"""The journey server's licence bar and its dead-reference bar, held by walking its real files.

Both checks start from one walk: the server's start file, `core/mcp/kensaiapp_server.py`, and
every module it imports, directly or through another of them, the modules under
`core/mcp/kensai_mcp/` and `core/tools/skill_path.py` and `core/tools/seat.py` among them. The walk
follows an import rooted at `kensai_mcp.` into `core/mcp/` and a bare one into `core/tools/`. The
licence check lists each import in those files and compares it with the standard library and with
the packages the header names under a licence the MIT set holds. The checks' own cases, on trees
written in `tmp_path`, are in `unit/test_server_bars.py`.
"""

from __future__ import annotations

import ast
import re
import subprocess
from pathlib import Path

from server_path_check_support import GitIgnore, PathOutcome, path_report, _dead, _tokens
from server_test_support import (
    DOMAIN_FOLDER,
    ENTRY,
    LAYERED,
    PACKAGE,
    PACKAGE_FOLDER,
    REPO_ROOT,
    licence_problems,
    read_header,
    server_files,
)

PORT_AND_ADAPTER_FILES = (
    f"core/mcp/{LAYERED}/ports/journey.py",
    f"core/mcp/{LAYERED}/adapters/journey.py",
)
CORE_DIR = REPO_ROOT / "core"
SERVER_FILES = {
    "kensaiapp_server.py",
    "server.py",
    "change_step_reading.py",
    "journey_moves.py",
    "journey_reading.py",
    "launcher_call.py",
    "mcp_stdio.py",
    "owner_launchers.py",
    "seat.py",
    "skill_path.py",
}
PROJECT_FOLDER = "system/projects/tools"  # test-isolation: allowed — a tracked folder, the base


def test_the_walk_finds_skill_path_through_journey_moves_and_no_import_fails_the_licence_check():
    files = server_files(CORE_DIR / ENTRY)

    assert SERVER_FILES <= {path.name for path in files}
    assert licence_problems(files, read_header()) == []


def test_over_the_real_tree_the_path_check_finds_no_dead_path_and_lists_the_launcher_and_the_stdio_module():
    ignore = GitIgnore(REPO_ROOT, subprocess.run)
    report = path_report(REPO_ROOT, read_header(), ignore, PROJECT_FOLDER)
    outcomes = {(entry.token, entry.outcome) for entry in report}
    logs_outcome = (
        PathOutcome.EXISTS if (REPO_ROOT / "system" / "logs").exists() else PathOutcome.RUN_TIME
    )

    assert _dead(report) == []
    assert {"core/launchers/skill/launcher.sh", f"{DOMAIN_FOLDER}/mcp_stdio.py"} <= set(
        _tokens(report)
    )
    assert ("system/logs/", logs_outcome) in outcomes
    assert (
        "system/logs/chain-change-<project>-state.json",
        PathOutcome.PLACEHOLDER,
    ) in outcomes


# What the move left behind and who may import the package (CP-1803, CP-1804, CP-1806, CP-1807).
# Each name is a moved file's name at the base, `core/tools/<name>`.
OLD_SERVER_NAME = "journey" + "_server"  # built in two parts: this file is under the rename grep
MOVED_MODULES = (
    OLD_SERVER_NAME,
    "mcp_stdio",
    "journey_reading",
    "change_step_reading",
    "journey_moves",
    "launcher_call",
)
MOVED_TESTS = (
    f"test_{OLD_SERVER_NAME}",
    f"test_{OLD_SERVER_NAME}_bars",
    f"test_{OLD_SERVER_NAME}_header",
    "test_journey_reading",
    "test_mcp_stdio",
    "test_change_step_server",
    "test_move_server",
    "test_move_tools",
    "test_journey_moves",
    "test_change_step_reading",
    "test_change_step_tool",
    "test_change_step_depth",
    "test_launcher_call",
)


def _tracked(*pathspecs: str) -> list[str]:
    """The tracked paths under the instance root that match the pathspecs, read through git."""
    done = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-z", "--", *pathspecs],
        capture_output=True,
        text=True,
        check=True,
    )
    return [path for path in done.stdout.split("\0") if path]


def test_no_moved_file_is_left_at_its_old_path_and_the_package_init_exists():
    old_paths = [f"core/tools/{name}.py" for name in (*MOVED_MODULES, *MOVED_TESTS)]

    assert len(old_paths) == 19
    assert [path for path in old_paths if (REPO_ROOT / path).exists()] == []
    assert _tracked(*old_paths) == []
    assert (REPO_ROOT / PACKAGE_FOLDER / "__init__.py").is_file()


def test_the_package_init_holds_only_a_docstring_and_version():
    tree = ast.parse((REPO_ROOT / PACKAGE_FOLDER / "__init__.py").read_text(encoding="utf-8"))
    [docstring, version] = tree.body

    assert isinstance(docstring, ast.Expr)
    assert isinstance(docstring.value, ast.Constant)
    assert isinstance(docstring.value.value, str)
    assert isinstance(version, ast.Assign)
    assert [target.id for target in version.targets if isinstance(target, ast.Name)] == [
        "__version__"
    ]


def _assigns_a_version(statement: ast.stmt) -> bool:
    """Is this module-level statement an assignment to `__version__`, plain or annotated?"""
    if isinstance(statement, ast.Assign):
        targets = statement.targets
    elif isinstance(statement, ast.AnnAssign):
        targets = [statement.target]
    else:
        return False
    return any(isinstance(target, ast.Name) and target.id == "__version__" for target in targets)


def test_only_the_package_init_assigns_a_version_and_no_other_module_of_the_package_does():
    # versioning.md § A Python package carries its version once: the marker lives in the
    # package's __init__.py only. Every tracked .py file directly in the package folder is read,
    # and every server test file, so a module added later is held to the rule the day it lands.
    # The server spans four layers, so the modules of its domain package and its ports and adapters
    # files are read too: none of them may carry a marker of its own.
    folders = (Path(PACKAGE_FOLDER), Path(DOMAIN_FOLDER))
    tests = _tracked("core/mcp/tests/*/test_*.py")
    modules = [
        path
        for folder in folders
        for path in _tracked(f"{folder}/*.py")
        if Path(path).parent == folder
    ] + _tracked(*PORT_AND_ADAPTER_FILES) + tests
    assigning = [
        f"{path}:{statement.lineno}"
        for path in modules
        for statement in ast.parse((REPO_ROOT / path).read_text(encoding="utf-8")).body
        if _assigns_a_version(statement)
    ]

    init = f"{PACKAGE_FOLDER}/__init__.py"
    in_init = [site for site in assigning if site.rsplit(":", 1)[0] == init]

    assert all(any(Path(path).parent == folder for path in modules) for folder in folders)
    assert set(PORT_AND_ADAPTER_FILES) <= set(modules)
    assert tests
    assert [site for site in assigning if site not in in_init] == []
    assert len(in_init) == 1


def test_no_tracked_python_file_outside_the_package_imports_a_server_module():
    named = "|".join((PACKAGE, *MOVED_MODULES, *MOVED_TESTS))
    importing = re.compile(rf"^\s*(?:from\s+(?:{named})\b|import\s+(?:{named})\b)", re.MULTILINE)

    outside = [path for path in _tracked("*.py") if not path.startswith(f"{PACKAGE_FOLDER}/")]
    importers = [
        path
        for path in outside
        if importing.search((REPO_ROOT / path).read_text(encoding="utf-8", errors="replace"))
    ]

    assert outside
    assert importers == []


def test_no_file_under_core_names_the_old_server_name_outside_the_two_changelogs():
    # The old name followed by anything but `.py` or `_`: the file names of the moved modules pass,
    # and a call such as the old name followed by a bracket does not.
    pattern = OLD_SERVER_NAME + r"(?!\.py|_)"

    done = subprocess.run(
        [
            "git",
            "-C",
            str(REPO_ROOT),
            "grep",
            "-nP",
            pattern,
            "--",
            "core",
            ":!core/tools/CHANGELOG.md",
            ":!core/doctrine/CHANGELOG.md",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.stdout == ""
    assert done.returncode == 1
