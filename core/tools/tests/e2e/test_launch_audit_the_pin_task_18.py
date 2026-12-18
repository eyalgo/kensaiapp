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



# --- the pin (Task 18) ---------------------------------------------------------


def test_dry_run_prints_the_pin_line(run):
    """`pin_enter` runs right after the `CORE_DIR` guard, ahead of every other use of
    `CORE_DIR` — this fixture's `pin.json` marks `run.root` as already its own pin, so the
    line reads `(inherited)`, not `(new)`."""
    run.round("1.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert result.returncode == 0
    assert f"Pin: {run.pin_root} (inherited)" in result.stdout


def test_launch_audit_passes_no_audit_group_add_dir(run):
    """kaizen-audit's own group, when it resolves grouped, now reaches the run through the
    pin's plugin — not a second `--add-dir` this launcher used to assemble by hand."""
    group_dir = run.grouped_skill("g", "kaizen-audit")
    run.round("1.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert result.returncode == 0
    assert str(group_dir.parents[2]) not in result.stdout   # <root>/skills/g, never granted


def test_host_root_add_dir_is_kept_where_it_was(run):
    run.round("1.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert result.returncode == 0
    assert "--add-dir" in result.stdout
    assert str(run.host) in result.stdout
