"""Contract tests for `skill/launcher.sh` — the one launcher for any skill carrying a `launcher.md`.

The launcher names no skill, so every fixture here writes its own `launcher.md` into a `tmp_path`
instance, and the suite pins what the launcher's header states: the fields, what an argument
name means, the refusals — of a call and of a declaration — before anything spawns, the fixed prompt
read off the spawned argv, and the shared telemetry and completion-watch tails. Two tests read a
real declaration — `skills/pm/.claude/skills/tobiishi-open/launcher.md`, the first skill to declare a
launch, `seed-pick`'s and `nemawashi-unpick`'s beside it,
`skills/scrum-master/.claude/skills/shukuba-retire/launcher.md` and
`skills/cpo/.claude/skills/project-finish-line/launcher.md` — so the files that ship are held to the same contract as the
fixtures. Every shipped **Reporter:** is also held to the registry and to what it reads.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance, and stubs for `claude`, the watcher, the notifier and `caffeinate`. The telemetry
helper (`core/tools/run_telemetry.sh`) is the real one; the package command it calls is a neutral
fixture installed under the case's own `HOME` (`install_telemetry_command`, shared with
`core/tools/tests/e2e/test_skill_launcher_telemetry.py`), because an isolated `HOME` cannot reach the
installed package. The real package is held to the helper's contract in `test_run_telemetry.py`.
"""


from __future__ import annotations
import ast
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from test_skill_launcher_telemetry import (
    COMMAND_VARIABLE,
    FIXTURE_COMMAND,
    FIXTURE_MODE_VARIABLE,
    fixture_calls,
    install_telemetry_command,
)
from kensaiapp_launchers_conftest import (
    _PRINT_RUN_HEAD,
    assert_launch_recorded_its_identity,
    _granted_dirs,
    _plugin_skills,
    _prompt_of,
    _provider_argv,
    _without_session_id,
)
from kensaiapp_launchers_conftest import CODEX_STUB

from test_skill_shared_helpers_1 import (
    _ABSENT_WAIT,
    _isolated_core,
    _md,
    _registered_reporter_names,
    demo,
    run,
)
from test_skill_launch import (
    _chain_hook_that_signals,
)



# --- the completion watch -----------------------------------------------------------------------


def test_the_watcher_is_told_the_label_the_prompt_and_the_launch_output(demo):
    demo("demo", "some-project")

    argv = demo.watcher_argv()
    assert argv != []
    # Outside git, the instance is named by the instance root's own folder.
    assert argv[argv.index("--label") + 1] == f"{demo.root.name} · some-project · demo"
    assert argv[argv.index("--provider") + 1] == "claude"
    assert argv[argv.index("--pid") + 1].isdigit()
    assert argv[argv.index("--log") + 1].startswith(str(demo.root / "system" / "logs" / "claude-demo-"))
    reporter = argv[argv.index("--reporter") + 1]
    assert reporter == "generic"
    assert reporter in _registered_reporter_names()
    assert argv[argv.index("--cwd") + 1] == str(demo.root)


def test_a_declaration_with_no_reporter_is_watched_by_generic_reading_nothing(demo):
    # Every launcher.md written before **Reporter:** existed takes this path, unchanged.
    demo("demo", "some-project")

    argv = demo.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "generic"
    assert "--artifact-path" not in argv and "--product-path" not in argv


