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



# --- the fixed prompt: outputs-only, skill not agent --------------------------


def test_run_invokes_the_kaizen_audit_skill_not_an_agent(run):
    run.round("1.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert "kaizen-audit" in result.stdout
    # A token check, not a substring one: the pin delivery's own `--agents` (Task 7) is a
    # different flag that happens to contain "--agent" as a substring.
    assert "--agent" not in result.stdout.split()
    # The launch command must also carry the two launcher-family invariants named in the intent
    # (change_spec §Fixed prompt; tl_instruction Task 2 §5): --permission-mode auto — REQUIRED,
    # since a --bg run that hits a prompt stops forever — and --add-dir on the host repo, so <CORE>
    # doctrine and the symlinked SKILL.md resolve. Substrings (not "--permission-mode auto" as one
    # phrase) because --dry-run echoes each argv token %q-escaped and space-separated.
    assert "--permission-mode" in result.stdout
    assert "auto" in result.stdout
    assert "--add-dir" in result.stdout


def test_outputs_only_producing_stack_absent_from_prompt(run):
    """The interpolated values are exactly {skill, round dir, prior dir, surfacing fact} — no
    path under the audited skill's producing stack (SKILL.md, its authoring prompt, templates,
    loader) ever reaches the fixed prompt."""
    run.round("1.0.0", audit=False)
    result = run("thing", "--dry-run")
    assert "SKILL.md" not in result.stdout
    assert "template" not in result.stdout.lower()
    assert "loader" not in result.stdout.lower()


def test_surfacing_fact_is_a_caller_flag(run):
    """Read off the actual launched prompt (unescaped), not --dry-run's `%q`-escaped echo —
    a multi-word phrase like "surfaces the owner's own work: no" is space-escaped per word
    under `printf %q` and would never match a plain substring check."""
    run.round("1.0.0", audit=False)
    run("thing", "1.0.0")
    without_argv = run.launched_argv()
    without_prompt = without_argv[without_argv.index("--bg") + 1]
    assert "surfaces the owner's own work: no" in without_prompt

    run.round("2.0.0", audit=False)
    run("thing", "2.0.0", "--surfaces-owner-work")
    with_argv = run.launched_argv()
    with_prompt = with_argv[with_argv.index("--bg") + 1]
    assert "surfaces the owner's own work: yes" in with_prompt
