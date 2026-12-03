"""Checks, from inside a test, that a run of `core/mcp/` applies every net a run of `core/tools/`
applies: the guardrail fixtures and hooks, the unit-tier sandbox among them, the hang-limit guard,
the session pin and the notifier net.
"""

from __future__ import annotations

import os
from pathlib import Path

import hang_limit_guard
from server_test_support import MCP_DIR
from test_hang_limit_guard import assert_guard_is_active_in
from testing import pytest_guardrails, suite_fixtures

GUARDRAIL_FIXTURES = (
    "_no_ambient_colour",
    "_no_ambient_git_config",
    "_no_ambient_ollama",
    "_no_ambient_provider_force",
    "_no_ambient_telemetry",
    "_no_real_home",
    "_no_real_network",
    "_no_real_resource_in_unit_test",
)
SHARED_FIXTURES = ("_session_pin", "_no_ambient_notifier")
GUARDRAIL_HOOKS = (
    "pytest_configure",
    "pytest_runtest_call",
    "pytest_runtest_makereport",
    "pytest_runtest_setup",
    "pytest_sessionfinish",
    "pytest_testnodedown",
)


def test_every_net_of_the_tools_bootstrap_applies_under_core_mcp(request, tmp_path_factory):
    assert {*GUARDRAIL_FIXTURES, *SHARED_FIXTURES} <= set(request.fixturenames)
    pins_home = Path(os.environ["KENSAIAPP_PINS_HOME"])
    assert pins_home.is_relative_to(tmp_path_factory.getbasetemp())
    assert Path(os.environ["KENSAIAPP_PIN"]).is_relative_to(pins_home)
    assert "KENSAIAPP_NOTIFIER" not in os.environ
    bootstrap = request.config.pluginmanager.get_plugin(str(MCP_DIR / "conftest.py"))
    assert bootstrap is not None, "core/mcp/conftest.py is not loaded in this run"
    for name in GUARDRAIL_HOOKS:
        assert getattr(bootstrap, name, None) is getattr(pytest_guardrails, name), name
    assert bootstrap.pytest_collection_modifyitems is hang_limit_guard.pytest_collection_modifyitems


def test_each_net_under_core_mcp_is_the_copy_a_run_of_core_tools_applies(request):
    """A net of the same name is not enough: each must be the one definition `core/tools/` runs
    under, so that a run of `core/mcp/` applies it with the same effect."""
    sources = {
        **{name: pytest_guardrails.__name__ for name in GUARDRAIL_FIXTURES},
        **{name: suite_fixtures.__name__ for name in SHARED_FIXTURES},
    }
    for name, module in sources.items():
        definitions = request._fixturemanager.getfixturedefs(name, request.node)
        assert definitions, name
        assert definitions[-1].func.__module__ == module, name


def test_the_hang_limit_guard_is_active_in_a_run_of_core_mcp(request):
    assert_guard_is_active_in(request)
