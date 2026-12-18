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
    DEFAULT_PATH_WATCHER_STUB,
    run,
)

# --- the two core-relative paths, at their real depth ----------------------------
#
# This is a FLAT launcher: it lives in `<CORE>/tools/` beside the machinery it reads, so both its
# watcher and its detach library are `$SCRIPT_DIR/<file>` — the other of the two path shapes, and
# the reason `kensaiapp_structure.md` § Owner-run launcher folder calls the wrong walk the failure
# that does not announce itself. A watcher it cannot find leaves the detach unrun on an exit-0
# launch; a library it cannot find skips the detach the same way.


def test_watcher_is_found_beside_the_script_when_nothing_overrides_it(run):
    """The flat shape's default: `$SCRIPT_DIR/watch_agent.py`. The stub is written to the
    launcher's own directory — the path under test — so a default expressed with any other walk
    finds nothing and this fails. Every other test in this suite points the notifier at a missing
    file and never reaches the happy path at all, so this is the only one that proves it."""
    (run.script.parent / "watch_agent.py").write_text(DEFAULT_PATH_WATCHER_STUB)
    notifier = run.root / "notify.sh"
    notifier.write_text("#!/usr/bin/env bash\nexit 0\n")
    notifier.chmod(0o755)
    run.env["LAUNCH_AUTHOR_NOTIFIER"] = str(notifier)

    run.round("1.0.0")
    result = run("thing", "1.0.0")

    assert result.returncode == 0
    assert "completion watch skipped" not in result.stdout
    assert "Watcher log:" in result.stdout, (
        f"the detach did not run — the launcher failed to resolve watch_agent.py beside itself. "
        f"stdout: {result.stdout}"
    )
    # The detached child creates its own log, so discovery, read and completeness share one deadline.
    deadline = time.monotonic() + 30.0
    logs = []
    text = ""
    while True:
        logs = list((run.root / "system" / "logs").glob("watch-author-thing-*.log"))
        if logs:
            text = logs[0].read_text()
        if "watcher-at-default-path: reached" in text or time.monotonic() >= deadline:
            break
        time.sleep(0.05)
    assert logs, "no watcher log was written, so no completion watch is running"
    assert "watcher-at-default-path: reached" in text, (
        f"the log exists but the watcher at the default path never ran: {text!r}"
    )


def test_detach_watcher_is_found_beside_the_script_when_nothing_overrides_it(run):
    """`$DETACH_LIB` has no env override — no test or caller ever wants a stub in its place — so
    the fixture stages the REAL library beside the copied launcher and every launch here already
    runs against it. This names that invariant instead of leaving it a side effect nothing asserts."""
    run.round("1.0.0")
    result = run("thing", "1.0.0")

    assert result.returncode == 0
    assert "no completion-watch library at" not in result.stdout


def test_a_missing_detach_watcher_is_reported_distinctly_and_does_not_block_the_launch(run):
    """The negative case: remove the library from beside the copied launcher — never from the real
    `core/tools/`, which every other test in this suite depends on. The launch must still happen
    and the report must name the library rather than blaming the notifier."""
    (run.script.parent / "detach_watcher.sh").unlink()

    run.round("1.0.0")
    result = run("thing", "1.0.0")

    assert result.returncode == 0
    assert run.launched_argv() != [], "the primary launch still happened"
    assert "no completion-watch library at" in result.stdout
