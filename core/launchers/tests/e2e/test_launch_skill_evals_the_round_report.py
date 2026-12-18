"""Contract tests for `launch-skill-evals/launcher.sh`.

The shared half — the fixed-prompt guarantee, the `--permission-mode auto` requirement, the
watcher wiring, the CORE_DIR-resolved watcher default — is pinned the way every launcher suite
pins it, and for the same reasons. What is specific to this launcher, and why each is worth
a test:

- **The serialisation guard.** This launcher's reason to exist beyond pollution control: it
  refuses to start a round while another is live. On 2026-07-26 two rounds were launched in
  parallel and both died on the account session limit, losing the reasoning as well as the
  benchmark. A guard that can be forgotten is prose; these tests pin it as behaviour — that it
  fires across skills and across directories (the incident was two worktrees of one repo), that
  it does NOT fire on a finished or vanished round, and that `--force` and `--dry-run` pass.
  It identifies by the recorded agent id, never by the agent's name: Claude Code renames a
  background agent shortly after launch, so a name-matching guard reports a clear field about a
  minute into every round. The lock protocol itself is `<CORE>/tools/evals_round_lock.py`'s,
  tested there; these tests pin only what this launcher does with it.
- **The round report derives from the HIGHEST iteration, not the count.** The two differ the
  moment the sequence has a gap, and `evals/workspace/` is gitignored, so a miscount points a
  round at a directory it would overwrite unrecoverably. The fixture deliberately builds a
  gapped sequence, which is the only shape where a counting bug is visible.
- **A Sonnet driver and no `--agent`.** `model_assignment.md` § Runs with no standing slot puts
  an autonomous tool loop at the worker tier; § Eval runs explains why a role slot must not be
  injected into a measurement. Both are silent regressions if lost — the run still works, it
  just costs the wrong amount or carries a posture it should not.
- **No host-global archive default.** `kensaiapp_structure.md` § core/tools forbids a shared
  tool baking in a machine-local path, so the archive destination comes from
  `KENSAIAPP_EVAL_HISTORY` and its absence is reported rather than guessed.

Isolation: the fixture runs the real script with `tmp_path` as cwd (which the launcher resolves
as its instance root, `$PWD`). A fake `claude` on PATH records the argv it was handed and also
answers `claude agents --json --all` from a test-controlled file, so the serialisation guard can
be driven without any real agent. The watcher and notifier are stubbed via
`LAUNCH_EVALS_WATCHER` / `LAUNCH_EVALS_NOTIFIER`, except the one default-path test which unsets
the watcher override on purpose.
"""


from __future__ import annotations
import json
import os
import re
import subprocess
import time
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from provenance_test_support import assert_provenance_stamped
from test_skill_launcher_telemetry import install_telemetry_command
from kensaiapp_launchers_conftest import _granted_dirs, _plugin_skills

from test_launch_skill_evals import (
    PROMPT_PREFIX,
    run,
)



# --- the round report ---------------------------------------------------------


def test_first_round_is_reported_as_iteration_1(run):
    run.skill("demo-skill")
    result = run("demo-skill", "--dry-run")
    assert "iteration-1 (first ever)" in result.stdout


def test_the_next_iteration_is_highest_plus_one_not_count_plus_one(run):
    # The gap is the point: iterations 1, 2, 5 count 3 but reach 5. A counting bug would name
    # iteration-4 here and, worse, iteration-3 on the very next round — overwriting a directory
    # that workspace/'s gitignore makes unrecoverable.
    run.skill("demo-skill", iterations=(1, 2, 5))
    result = run("demo-skill", "--dry-run")
    assert "iteration-6" in result.stdout
    assert "highest existing is iteration-5" in result.stdout


def test_a_non_numeric_iteration_directory_is_ignored(run):
    run.skill("demo-skill", iterations=(1, "scratch"))
    result = run("demo-skill", "--dry-run")
    assert "iteration-2" in result.stdout


def test_the_round_report_is_not_passed_into_the_run(run):
    # Same rule as the sibling launchers: the report is for the caller's eyes. Feeding a derived
    # iteration number into the prompt would let it disagree with the one the workflow derives.
    run.skill("demo-skill", iterations=(1, 2, 5))
    run("demo-skill")
    prompt = [a for a in run.launched_argv() if a.startswith(PROMPT_PREFIX)]
    assert len(prompt) == 1
    assert "iteration-6" not in prompt[0]
    assert "highest existing" not in prompt[0]
