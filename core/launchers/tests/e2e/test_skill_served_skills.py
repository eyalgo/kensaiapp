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
    _dry_run_argv,
    _md,
    run,
)
from test_skill_hf import (
    _give_hf_token,
)
from test_skill_ollama import (
    _point_at,
)
from test_skill_phase_ledger import (
    _without_run_identity,
)



# --- the plan step's served skills: KENSAIAPP_SERVED_SKILLS --------------------------------------

_SERVED_VARIABLE = "KENSAIAPP_SERVED_SKILLS"
_SERVED_NAMES = ("development-plan", "ad-hoc-plan")


@pytest.fixture
def plan(run):
    """A `development-plan` skill in the instance's `tech-lead` group and a project to plan for,
    with the system's temporary directory a folder of the case's own, where a served run's copy
    lands."""
    run.skill("development-plan", _md(), group="tech-lead")
    run.project("some-project")
    run.temporary = run.root / "temporary"
    run.temporary.mkdir()
    run.env["TMPDIR"] = str(run.temporary)
    return run


def _plan_dry_run(plan, provider, served):
    """The provider argv a dry run of the plan skill prints, the variable holding `served`, or
    unset for None."""
    if served is None:
        plan.env.pop(_SERVED_VARIABLE, None)
    else:
        plan.env[_SERVED_VARIABLE] = served
    result = plan("development-plan", "some-project", "--provider", provider, "--dry-run")
    assert result.returncode == 0, result.stderr
    return _dry_run_argv(result.stdout)


def _is_a_served_copy(plan, copy):
    return (
        copy.name == "copy"
        and copy.parent.name.startswith("kensaiapp-served-skills-")
        and copy.parent.parent == plan.temporary.resolve()
        and all((copy / name / "SKILL.md").is_file() for name in _SERVED_NAMES)
    )


@pytest.mark.parametrize("provider", ["claude", "hf", "ollama"])
def test_a_served_claude_launch_is_handed_the_written_copy(plan, request, provider):
    if provider == "hf":
        _give_hf_token(plan)
    if provider == "ollama":
        _point_at(plan, request.getfixturevalue("ollama_server"))

    argv = _plan_dry_run(plan, provider, "1")

    plugin = Path(argv[argv.index("--plugin-dir") + 1])
    copy = plugin.parent / "copy"
    assert plugin.name == "plugin"
    assert _is_a_served_copy(plan, copy)
    for name in _SERVED_NAMES:
        assert (plugin / "skills" / name).resolve() == copy / name
    assert _granted_dirs(argv) == [str(plan.pin_root), str(plugin.parent)]


def test_a_served_codex_launch_selects_the_copy_and_grants_no_group_folder(plan):
    product = plan.root / "external-product"
    product.mkdir()
    (plan.root / "system" / "projects" / "some-project" / "project.md").write_text(
        f"**Product path:** {product}\n"
    )

    argv = _plan_dry_run(plan, "codex", "1")

    copy = Path(argv[argv.index("--served-root") + 1])
    assert _is_a_served_copy(plan, copy)
    assert argv[argv.index("--skill-name") + 1] == "development-plan"
    assert argv[argv.index("--skill-path") + 1] == str(copy / "development-plan" / "SKILL.md")
    assert argv.count("--skill-path") == 1
    assert _granted_dirs(argv) == [str(product)]


def test_served_skills_leave_the_gemini_command_unchanged(plan):
    assert _plan_dry_run(plan, "gemini", "1") == _plan_dry_run(plan, "gemini", None)
    assert list(plan.temporary.glob("kensaiapp-served-skills-*")) == []


@pytest.mark.parametrize("provider", ["claude", "codex"])
def test_an_empty_served_skills_value_launches_as_unset(plan, provider):
    empty = _plan_dry_run(plan, provider, "")
    unset = _plan_dry_run(plan, provider, None)

    assert _without_run_identity(empty) == _without_run_identity(unset)
    assert list(plan.temporary.glob("kensaiapp-served-skills-*")) == []


