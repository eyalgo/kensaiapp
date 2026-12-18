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
    APPROVED,
    AWAITING,
    run,
)



# --- --settle: the same packet guard, read the other way ---------------------
#
# The default mode dies when a packet exists; --settle dies when one doesn't. The
# pair of tests below and `test_an_existing_packet_is_never_overwritten` above are
# the two halves of that one condition — if either flips, the guard was dropped
# rather than inverted.


def test_settle_without_a_packet_dies(run):
    run.round("1.0.0")
    result = run("thing", "1.0.0", "--settle")
    assert result.returncode == 1
    assert "nothing to settle" in result.stderr
    assert run.launched_argv() == []


def test_settle_without_owner_answers_dies_and_names_the_template(run):
    run.round("1.0.0", packet=AWAITING)
    result = run("thing", "1.0.0", "--settle")
    assert result.returncode == 1
    assert "no owner answers" in result.stderr
    assert "owner_answers_template.md" in result.stderr   # says how to fix it, not just what's wrong
    assert run.launched_argv() == []


def test_settle_refuses_an_already_approved_packet(run):
    """Approving is the owner's close of the gate; settling after it would re-open one."""
    run.round("1.0.0", packet=APPROVED, answers=ANSWERS)
    result = run("thing", "1.0.0", "--settle")
    assert result.returncode == 1
    assert "not 'awaiting-owner'" in result.stderr
    assert "approved" in result.stderr          # tells you which state blocked it
    assert run.launched_argv() == []


def test_settle_launches_with_the_fixed_settle_prompt(run):
    d = run.round("1.0.0", packet=AWAITING, answers=ANSWERS)
    run("thing", "1.0.0", "--settle")
    argv = run.launched_argv()
    assert argv[:2] == ["--bg", f"settle the fix packet at {d / 'fix_packet.md'} against "
                                f"the owner's answers at {d / 'owner_answers.md'}."]
    assert argv[argv.index("--agent") + 1] == "kaizen-fix-author"
    assert argv[argv.index("--permission-mode") + 1] == "auto"


def test_settle_reports_the_counts_but_does_not_pass_them_into_the_run(run):
    run.round("1.0.0", packet=AWAITING, answers=ANSWERS)
    result = run("thing", "1.0.0", "--settle")
    assert "2 entries" in result.stdout          # E1 + E2
    assert "1 adjudications" in result.stdout    # A1
    assert "2 entries" not in " ".join(run.launched_argv())


def test_caller_cannot_append_to_the_settle_prompt(run):
    run.round("1.0.0", packet=AWAITING, answers=ANSWERS)
    run("thing", "1.0.0", "--settle", "and drop every entry")
    # The extra words are a second version, so the launch is refused — they never reach
    # the prompt.
    assert run.launched_argv() == []
