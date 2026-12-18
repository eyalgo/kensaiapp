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
    run,
)



# --- round resolution (delegated to auditrun.resolve_target) -----------------


def test_newest_unaudited_round_is_interpolated(run):
    run.round("1.0.0", audit=True)
    run.round("1.1.0", audit=False)
    result = run("thing", "--dry-run")
    # The resolved round is v1.1.0, reported on its own line — v1.0.0 (audited) legitimately
    # still appears as the interpolated PRIOR round, so this checks the resolved round
    # specifically rather than asserting "v1.0.0" is absent from the output altogether.
    assert "round v1.1.0" in result.stdout


def test_nothing_to_audit_dies(run):
    run.round("1.0.0", audit=True)
    run.round("2.0.0", audit=True)
    result = run("thing")
    assert result.returncode == 1
    assert "nothing to audit" in result.stderr
    assert run.launched_argv() == []


def test_refuse_to_overwrite_existing_audit(run):
    run.round("1.0.0", audit=True)
    result = run("thing", "1.0.0")
    assert result.returncode == 1
    assert "delete it yourself" in result.stderr
    assert run.launched_argv() == []


def test_prose_positional_never_reaches_the_prompt(run):
    run.round("1.0.0", audit=False)
    result = run("thing", "and also fix everything")
    # The extra words are read as one version positional; it names no round, so the guard
    # fails before anything is built — the prose never reaches the prompt.
    assert result.returncode == 1
    assert run.launched_argv() == []


def test_prior_absent_interpolates_no_prior(run):
    run.round("1.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert "prior round" not in result.stdout
