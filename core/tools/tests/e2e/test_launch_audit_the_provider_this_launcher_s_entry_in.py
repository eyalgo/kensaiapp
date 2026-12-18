"""Contract tests for `launch-audit.sh`.

Deliberately small — the guards, the round resolution delegated to `auditrun`, the fixed-prompt
guarantee, and the fail-closed handoff (chain into `launch-fix-author.sh`, or halt+notify) that
reads the round's own `audit.md` after the completion watch returns. Unlike the detach-and-return
siblings, this launcher always watches FOREGROUND — there is no `--wait` flag, because acting
after the run stops is what the launcher exists to do.

Isolation, as in `test_launch_fix_author.py`: the core-resident launcher derives its own core as
`SCRIPT_DIR/..` (Task 18) and resolves its instance root from its cwd (`$PWD`), so the fixture
copies the launcher and the pin machinery it now unconditionally reaches — `pin_enter` sources
`pin_run.sh`, which shells out to `pin.py`, and the one Claude builder `agent_run.py` (and its own
three module imports `model_assignment.py`, `task_context.py` and `env_file.py`) — into `<tmp>/example-satellite/core/tools/`,
and runs the script from there with `<tmp>/example-satellite/` as cwd, making that the instance root,
with `<tmp>/example-host/` — the host its `.env` binds — for its `--add-dir` to resolve to. `<tmp>/example-satellite/`
itself carries a `pin.json`, the same trick `core/launchers/tests/e2e/test_skill_shared_helpers_1.py`'s `_isolated_core`
uses — so `pin_enter` finds this tree already its own pin and neither re-execs nor copies the host:
what the fixture builds is exactly what runs. A fake `claude` on PATH records the argv it was
handed — the assertion surface for the fixed-prompt guarantee. The completion watch is always
stubbed via `$LAUNCH_AUDIT_WATCHER` (a recording, instantly-terminal Python stub — there is no
"real watcher" path to test here, since the watch is unconditional). The fail-closed handoff reads
`audit.md` off disk AFTER the watch returns — a test simulating a landed audit sets
`CLAUDE_WRITES_AUDIT_AT` so the stub `claude` writes the file as its one side effect (mirroring
what the real run would produce), never pre-creating it before the resolve step, which would trip
the refuse-to-overwrite guard on an explicit version instead. `launch-fix-author.sh` is likewise
stubbed as a sibling script beside the copied launcher, recording its own argv.
"""


from __future__ import annotations
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_launch_audit import (
    ANY_CALL_WATCH_STUB,
    _ENTRY,
    _TOOLS_DIR,
    _toml_with,
    _toml_without,
    run,
)



# --- the provider: this launcher's entry in .providers.toml ------------------------------------
#
# The launcher asks the one reader for `launchers.launch-audit` right after its usage check and
# runs on what it answers. It reads that one entry and no other: the fix author it chains into
# reads its own. The `claude --bg` argv carries no provider token, so what these cases look at is
# the call the launcher makes to the adapter (`run.adapter_calls()`), which the fixture's
# recording stand-in logs. The instance's own `.providers.toml` is the only file a case can
# change: no variable or flag selects the file.


def test_a_missing_entry_refuses_and_launches_nothing(run):
    run.set_providers(_toml_without(_ENTRY))
    watcher = run.tmp / "any_call_watcher.py"
    watcher.write_text(ANY_CALL_WATCH_STUB)
    watcher_log = run.tmp / "watch_any.log"
    run.round("1.0.0")

    result = run("thing", "1.0.0", extra_env={
        "LAUNCH_AUDIT_WATCHER": str(watcher), "WATCH_ANY_LOG": str(watcher_log)})

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr
    assert str(run.providers_file) in result.stderr
    assert run.launched_argv() == []                 # the stub `claude` received no argv
    assert run.adapter_calls() == []                 # the adapter was never called
    assert not watcher_log.exists()                  # no watcher call at all, not even --list-ids
    assert run.fix_author_argv() == []               # the fix author was never reached


def test_a_missing_entry_refuses_a_dry_run_too(run):
    run.set_providers(_toml_without(_ENTRY))
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_the_delivered_entry_puts_provider_claude_on_the_adapter_call(run):
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode == 0
    calls = run.adapter_calls()
    assert len(calls) == 1
    assert calls[0][calls[0].index("--provider") + 1] == "claude"
    assert "DRY RUN — would launch:" in result.stdout
    assert "--bg" in result.stdout


