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



# --- the serialisation guard --------------------------------------------------


def test_refuses_to_launch_while_the_held_round_is_working(run):
    run.skill("demo-skill")
    run.hold(state="working")
    result = run("demo-skill")
    assert result.returncode != 0
    assert "an eval round is already running" in result.stderr
    assert run.launched_argv() == []


def test_the_guard_blocks_on_a_round_for_a_DIFFERENT_skill(run):
    # Deliberately coarse: two skills' rounds are two full executor fan-outs against one account,
    # which is exactly the pair that exhausted the window. Skill identity is not the axis.
    run.skill("demo-skill")
    run.hold(skill="some-other-skill", state="working")
    result = run("demo-skill")
    assert result.returncode != 0
    assert "some-other-skill" in result.stderr


def test_a_round_in_another_directory_still_blocks(run):
    # The limit that stops a round is per-ACCOUNT, and the 2026-07-26 incident was two rounds in two
    # worktrees of one repo — two different cwds. An earlier draft of this launcher filtered on cwd
    # and so would have watched both start and blocked neither; hence "still blocks".
    run.skill("demo-skill")
    run.hold(cwd="/somewhere/else/entirely", state="working")
    result = run("demo-skill")
    assert result.returncode != 0
    assert run.launched_argv() == []


def test_the_guard_does_not_depend_on_the_agents_name(run):
    # Claude Code renames a background agent shortly after launch — a round launched with a prompt
    # opening "run the skill-evals benchmark for the ..." was listed minutes later as "run
    # skill-evals benchmark product-prd". A name-matching guard reports a clear field seconds after a
    # round starts, which is why identity is the recorded id. The seeded agent's name here is
    # deliberately nothing like the prompt.
    run.skill("demo-skill")
    run.hold(state="working")
    result = run("demo-skill")
    assert result.returncode != 0
    assert PROMPT_PREFIX not in result.stderr


def test_a_finished_round_does_not_block_and_its_lock_is_cleared(run):
    # `stopped` is a finished round. If it blocked, the guard would latch after the first round and
    # every later launch would need --force. Clearing the stale lock as it passes is why there is no
    # cleanup step anyone has to remember.
    run.skill("demo-skill")
    run.hold(agent_id="held01", state="stopped")
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    assert run.launched_argv() != []
    assert run.lock_body()["agent_id"] != "held01"


def test_a_lock_naming_an_agent_that_no_longer_exists_is_stale(run):
    # The machine rebooted, or the agent aged out of the list. A lock that can only be cleared by
    # hand is a lock that will one day be deleted by hand at the wrong moment.
    run.skill("demo-skill")
    run.hold(agent_id="ghost01", state=None)  # lock written, agent absent from the list entirely
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    assert run.launched_argv() != []


def test_no_lock_at_all_launches_freely(run):
    run.skill("demo-skill")
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    assert run.launched_argv() != []


def test_force_launches_despite_a_held_round(run):
    run.skill("demo-skill")
    run.hold(state="working")
    result = run("demo-skill", "--force")
    assert result.returncode == 0, result.stderr
    assert run.launched_argv() != []


def test_an_unreadable_agent_list_does_not_block_a_launch(run):
    # The guard is a safety rail, not a gate. If `claude agents` cannot be parsed, refusing would
    # make the launcher unusable for a reason that has nothing to do with the account's load.
    run.skill("demo-skill")
    run.hold(state="working")
    (run.root / "agents.json").write_text("not json at all")
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    assert run.launched_argv() != []
