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



# --- guards ------------------------------------------------------------------


def test_no_skill_arg_dies_with_usage(run):
    result = run()
    assert result.returncode == 1
    assert "usage: launch-fix-author.sh <skill>" in result.stderr


def test_unknown_skill_dies_before_launching(run):
    result = run("nope")
    assert result.returncode == 1
    assert "is 'nope' a real skill?" in result.stderr
    assert run.launched_argv() == []


def test_skill_without_an_evidence_vault_dies(run):
    (run.root / ".claude" / "skills" / "thing").mkdir(parents=True)
    result = run("thing")
    assert result.returncode == 1
    assert "no evidence vault" in result.stderr


def test_version_with_no_audit_dies(run):
    run.round("1.0.0", audit=False)
    result = run("thing", "1.0.0")
    assert result.returncode == 1
    assert "has not been audited" in result.stderr


def test_evidence_exists_but_nothing_is_audited_dies(run):
    run.round("1.0.0", audit=False)
    result = run("thing")
    assert result.returncode == 1
    assert "audit a round first" in result.stderr


def test_an_existing_packet_is_never_overwritten(run):
    run.round("1.0.0", packet="# Fix packet\n\n**State:** approved\n")
    result = run("thing")
    assert result.returncode == 1
    assert "a packet already exists" in result.stderr
    assert "approved" in result.stderr          # tells you which one you nearly clobbered
    assert run.launched_argv() == []