def test_the_claude_launch_grants_kaizen_audit(run):
    # This harness pins an isolated tree with no skill groups, so the grant is observed on the
    # argv the launcher hands the adapter. `kaizen-audit` declares `depends-on: kensaiapp-auditor`
    # (an agent), which adds no group — that half is `test_pin.py`'s.
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode == 0
    (call,) = run.adapter_calls()
    assert call.count("--grant-skill") == 1
    assert call[call.index("--grant-skill") + 1] == "kaizen-audit"


def test_an_entry_naming_an_unknown_provider_is_refused_by_name(run):
    run.set_providers(_toml_with(_ENTRY, "grok"))
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr and "grok" in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_an_entry_naming_codex_is_refused_by_name(run):
    run.set_providers(_toml_with(_ENTRY, "codex"))
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr and "codex" in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_a_missing_provider_file_is_refused_naming_the_file(run):
    run.providers_file.unlink()
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode != 0
    assert str(run.providers_file) in result.stderr
    assert "cp .providers.toml.example .providers.toml" in result.stderr   # CP-486
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_the_force_variable_is_ignored(run):
    run.round("1.0.0")

    result = run("thing", "--dry-run", extra_env={"KENSAIAPP_AGENT_PROVIDER": "codex"})

    assert result.returncode == 0
    calls = run.adapter_calls()
    assert calls[0][calls[0].index("--provider") + 1] == "claude"


def test_audit_reads_only_its_own_entry(run):
    """A copy lacking only the fix author's entry: the audit still launches and still reaches the
    fix author, which is where that entry is read (and, here, only a stub)."""
    run.set_providers(_toml_without("launch-fix-author"))
    d = run.round("1.0.0")

    result = run("thing", "1.0.0", extra_env={"CLAUDE_WRITES_AUDIT_AT": str(d / "audit.md")})

    assert result.returncode == 0
    assert run.launched_argv() != []                 # the audit launched
    assert run.fix_author_argv() == ["thing", "1.0.0"]


def test_audit_only_never_reaches_the_fix_author(run):
    run.set_providers(_toml_without("launch-fix-author"))
    d = run.round("1.0.0")

    result = run("thing", "1.0.0", "--audit-only",
                 extra_env={"CLAUDE_WRITES_AUDIT_AT": str(d / "audit.md")})

    assert result.returncode == 0
    assert run.fix_author_argv() == []


def test_a_chained_fix_author_without_its_entry_refuses_and_the_audit_stays(run):
    """The real fix author behind a landed audit, in a copy lacking only its own entry: it refuses
    at its first read, naming the entry, and the audit launcher hands that exit through. The audit
    that already landed is left where it is."""
    real_fix_author = run.script.parent / "launch-fix-author.sh"
    shutil.copy2(_TOOLS_DIR / "launch-fix-author.sh", real_fix_author)   # over the fixture's stub
    real_fix_author.chmod(0o755)
    run.set_providers(_toml_without("launch-fix-author"))
    d = run.round("1.0.0")

    result = run("thing", "1.0.0", extra_env={"CLAUDE_WRITES_AUDIT_AT": str(d / "audit.md")})

    assert run.launched_argv() != []                 # the audit ran
    assert result.returncode != 0
    assert "launchers.launch-fix-author" in result.stderr
    assert (d / "audit.md").exists()                 # the landed audit stays
    assert run.fix_author_argv() == []               # the stub was replaced, never reached


def test_a_missing_provider_reader_is_refused_by_name(run):
    """The guard is a rule of its own: without it the missing file surfaces as python3's own
    complaint, which names no launcher and no reader."""
    (run.script.parent / "providers.py").unlink()
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode != 0
    assert f"no provider reader at {run.script.parent / 'providers.py'}" in result.stderr
    assert run.adapter_calls() == []


def test_a_missing_intelligence_resolver_is_refused_by_name(run):
    """The reader imports the resolver, so its absence would otherwise be a traceback."""
    (run.script.parent / "run_intelligence.py").unlink()
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode != 0
    resolver = run.script.parent / "run_intelligence.py"
    assert f"no intelligence resolver at {resolver}" in result.stderr
    assert "Traceback" not in result.stderr
    assert run.adapter_calls() == []