@pytest.mark.parametrize("provider", ["claude", "codex", "gemini"])
@pytest.mark.parametrize("value", ["0", "true", "11", " "])
def test_a_served_skills_value_other_than_1_is_refused_naming_the_variable(plan, value, provider):
    plan.env[_SERVED_VARIABLE] = value

    result = plan("development-plan", "some-project", "--provider", provider)

    assert result.returncode == 1
    assert result.stderr == (
        f"skill: KENSAIAPP_SERVED_SKILLS is '{value}', and only 1 or empty is accepted — the "
        "change chain sets it to 1 on its plan step's launch\n"
    )
    assert plan.launched_argv(wait=_ABSENT_WAIT) == []
    assert plan.codex_argv(wait=_ABSENT_WAIT) == []
    assert plan.gemini_argv(wait=_ABSENT_WAIT) == []
    assert plan.watcher_argv(wait=_ABSENT_WAIT) == []


# Each stub writes its record beside the target and renames it into place, so the record exists
# only once it is whole.
_NAMES_RECORDING_CLAUDE = """#!/usr/bin/env bash
env > "$CLAUDE_ENV_LOG.partial"
mv "$CLAUDE_ENV_LOG.partial" "$CLAUDE_ENV_LOG"
printf '%s\\n' '{"type":"result","subtype":"success","is_error":false,"result":"ok"}'
"""

_ENVIRONMENT_RECORDING_WATCHER = """import json, os
record = os.environ["WATCHER_ENV_LOG"]
with open(record + ".partial", "w") as fh:
    json.dump(dict(os.environ), fh)
os.replace(record + ".partial", record)
"""


def _once_written(path):
    """The record's text, waited for with no deadline of this file's own."""
    while not path.exists():
        time.sleep(0.05)
    return path.read_text()


def test_the_served_skills_variable_reaches_nothing_the_launcher_starts(plan):
    stub_dir = plan.root / "recording-claude-bin"
    stub_dir.mkdir()
    stub = stub_dir / "claude"
    stub.write_text(_NAMES_RECORDING_CLAUDE)
    stub.chmod(0o755)
    watcher = plan.root / "recording_watcher.py"
    watcher.write_text(_ENVIRONMENT_RECORDING_WATCHER)
    run_log, watcher_log = plan.root / "run.env", plan.root / "watcher.env"
    plan.env.update({
        "PATH": f"{stub_dir}{os.pathsep}{plan.env['PATH']}",
        "LAUNCH_SKILL_WATCHER": str(watcher),
        "CLAUDE_ENV_LOG": str(run_log),
        "WATCHER_ENV_LOG": str(watcher_log),
        _SERVED_VARIABLE: "1",
    })

    result = plan("development-plan", "some-project")

    assert result.returncode == 0, result.stderr
    run_names = [line.partition("=")[0] for line in _once_written(run_log).splitlines()]
    watcher_names = json.loads(_once_written(watcher_log))
    for names in (run_names, watcher_names):
        assert "WATCHER_ENV_LOG" in names
        assert _SERVED_VARIABLE not in names
    # The run was a served one, so the variable was read before it was removed.
    assert len(list(plan.temporary.glob("kensaiapp-served-skills-*/copy/development-plan"))) == 1


def test_a_served_codex_run_registers_no_root_holding_a_served_name(plan):
    plan.env[_SERVED_VARIABLE] = "1"

    result = plan("development-plan", "some-project", "--provider", "codex")

    assert result.returncode == 0, result.stderr
    run_log = Path(re.search(r"Launched\. Run log: (.+)", result.stdout).group(1))
    # The stub writes both its records before it answers the turn, so the finished turn means
    # they are whole. Waited for with no deadline of this file's own.
    while not (run_log.exists() and "turn.completed" in run_log.read_text()):
        time.sleep(0.05)
    argv = plan.codex_argv()
    selected = Path(argv[argv.index("--skill-path") + 1])
    copy = selected.parents[1]
    assert _is_a_served_copy(plan, copy)
    assert selected == copy / "development-plan" / "SKILL.md"
    log = Path(plan.env["CODEX_ARGV_LOG"]).with_suffix(".requests.json")
    roots = [Path(root) for root in json.loads(log.read_text())["roots"]]
    assert copy in roots
    others = [root for root in roots if root != copy]
    for root in others:
        assert set(_SERVED_NAMES).isdisjoint(entry.name for entry in root.iterdir()), root
    host = plan.pin_root.resolve() / "skills"
    assert host / "pm" / ".claude" / "skills" in others
    assert host / "tech-lead" / ".claude" / "skills" not in roots
    assert str(plan.root / "skills" / "tech-lead") not in _granted_dirs(argv)
