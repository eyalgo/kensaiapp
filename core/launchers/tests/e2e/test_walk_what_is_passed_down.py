"""Contract tests for `walk/launcher.sh`.

**Named for the identity, `test_walk.py`** (`kensaiapp_structure.md` § Owner-run launcher
folder).

**The engine is stubbed, never run for real, except where a test says otherwise.** A real `--start`
would open a station and launch a real `claude --bg` run. What the engine does with its argv is
`core/tools/test_chain_development.py`'s to pin; this suite pins the argv this launcher builds.

**No test invokes a real notifier.** `KENSAIAPP_NOTIFIER` is cleared on every call — to a spy when a
test asks for one, to nothing otherwise.
"""


from __future__ import annotations
import json
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_walk_shared_helpers_1 import (
    run,
)



# --- what is passed down ------------------------------------------------------------------------


def test_an_absolute_product_path_is_passed_through_untouched(run):
    run.project("example-product", product_path="/somewhere/else")

    run("example-product")

    assert run.value("--product-path") == "/somewhere/else"


def test_a_tilde_product_path_resolves_against_home(run):
    run.project("example-product", product_path="~/products/thing")

    run("example-product")

    assert run.value("--product-path") == f"{run.root}/home/products/thing"


def test_the_notifier_is_resolved_here_and_passed_as_a_parameter(run):
    run.project("example-product")
    run.env["KENSAIAPP_NOTIFIER"] = "/bin/echo"

    run("example-product")

    assert run.value("--notifier") == "/bin/echo"


def test_an_unset_notifier_is_omitted_rather_than_passed_empty(run):
    """Skipped, never an error — the engine's own rule for an absent channel."""
    run.project("example-product")

    run("example-product")

    assert "--notifier" not in run.engine_argv()


def test_keep_awake_is_passed_down_to_the_engine(run):
    run.project("example-product")

    run("example-product", "--keep-awake")

    assert "--keep-awake" in run.engine_argv()


def _forced(run):
    argv = run.engine_argv()
    return argv[argv.index("--provider") + 1] if "--provider" in argv else None


@pytest.mark.parametrize("provider", ["codex", "gemini", "claude"])
def test_the_provider_flag_is_handed_to_the_engine_as_the_force(run, provider):
    run.project("example-product")

    result = run("example-product", "--provider", provider)

    assert result.returncode == 0, result.stderr
    assert _forced(run) == provider
    assert "walk: provider=" + provider + " (forced on every step)" in result.stdout


@pytest.mark.parametrize("channel", ["flag", "equals-flag", "variable"])
def test_provider_hf_reaches_the_engine(run, channel):
    # CP-424: every way the launcher takes a provider takes `hf`, and the engine is handed it.
    run.project("example-product")
    args = {"flag": ["--provider", "hf"], "equals-flag": ["--provider=hf"], "variable": []}[channel]
    if channel == "variable":
        run.env["KENSAIAPP_AGENT_PROVIDER"] = "hf"

    result = run("example-product", *args)

    assert result.returncode == 0, result.stderr
    assert _forced(run) == "hf"


@pytest.mark.parametrize("channel", ["flag", "equals-flag", "variable"])
def test_provider_ollama_reaches_the_engine(run, channel):
    # CP-424: every way the launcher takes a provider takes `ollama`, and the engine is handed it.
    run.project("example-product")
    args = {
        "flag": ["--provider", "ollama"],
        "equals-flag": ["--provider=ollama"],
        "variable": [],
    }[channel]
    if channel == "variable":
        run.env["KENSAIAPP_AGENT_PROVIDER"] = "ollama"

    result = run("example-product", *args)

    assert result.returncode == 0, result.stderr
    assert _forced(run) == "ollama"


def test_an_exported_provider_is_the_same_force_and_the_flag_wins(run):
    run.project("example-product")
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"

    assert run("example-product").returncode == 0
    assert _forced(run) == "codex"
    assert run("example-product", "--provider=claude").returncode == 0
    assert _forced(run) == "claude"


def test_with_no_force_the_engine_is_handed_none(run):
    """Each step then runs on its own provider: the entry the instance's `.providers.toml` holds."""
    run.project("example-product")
    run.env.pop("KENSAIAPP_AGENT_PROVIDER", None)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _forced(run) is None
    assert "walk: provider=each step's own" in result.stdout


def test_unknown_provider_is_refused_before_the_engine(run):
    run.project("example-product")

    result = run("example-product", "--provider", "other")

    assert result.returncode != 0
    assert "provider must be claude, codex, gemini, hf or ollama (got 'other')" in result.stderr
    assert run.engine_argv() == []
