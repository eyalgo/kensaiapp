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
    _SCRIPT,
    run,
)



# --- the run's provenance (CP-222, CP-226, CP-227, CP-229, CP-230) -----------------------------


def test_the_run_telemetry_call_carries_the_four_provenance_keys():
    support.assert_run_telemetry_call_carries_provenance(_SCRIPT)


def _dry_run_with_endpoint(run, tmp_path):
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    install_telemetry_command(tmp_path / "home", run.env)
    result = run("demo-skill", "--dry-run")
    assert result.returncode == 0, result.stderr
    return result


def test_the_stamp_is_model_sonnet_source_tier_with_no_effort(run, tmp_path):
    """The driver goes at the fixed tier `sonnet`, so the stamp carries model_assignment.py's
    answer for it — `sonnet`, a null effort — and says `tier`, after the unchanged skill pair."""
    run.skill("demo-skill")
    result = _dry_run_with_endpoint(run, tmp_path)

    assert "kensai.skill=demo-skill" in result.stdout
    assert_provenance_stamped(
        result.stdout, provider="claude", model="sonnet", source="tier", after=("skill",)
    )


def test_the_argv_still_carries_model_sonnet_and_no_effort(run, tmp_path):
    """The run goes at what it went at before (CP-226): --model sonnet, and no --effort — the
    evaluated skill's own intelligence is never read (CP-222)."""
    skill_dir = run.skill("demo-skill")
    (skill_dir / "intelligence").mkdir()
    (skill_dir / "intelligence" / "claude.md").write_text(
        "**Model:** claude-opus-5-5\n**Effort:** high\n"
    )
    result = _dry_run_with_endpoint(run, tmp_path)

    assert re.search(r"--model\s+sonnet\s", result.stdout), result.stdout
    assert "--effort" not in result.stdout
    assert "claude-opus-5-5" not in result.stdout
