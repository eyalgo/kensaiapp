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



# --- keep-awake (--keep-awake) -----------------------------------------------
# The held path is the shared keep-awake block in core/tools/detach_watcher.sh, proven
# behaviourally by that library's own suite, core/tools/test_detach_watcher.py, and proven to be
# the SAME block here by core/tools/test_keep_awake_binding.py; what this file pins is this launcher's own arg-parse
# recognizing the flag — the no-notifier note only prints when keep_awake was set.
# (Until 2026-08-22 this comment pointed at test_launch_cold_read.py, which does not exist.)


def test_keep_awake_without_a_notifier_notes_it_and_exits_zero(run):
    run.round("1.0.0")
    result = run("thing", "1.0.0", "--keep-awake")
    assert result.returncode == 0
    assert "keep-awake needs a completion watcher" in result.stdout
