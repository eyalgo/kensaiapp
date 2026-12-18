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
    WATCH_STUB,
    run,
)

# --- the one core-relative path this launcher has ---------------------------------
#
# `launch-audit.sh` is flat in `<CORE>/tools/`, so its watcher default is `$SCRIPT_DIR/watch_agent.py`
# — the other of the two path shapes, and the one `kensaiapp_structure.md` § Owner-run launcher folder
# calls the failure that does not announce itself. It has NO `$DETACH_LIB`, deliberately: it runs the
# watcher in the FOREGROUND under the utility form (`caffeinate -i -s` in front of the runner, no
# pid anywhere, nothing detached), so there is no detach-and-return tail for the shared home to serve and
# no second path to prove. Asserting one here would be checking for something correctly absent.


def test_watcher_is_found_beside_the_script_when_the_env_override_is_unset(run):
    """The only test here that drops `$LAUNCH_AUDIT_WATCHER`. Every other one stubs it and would
    stay green against a default expressed with the wrong walk — and a wrong walk here is quiet in
    its own way: `"$SCRIPT_DIR/locked_python.sh" "$WATCHER" … || true` swallows the failure, so the launcher carries on to
    its fail-closed artifact check and exits 0 having watched nothing.

    The stub is written to the launcher's own directory, which IS the path under test, and it exits
    immediately — the real watcher would hold this test open for its whole appear window, because
    this launcher waits on it rather than detaching it."""
    (run.script.parent / "watch_agent.py").write_text(WATCH_STUB)
    run.env.pop("LAUNCH_AUDIT_WATCHER", None)
    run.env["WATCH_ARGV_LOG"] = str(run.tmp / "default_path_watch_argv.log")

    run.skill()
    d = run.round("1.0.0", audit=False)
    result = run("thing", "1.0.0", "--audit-only",
                 extra_env={"CLAUDE_WRITES_AUDIT_AT": str(d / "audit.md")})

    assert result.returncode == 0
    argv = (run.tmp / "default_path_watch_argv.log").read_text().splitlines()
    assert argv, (
        "the watcher at the default path was never reached — the launcher failed to resolve "
        f"watch_agent.py beside itself. stdout: {result.stdout}"
    )
    assert argv[argv.index("--reporter") + 1] == "generic"