def test_a_declared_reporter_reading_the_product_is_handed_the_product_path(run):
    (run.root / "products" / "thing").mkdir(parents=True)
    run.skill("demo", _md(reporter="prd", reads="product"))
    run.project("some-project", product_path="products/thing")

    result = run("demo", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "prd"
    assert argv[argv.index("--artifact-path") + 1] == str(run.root / "products" / "thing")
    assert f"Reporter:  prd reads {run.root / 'products' / 'thing'}" in result.stdout


def test_a_declared_reporter_reading_the_project_is_handed_the_project_directory(run):
    run.skill("demo", _md(reporter="finish-line", reads="project"))
    run.project("some-project")

    result = run("demo", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "finish-line"
    assert argv[argv.index("--artifact-path") + 1] == str(run.root / "system" / "projects" / "some-project")


def test_a_declared_reporter_reading_the_instance_is_handed_the_instance_root_with_no_argument(run):
    run.skill("demo", _md(arguments=None, prompt="invoke the demo skill.",
                          reporter="writing-bar", reads="instance"))

    result = run("demo")

    assert result.returncode == 0, result.stderr
    argv = run.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "writing-bar"
    assert argv[argv.index("--artifact-path") + 1] == str(run.root)
    assert f"Reporter:  writing-bar reads {run.root}" in result.stdout


@pytest.mark.parametrize("dry_run", [False, True])
def test_a_required_program_missing_from_path_refuses_the_launch_naming_it(run, dry_run):
    run.skill("demo", _md(requires="sh kensaiapp-no-such-program"))
    run.project("some-project")

    result = run("demo", "some-project", *(["--dry-run"] if dry_run else []))

    assert result.returncode != 0
    assert "kensaiapp-no-such-program not found on PATH" in result.stderr, result.stderr
    assert "Telemetry:" not in result.stdout
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
    assert run.watcher_argv(wait=_ABSENT_WAIT) == []


def test_required_programs_on_path_let_the_launch_go_on(run):
    run.skill("demo", _md(requires="sh python3"))
    run.project("some-project")

    result = run("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert run.launched_argv() != []


def test_an_explicit_generic_reporter_needs_nothing_to_read(demo):
    demo.skill("demo", _md(reporter="generic"))

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    argv = demo.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "generic"
    assert "--artifact-path" not in argv


def test_the_dry_run_names_the_reporter_and_watches_nothing(run):
    run.skill("demo", _md(reporter="finish-line", reads="project"))
    run.project("some-project")

    result = run("demo", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert f"Reporter:  finish-line reads {run.root / 'system' / 'projects' / 'some-project'}" in result.stdout
    assert run.watcher_argv(wait=_ABSENT_WAIT) == []


@pytest.mark.parametrize(
    "product_path, card",
    [
        ("products/missing", True),
        (None, True),
        (None, False),
    ],
)
def test_a_reporter_with_nothing_to_read_falls_back_to_generic_and_still_launches(run, product_path, card):
    run.skill("demo", _md(reporter="prd", reads="product"))
    run.project("some-project", product_path=product_path, card=card)

    result = run("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert "falls back to generic" in result.stdout
    assert run.launched_argv() != []
    argv = run.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "generic"
    assert "--artifact-path" not in argv


def test_an_optional_project_not_given_falls_back_to_generic(run):
    run.skill(
        "demo",
        _md(arguments="[<project>]", prompt="invoke demo[ for {project}].", reporter="finish-line", reads="project"),
    )

    result = run("demo")

    assert result.returncode == 0, result.stderr
    assert "falls back to generic" in result.stdout
    argv = run.watcher_argv()
    assert argv[argv.index("--reporter") + 1] == "generic"


def test_a_run_with_no_project_is_labelled_with_the_instance_and_the_skill(run):
    run.skill("demo", _md(arguments=None, prompt="invoke the demo skill."))

    run("demo")

    argv = run.watcher_argv()
    assert argv[argv.index("--label") + 1] == f"{run.root.name} · demo"


def test_a_run_from_a_worktree_is_labelled_with_the_checkout_it_was_cut_from(demo, tmp_path_factory):
    git = ["git", "-c", "user.email=suite@example.invalid", "-c", "user.name=suite"]
    subprocess.run(git + ["-C", str(demo.root), "init", "-q"], check=True)
    subprocess.run(git + ["-C", str(demo.root), "commit", "-q", "--allow-empty", "-m", "base"], check=True)
    tree = tmp_path_factory.mktemp("worktrees") / "branch-tree"
    subprocess.run(git + ["-C", str(demo.root), "worktree", "add", "-q", str(tree)], check=True)
    shutil.copytree(demo.root / ".claude", tree / ".claude")
    shutil.copytree(demo.root / "system", tree / "system")
    shutil.copy2(demo.root / ".providers.toml", tree / ".providers.toml")

    result = demo("demo", "some-project", cwd=str(tree))

    assert result.returncode == 0, result.stderr
    argv = demo.watcher_argv()
    assert argv[argv.index("--label") + 1] == f"{demo.root.name} · some-project · demo"


def test_keep_awake_is_forwarded_to_the_detached_completion_watcher(demo):
    demo.hold_watcher_until_kept_awake()
    result = demo("demo", "some-project", "--keep-awake")

    assert result.returncode == 0, result.stderr
    assert "-i" in demo.caffeinate_argv()


def test_no_notifier_still_watches_so_a_chain_hook_still_fires(demo):
    """The run is watched whether or not anything can be told: the watch is what hands a chain its
    outcome. With no notifier the watcher is told to notify nothing."""
    demo.env["LAUNCH_SKILL_NOTIFIER"] = str(demo.root / "nope" / "missing.sh")

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert demo.launched_argv() != []
    argv = demo.watcher_argv()
    assert argv[argv.index("--notify") + 1] == "/usr/bin/true"


def test_a_claude_run_hands_the_chain_hook_its_outcome_without_a_notifier(demo):
    hook, hook_outcome = _chain_hook_that_signals(demo.root)
    demo.env["DETACH_WATCHER_ON_COMPLETE"] = str(hook)
    demo.env["LAUNCH_SKILL_NOTIFIER"] = str(demo.root / "missing-notifier")
    demo.env.pop("LAUNCH_SKILL_WATCHER")

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert hook_outcome() == "completed"


def test_the_watcher_default_resolves_through_core_dir_with_the_override_unset(demo):
    demo.env.pop("LAUNCH_SKILL_WATCHER")

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert "completion watch skipped" not in result.stdout
    assert "Completion watch:" in result.stdout
    logs_dir = demo.root / "system" / "logs"
    assert any(logs_dir.glob("watch-demo-*.log"))


def test_a_missing_detach_library_prints_one_skip_line_and_the_launch_still_succeeds(demo, tmp_path_factory):
    script = _isolated_core(tmp_path_factory, "skill_path.py")

    result = demo("demo", "some-project", script=script)

    assert result.returncode == 0, result.stderr
    assert demo.launched_argv() != []
    assert "no completion-watch library at" in result.stdout
