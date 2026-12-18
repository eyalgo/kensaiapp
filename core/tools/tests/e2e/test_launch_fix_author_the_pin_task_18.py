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
    run,
)



# --- the pin (Task 18) --------------------------------------------------------


def test_dry_run_prints_the_pin_line(run):
    """`pin_enter` runs right after the `CORE_DIR` guard, ahead of every other use of
    `CORE_DIR` — this fixture's `pin.json` marks `run.pin_root` as already its own pin, so the
    line reads `(inherited)`, not `(new)`."""
    run.round("1.0.0")
    result = run("thing", "1.0.0", "--dry-run")
    assert result.returncode == 0
    assert f"Pin: {run.pin_root} (inherited)" in result.stdout


def test_host_root_add_dir_is_kept_where_it_was(run):
    """The argv comes from the one adapter now (Task 18), not a hand-assembled `set --`; the
    host repo's own grant must still ride it."""
    run.round("1.0.0")
    run("thing", "1.0.0")
    argv = run.launched_argv()
    assert f"--add-dir={run.host}" in argv


def test_the_agent_flag_is_kept(run):
    run.round("1.0.0")
    run("thing", "1.0.0")
    argv = run.launched_argv()
    assert argv[argv.index("--agent") + 1] == "kaizen-fix-author"
