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



# --- the fixed-prompt guarantee ----------------------------------------------


def test_launches_with_the_fixed_prompt_on_a_sonnet_driver(run):
    run.skill("demo-skill")
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv[0] == "--bg"
    assert argv[1].startswith(PROMPT_PREFIX)
    assert "--model" in argv and argv[argv.index("--model") + 1] == "sonnet"


def test_no_agent_slot_is_injected_into_the_measurement(run):
    # model_assignment.md § Eval runs: a role slot injects its loader stack before the task, and a
    # loader legitimately restates what its skills do. A measurement must not carry a posture.
    run.skill("demo-skill")
    run("demo-skill")
    assert "--agent" not in run.launched_argv()


def test_the_run_is_launched_in_auto_permission_mode(run):
    # Load-bearing, not cosmetic: under the inherited `acceptEdits` a --bg run stops forever on the
    # first Bash command no static rule matches, and no static rule can match one containing a
    # $variable. `auto` puts a classifier on each call instead.
    run.skill("demo-skill")
    run("demo-skill")
    argv = run.launched_argv()
    assert "--permission-mode" in argv
    assert argv[argv.index("--permission-mode") + 1] == "auto"


def test_allowed_tools_bare_and_print_are_never_passed(run):
    # --allowedTools REPLACES the settings allow list and would strip Skill/MCP; --bare skips
    # settings.json entirely; -p/--print never starts the session `claude agents` attaches to.
    run.skill("demo-skill")
    run("demo-skill")
    argv = run.launched_argv()
    for flag in ("--allowedTools", "--bare", "-p", "--print"):
        assert flag not in argv


def test_the_prompt_forbids_touching_a_skill_file(run):
    # The measure pass measures. Deciding what a failure means is a separate pass on a separate
    # brain reading the committed benchmark — that split is what keeps a limit-kill from costing
    # the reasoning as well as the numbers.
    run.skill("demo-skill")
    run("demo-skill")
    prompt = run.launched_argv()[1]
    assert "change no skill file" in prompt


def test_the_prompt_skips_the_viewer_steps(run):
    run.skill("demo-skill")
    run("demo-skill")
    prompt = run.launched_argv()[1]
    assert "skip steps 4 and 5" in prompt
