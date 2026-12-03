"""Pytest bootstrap for `core/mcp/` — every run of a folder under it applies the net a run of
`core/tools/` applies.

It puts `core/mcp/` and `core/mcp/tests/` first on `sys.path`, so that a test imports the
`kensai_mcp` package and `server_test_support` by name. It appends `core/tools/` when that folder
is not already there, so that the server's imports of `seat` and `skill_path` resolve.

It then imports, by name, everything `core/tools/conftest.py` applies to every test: the
guardrail fixtures and hooks of `core/tools/testing/pytest_guardrails.py`, the hang-limit guard's
collection hook from `core/tools/hang_limit_guard.py`, and the session pin and the notifier net
from `core/tools/testing/suite_fixtures.py`. A conftest applies what its namespace holds, which is
why each is imported here rather than named. The time limit itself is `core/pytest.ini`'s, which a
run of `core/mcp/` reads because it finds `core/` as its root folder.
"""

from __future__ import annotations

import sys
from pathlib import Path

__version__ = "1.3.0"

_MCP_DIR = Path(__file__).resolve().parent
sys.path[:0] = [str(_MCP_DIR), str(_MCP_DIR / "tests")]
if str(_MCP_DIR.parent / "tools") not in sys.path:
    sys.path.append(str(_MCP_DIR.parent / "tools"))

from testing.pytest_guardrails import (  # noqa: E402,F401
    _no_ambient_colour,
    _no_ambient_git_config,
    _no_ambient_ollama,
    _no_ambient_provider_force,
    _no_ambient_telemetry,
    _no_real_home,
    _no_real_network,
    _no_real_resource_in_unit_test,
    pytest_configure,
    pytest_runtest_call,
    pytest_runtest_makereport,
    pytest_runtest_setup,
    pytest_sessionfinish,
    pytest_testnodedown,
)

# One time limit for every test under core/tools/, core/launchers/ and core/mcp/: the hang-limit
# guard stops a run before any test runs when the plugin is missing, a test's limit differs from
# the fixed value, or the limit leaves out setup and teardown.
from hang_limit_guard import pytest_collection_modifyitems  # noqa: E402,F401
from testing.suite_fixtures import _no_ambient_notifier, _session_pin  # noqa: E402,F401
