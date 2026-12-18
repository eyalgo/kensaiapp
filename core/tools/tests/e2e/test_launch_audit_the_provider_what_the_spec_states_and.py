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
    _DELIVERED_PROVIDERS,
    _ENTRY,
    _toml_without,
    run,
)



# --- the provider: what the spec states and the cases above leave unasserted -------------------
#
# Added by the integrity review (development-code-integrity), each from the rule it names.


def test_a_provider_file_that_is_not_toml_is_refused_naming_the_file(run):
    """CP-350: a file that cannot be read as TOML is refused, naming its path."""
    run.set_providers("[launchers\nlaunch-audit = = claude\n")
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode != 0
    assert str(run.providers_file) in result.stderr
    assert "DRY RUN" not in result.stdout
    assert run.adapter_calls() == []


def test_a_dry_run_refuses_with_the_launch_s_own_message(run):
    """CP-351: the dry run refuses exactly where the launch would, with the same message."""
    run.set_providers(_toml_without(_ENTRY))
    run.round("1.0.0")

    launch = run("thing", "1.0.0")
    dry = run("thing", "1.0.0", "--dry-run")

    assert launch.returncode != 0 and dry.returncode != 0
    assert dry.stderr == launch.stderr
    assert run.adapter_calls() == []


def test_a_missing_entry_with_invalid_arguments_still_launches_nothing(run):
    """CP-349: with the entry missing and the skill not there either, the script exits non-zero
    and launches nothing, whichever message it prints first."""
    run.set_providers(_toml_without(_ENTRY))

    result = run("no-such-skill", "1.0.0")

    assert result.returncode != 0
    assert run.launched_argv() == []
    assert run.adapter_calls() == []
    assert run.fix_author_argv() == []


def test_a_provider_file_outside_the_instance_is_not_read(run):
    """CP-483: the script reads the file at the root of the instance it launches for. A complete
    `.providers.toml` at the pin root or in the host folder does not stand in for an
    instance file lacking the entry."""
    run.set_providers(_toml_without(_ENTRY))
    decoys = [run.pin_root / ".providers.toml", run.host / ".providers.toml"]
    for decoy in decoys:
        decoy.parent.mkdir(parents=True, exist_ok=True)
        decoy.write_text(_DELIVERED_PROVIDERS)
    run.round("1.0.0")

    result = run("thing", "--dry-run")

    assert result.returncode != 0
    assert f"launchers.{_ENTRY}" in result.stderr
    assert str(run.providers_file) in result.stderr
    assert all(str(decoy) not in result.stderr for decoy in decoys)
    assert run.adapter_calls() == []


def test_an_instance_that_binds_its_own_core_adds_no_host(run):
    """The host itself binds `CORE=core/`, relatively: it is its own host, so nothing is added."""
    (run.root / ".env").write_text("CORE=core/\n")
    run.round("1.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert result.returncode == 0
    assert str(run.host) not in result.stdout


def test_an_instance_with_no_env_file_adds_no_host(run):
    (run.root / ".env").unlink()
    run.round("1.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert result.returncode == 0
    assert str(run.host) not in result.stdout


def test_launch_audit_runs_no_python3(run, tmp_path):
    """A `python3` that only fails sits first on PATH: the launch, the watcher it holds awake
    and the adapter it calls all run through the runner, so none of them reaches it."""
    d = run.round("1.0.0", audit=False)
    path, marker = python3_that_only_fails(tmp_path, run.env["PATH"])
    run.env["PATH"] = path

    result = run("thing", "1.0.0", "--keep-awake",
                 extra_env={"CLAUDE_WRITES_AUDIT_AT": str(d / "audit.md")})

    assert result.returncode == 0, result.stderr
    assert run.launched_argv() != []
    assert run.watch_argv() != []
    assert python3_calls_outside_uv(marker) == []
