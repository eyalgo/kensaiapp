"""The suite map held against this instance's tracked tree (`git ls-files`).

These tests read the tree because the property is about what the tree contains, and a list written
here would go stale the day a path is added. The lookup tests are in
`tests/unit/test_suite_map.py`.
"""

from __future__ import annotations

import subprocess
from pathlib import Path, PurePosixPath

from kensai.domain import suite_map
from kensai.domain.suite_map import Suite
from tests.unit.test_suite_map import _is_fixture, _is_test_file

_REPO = Path(__file__).resolve().parents[4]


def _tracked() -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(_REPO), "ls-files"], capture_output=True, text=True, check=True
    ).stdout
    return out.splitlines()


def _path_arguments(suite: Suite) -> list[PurePosixPath]:
    """The command's arguments that name something in the tree, other than the root itself."""
    found = []
    for argument in suite.command:
        if argument != "." and (_REPO / argument).exists():
            found.append(PurePosixPath(argument))
    return found


def _skill_local_directories() -> list[str]:
    skills = (
        path for path in _tracked()
        if path.startswith("skills/") and _is_test_file(path) and not _is_fixture(path)
    )
    return sorted({str(PurePosixPath(path).parent) for path in skills if path.endswith(".py")})


def test_every_tracked_path_matches_an_entry():
    missing = suite_map.unmatched(_tracked())
    report = "tracked paths that no entry of suite_map.SUITE_MAP matches:\n" + "\n".join(missing)
    assert missing == [], report


def test_every_tracked_test_file_is_run_by_a_suite():
    covering = [path for suite in suite_map.SUITE_MAP.suites for path in _path_arguments(suite)]
    unrun = []
    for tracked in _tracked():
        file = PurePosixPath(tracked)
        if not _is_test_file(tracked) or _is_fixture(tracked):
            continue
        if not any(path == file or path in file.parents for path in covering):
            unrun.append(tracked)
    assert unrun == [], "tracked test files that no suite's command runs:\n" + "\n".join(unrun)


def test_each_suite_runs_what_cp_539_names():
    system_readers = (
        "system/tests/",
        "core/tools/test_written_forward.py",
        "core/tools/test_check_vendor_neutrality.py",
        "core/tools/test_templates_are_instance_neutral.py",
        "core/tools/tests/integration/test_journey_status_on_disk.py",
        "core/mcp/tests/unit/test_server.py",
        "core/mcp/tests/integration/test_server_integration.py",
        "core/mcp/tests/e2e/test_server_e2e.py",
        "core/mcp/tests/unit/test_server_bars.py",
        "core/mcp/tests/integration/test_server_bars_integration.py",
        "core/mcp/tests/integration/test_server_header.py",
        "core/mcp/tests/e2e/test_server_header_e2e.py",
    )
    expected = {
        "tools": ("uv", "run", "--locked", "pytest", "-q", "core/tools/"),
        "mcp": (
            "uv", "run", "--locked", "pytest", "-q", "core/mcp/tests/unit/",
            "core/mcp/tests/integration/", "core/mcp/tests/e2e/",
        ),
        "launchers": ("uv", "run", "--locked", "pytest", "-q", "core/launchers/"),
        "hooks": ("uv", "run", "--locked", "pytest", "-q", ".claude/hooks/"),
        "claude-tests": ("uv", "run", "--locked", "pytest", "-q", ".claude/tests/"),
        "workflows": ("node", "--test", ".claude/workflows/tests/"),
        "skill-local": ("uv", "run", "--locked", "pytest", "-q", *_skill_local_directories()),
        "products": ("uv", "run", "--locked", "pytest", "-q", "products/"),
        "findings": (
            "uv", "run", "--locked", "pytest", "-q",
            "-c", "core/findings/pyproject.toml", "core/findings/tests/",
        ),
        "onboarding": ("uv", "run", "--locked", "pytest", "-q", "-c", "core/pytest.ini", "onboarding/"),
        "system-readers": ("uv", "run", "--locked", "pytest", "-q", *system_readers),
        "journey-links": ("core/tools/locked_python.sh", "core/tools/check_journey_links.py", "--repo", "."),
    }
    declared = {suite.name: suite.command for suite in suite_map.SUITE_MAP.suites}
    assert declared == expected
    assert [suite.name for suite in suite_map.SUITE_MAP.suites] == list(expected)
