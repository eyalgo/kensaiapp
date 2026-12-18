"""Pytest bootstrap for `core/tools` — puts this directory on `sys.path` so
tests import `chain_development` directly (a flat stdlib module, no package,
matching the convention `.claude/hooks/` already uses for `resolve_core.py`),
regardless of pytest's import mode or the working directory it is launched
from. Follows the `.claude/conftest.py`
precedent (same one-line shim, scoped to this directory).

Every test here runs inside the net `testing/pytest_guardrails.py` holds and under the hang-limit
guard, both imported below. The session pin and the notifier net come from
`testing/suite_fixtures.py`, which `core/mcp/conftest.py` imports too, so a run of either folder
applies the same copy of each.
This file also offers the `warm_executables` fixture, which a test asks for by name.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
sys.path.append(str(Path(__file__).parent / "tests" / "e2e"))

# No inherited telemetry variable, no inherited GIT_CONFIG_* override, no secret value in a failure
# report, no real network connection, and no real process, sleep or loopback connection in a unit
# test — testing/pytest_guardrails.py.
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
from testing.warm_executables import WarmExecutables, build_warm_executables  # noqa: E402


@pytest.fixture(scope="session")
def warm_executables(tmp_path_factory: pytest.TempPathFactory) -> WarmExecutables:
    """The worker's warm stubs — `warm_executables.link(bin_dir / "claude", CLAUDE_STUB)`."""
    return build_warm_executables(tmp_path_factory.mktemp("warm_executables"))
