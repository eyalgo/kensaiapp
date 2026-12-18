"""Contract tests for `launch-fix-author.sh`.

Deliberately small — the guards, the fixed-prompt guarantee, and the one piece of
real logic (picking the newest version). Everything else the launcher does is
covered by its siblings' suites.

Isolation, as in `test_launch_product_prd.py`: the core-resident launcher resolves its
instance root from its cwd (`$PWD`), so the fixture runs it with `<tmp>/example-satellite/`
as cwd — making that the instance root, with `<tmp>/example-host/` — the host its `.env` binds — for its
`--add-dir` to resolve to. (The fixture runs a copy under that tree; the copy's location
is incidental — cwd is what selects the instance.) A fake `claude` on PATH records the
argv it was handed, the assertion surface for the fixed-prompt guarantee: a dry run proves
what the script *would* print, the stub proves what it *does* pass.

Fixture is local — product-prd's own `run` fixture lives in its test file (env var names
specific to it), so this suite keeps its own.

Isolation, extended for Task 18: the launcher's own core is `SCRIPT_DIR/..`, and the pin
machinery it now unconditionally reaches (`pin_enter`, `pin.py`, `agent_run.py`, and the one
Claude builder's own two module imports) lives in a THIRD tree, `<tmp>/pin/`, kept apart from
`<tmp>/example-satellite/` — the shape a real pin always has — so the adapter's own trailing
`--add-dir <pin root>` (Task 7) can never coincide with an instance path a test asserts about.
`<tmp>/pin/` carries a `pin.json`, the same trick `core/launchers/tests/e2e/test_skill_shared_helpers_1.py`'s
`_isolated_core` uses, so `pin_enter` finds it already its own pin and neither re-execs nor
copies a host.
"""


from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_launch_fix_author import (
    ANSWERS,
    AWAITING,
    DEFAULT_PATH_WATCHER_STUB,
    _ENTRY,
    _toml_with,
    _toml_without,
    run,
)



# --- the provider: this launcher's entry in .providers.toml ------------------------------------
#
# The launcher asks the one reader for `launchers.launch-fix-author` right after its usage check
# and runs on what it answers — above the `--settle` split, so one entry governs both modes. The
# `claude --bg` argv carries no provider token, so what these cases look at is the call the
# launcher makes to the adapter (`run.adapter_calls()`), which the fixture's recording stand-in
# logs. The instance's own `.providers.toml` is the only file a case can change: no variable
# or flag selects the file.


def _arm_watcher(run):
    """Put a watcher stub at the launcher's own default path and a notifier that exists, so that a
    launch that got past the provider read would spawn a completion watch — and leave a log."""
    (run.script.parent / "watch_agent.py").write_text(DEFAULT_PATH_WATCHER_STUB)
    notifier = run.root / "notify.sh"
    notifier.write_text("#!/usr/bin/env bash\nexit 0\n")
    notifier.chmod(0o755)
    run.env["LAUNCH_AUTHOR_NOTIFIER"] = str(notifier)


def _watcher_logs(run):
    return list((run.root / "system" / "logs").glob("watch-author-*.log"))


def test_a_missing_entry_refuses_and_launches_nothing(run):
    run.set_providers(_toml_without(_ENTRY))
    _arm_watcher(run)
    run.round("1.0.0")

    result = run("thing", "1.0.0")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr
    assert str(run.providers_file) in result.stderr
    assert run.launched_argv() == []                 # the stub `claude` received no argv
    assert run.adapter_calls() == []                 # the adapter was never called
    assert _watcher_logs(run) == []                  # no completion watch was spawned


def test_a_missing_entry_refuses_a_dry_run_too(run):
    run.set_providers(_toml_without(_ENTRY))
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_the_missing_entry_also_refuses_settle_mode(run):
    run.set_providers(_toml_without(_ENTRY))
    run.round("1.0.0", packet=AWAITING, answers=ANSWERS)

    result = run("thing", "1.0.0", "--settle")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr
    assert run.launched_argv() == []
    assert run.adapter_calls() == []


def test_the_delivered_entry_puts_provider_claude_on_the_adapter_call(run):
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode == 0
    calls = run.adapter_calls()
    assert len(calls) == 1
    assert calls[0][calls[0].index("--provider") + 1] == "claude"
    assert "DRY RUN — would launch:" in result.stdout
    assert "--bg" in result.stdout and "kaizen-fix-author" in result.stdout


def test_an_entry_naming_codex_is_refused_by_name(run):
    run.set_providers(_toml_with(_ENTRY, "codex"))
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr and "codex" in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_a_missing_provider_file_is_refused_naming_the_file(run):
    run.providers_file.unlink()
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode != 0
    assert str(run.providers_file) in result.stderr
    assert "cp .providers.toml.example .providers.toml" in result.stderr   # CP-486
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_the_force_variable_is_ignored(run):
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode == 0
    calls = run.adapter_calls()
    assert calls[0][calls[0].index("--provider") + 1] == "claude"


def test_a_missing_provider_reader_is_refused_by_name(run):
    """The guard is a rule of its own: without it the missing file surfaces as python3's own
    complaint, which names no launcher and no reader."""
    (run.script.parent / "providers.py").unlink()
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode != 0
    assert f"no provider reader at {run.script.parent / 'providers.py'}" in result.stderr
    assert run.adapter_calls() == []


def test_a_missing_intelligence_resolver_is_refused_by_name(run):
    """The reader imports the resolver, so its absence would otherwise be a traceback."""
    (run.script.parent / "run_intelligence.py").unlink()
    run.round("1.0.0")

    result = run("thing", "1.0.0", "--dry-run")

    assert result.returncode != 0
    resolver = run.script.parent / "run_intelligence.py"
    assert f"no intelligence resolver at {resolver}" in result.stderr
    assert "Traceback" not in result.stderr
    assert run.adapter_calls() == []
