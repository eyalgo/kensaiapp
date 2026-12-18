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
    run,
)



# --- the completion watcher ---------------------------------------------------


def test_watcher_is_spawned_with_the_generic_reporter_and_run_identity(run):
    run.skill("demo-skill")
    run("demo-skill")
    argv = run.watcher_argv()
    assert "--reporter" in argv and argv[argv.index("--reporter") + 1] == "generic"
    assert "--label" in argv and "demo-skill" in argv[argv.index("--label") + 1]
    assert "--cwd" in argv and argv[argv.index("--cwd") + 1] == str(run.root)


def test_watcher_is_told_which_repo_head_proves_the_round_committed(run):
    # --head-repo is what turns "the run ended" into "the run ended and did/did not commit".
    run.skill("demo-skill")
    run("demo-skill")
    argv = run.watcher_argv()
    assert "--head-repo" in argv
    assert argv[argv.index("--head-repo") + 1] == str(run.root)


def test_watcher_excludes_agents_that_existed_before_the_launch(run):
    run.skill("demo-skill")
    run("demo-skill")
    argv = run.watcher_argv()
    assert "--exclude-ids" in argv
    assert argv[argv.index("--exclude-ids") + 1] == "pre1,pre2"


def test_watcher_is_found_at_its_resolved_home_when_the_env_override_is_unset(run):
    # This launcher lives at <CORE>/launchers/launch-skill-evals/, a sibling of <CORE>/tools/, so
    # its default watcher path resolves via CORE_DIR — derived from this folder's own location,
    # not a fixed number of parent steps. A wrong default leaves the file missing and silently
    # skips the watcher.
    run.skill("demo-skill")
    run.default_watcher()
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    assert "completion watch skipped" not in result.stdout


def test_watcher_is_not_spawned_when_no_notifier_is_installed(run):
    # Notification is an optional add-on; its absence must never fail a run.
    run.skill("demo-skill")
    run.no_notifier()
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    assert "completion watch skipped" in result.stdout
    assert run.launched_argv() != []


def test_watcher_output_goes_to_a_log_not_to_dev_null(run):
    # A detached process has nowhere else to put its output and nobody reads its exit code, so a
    # failed send and a crashed watcher are both perfectly silent without this.
    run.skill("demo-skill")
    run("demo-skill")
    run.watcher_argv()  # wait for the detached watcher to have written
    logs = list((run.root / "system" / "logs").glob("watch-evals-demo-skill-*.log"))
    assert len(logs) == 1
    body = logs[0].read_text()
    assert "watcher-stub: stdout line" in body
    assert "watcher-stub: stderr line" in body
