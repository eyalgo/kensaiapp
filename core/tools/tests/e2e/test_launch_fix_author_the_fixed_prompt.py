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



# --- the fixed prompt --------------------------------------------------------


def test_launches_with_the_fixed_prompt_and_the_author_agent(run):
    d = run.round("1.0.0")
    run("thing", "1.0.0")
    argv = run.launched_argv()
    assert argv[:2] == ["--bg", f"author the fix packet for the thing skill from the audit at "
                                f"{d / 'audit.md'}. write it to {d / 'fix_packet.md'}."]
    assert "--agent" in argv and argv[argv.index("--agent") + 1] == "kaizen-fix-author"


def test_the_run_is_launched_in_auto_permission_mode(run):
    """Load-bearing: nobody can answer a permission prompt in a --bg run."""
    run.round("1.0.0")
    run("thing", "1.0.0")
    argv = run.launched_argv()
    assert argv[argv.index("--permission-mode") + 1] == "auto"


def test_caller_cannot_append_to_the_prompt(run):
    run.round("1.0.0")
    run("thing", "1.0.0", "and also fix everything else")
    # The extra word is a second version, so the launch is refused — it never reaches
    # the prompt.
    assert run.launched_argv() == []


def test_the_host_repo_is_added_so_core_and_symlinked_skills_resolve(run):
    run.round("1.0.0")
    run("thing", "1.0.0")
    argv = run.launched_argv()
    assert f"--add-dir={run.host}" in argv


def test_the_findings_count_is_reported_but_not_passed_into_the_run(run):
    run.round("1.0.0")
    result = run("thing", "1.0.0")
    assert "3 findings" in result.stdout          # 2 SG + 1 CL
    # The count is for the caller's eyes only — it must not steer the run. (Assert the
    # count, not the bare word: pytest names its tmp dir after the test, so "findings"
    # appears in every path in argv.)
    assert "3 findings" not in " ".join(run.launched_argv())


def test_dry_run_prints_the_command_without_launching(run):
    run.round("1.0.0")
    result = run("thing", "1.0.0", "--dry-run")
    assert result.returncode == 0
    assert "DRY RUN" in result.stdout
    assert "kaizen-fix-author" in result.stdout
    assert run.launched_argv() == []
