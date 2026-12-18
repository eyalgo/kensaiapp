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



# --- the resolver: grouped layout, not-found, ambiguous ----------------------


def test_a_grouped_skill_resolves_and_the_prompt_names_the_grouped_directory(run):
    skill_dir = run.grouped_skill("g", "demo-skill")
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    prompt = run.launched_argv()[1]
    assert str(skill_dir) in prompt


def test_a_grouped_skill_evals_group_is_no_longer_admitted_by_add_dir(run):
    """Task 17: a grouped `skill-evals` used to be admitted here with its own --add-dir; a Claude
    run now reaches every owned skill, flat or grouped, through the pin's plugin instead. The
    pin's own --add-dir (the pin root) is still present — just not the skill-evals group's."""
    run.skill("demo-skill")
    evals_dir = run.grouped_skill("experimental", "skill-evals", evals=False)
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert str(evals_dir.parents[2]) not in argv


def test_a_flat_skill_evals_adds_no_group_directory(run):
    """A flat `skill-evals` was already in the index; there was never a group grant to add here,
    and there still is not — only the pin's own --add-dir (the pin root) is present."""
    run.skill("demo-skill")
    run.skill("skill-evals", evals=False)
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    assert len(_granted_dirs(run.launched_argv())) == 1


def test_an_unresolvable_skill_evals_adds_no_group_directory(run):
    """A fixture instance with no `skill-evals` launches as before rather than refusing — only the
    pin's own --add-dir (the pin root) is present."""
    run.skill("demo-skill")
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    assert len(_granted_dirs(run.launched_argv())) == 1


def test_dry_run_prints_the_pin_line(run):
    # Task 17: pin_enter runs right after the CORE_DIR guard, ahead of everything else.
    run.skill("demo-skill")
    result = run("demo-skill", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert re.search(r"^Pin: .+\(inherited\)$", result.stdout, re.MULTILINE)


def test_the_claude_launch_grants_skill_evals(run):
    run.skill("demo-skill")

    result = run("demo-skill")

    assert result.returncode == 0, result.stderr
    listed, groups = _plugin_skills(run.launched_argv())
    assert "skill-evals" in listed
    assert groups == {"experimental"}


def test_launch_skill_evals_keeps_its_model(run):
    # Task 17: --model sonnet is an explicit ratifying/driving-model choice, not a seat/agent
    # grant the pin's plugin replaces — it rides through to the adapter unchanged.
    run.skill("demo-skill")
    result = run("demo-skill")
    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert "--model" in argv and argv[argv.index("--model") + 1] == "sonnet"


def test_grouped_fixture_builds_no_flat_path(run):
    run.grouped_skill("g", "demo-skill")
    assert not (run.root / ".claude" / "skills").exists()


def test_the_refusal_no_longer_says_where_a_name_resolves(run):
    run.skill("demo-skill")
    result = run(".claude/skills/demo-skill")
    assert result.returncode != 0
    assert "resolves under" not in result.stderr


def test_unknown_skill_dies_before_launching_naming_no_layout(run):
    result = run("nope")
    assert result.returncode != 0
    assert "no skill at" in result.stderr
    assert str(run.root) in result.stderr           # the root searched
    assert "'nope'" in result.stderr                  # the skill name
    assert ".claude/skills" not in result.stderr
    assert "skills/" not in result.stderr
    assert run.launched_argv() == []


def test_stderr_noise_on_a_clean_resolve_never_reaches_the_captured_path(run):
    """The resolver's own stderr is folded into the captured value today (2>&1), so any text a
    future resolver version prints on a successful exit would land INSIDE skill_dir. A stub
    resolver here — exit 0, a real directory on stdout, a line of noise on stderr — proves the
    fold does not happen: the launcher proceeds against the stdout path alone."""
    skill_dir = run.skill("demo-skill")
    stub = run.root / "stub_resolver.py"
    stub.write_text(
        "import sys\n"
        f"print({str(skill_dir)!r})\n"
        "print('resolver: a future warning', file=sys.stderr)\n"
    )
    run.env["LAUNCH_EVALS_RESOLVER"] = str(stub)
    result = run("demo-skill", "--dry-run")
    assert result.returncode == 0, result.stderr
    assert "resolver: a future warning" not in result.stdout


def test_ambiguous_skill_dies_naming_both_matching_directories(run):
    d1 = run.bare_grouped_skill("g1", "demo-skill")
    d2 = run.bare_grouped_skill("g2", "demo-skill")
    result = run("demo-skill")
    assert result.returncode != 0
    assert str(d1) in result.stderr
    assert str(d2) in result.stderr
    assert run.launched_argv() == []


def test_ambiguous_message_differs_from_not_found_message(run):
    run.bare_grouped_skill("g1", "demo-skill")
    run.bare_grouped_skill("g2", "demo-skill")
    ambiguous = run("demo-skill")
    not_found = run("nope")
    assert ambiguous.stderr != not_found.stderr
    assert ambiguous.returncode != 0
    assert not_found.returncode != 0


def test_dry_run_states_the_arm_it_would_run_under(run, tmp_path):
    """`a-launcher-tags-its-own-run` — a dry run that hides the instrument is a dry run that
    lies. With a runnable telemetry command and a published endpoint file present,
    `run_telemetry` prints the arm it derived (this launcher's own directory name) even though
    nothing is actually spawned."""
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    install_telemetry_command(tmp_path / "home", run.env)
    run.skill("demo-skill")
    result = run("demo-skill", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "kensai.arm=launch-skill-evals" in result.stdout
    assert "--settings" in result.stdout, "a dry run that hides the settings hides what a backgrounded run needs"
