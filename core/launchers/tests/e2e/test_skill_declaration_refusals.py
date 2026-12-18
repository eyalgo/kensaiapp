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
    _md,
    run,
)



# --- refusals of the declaration ---------------------------------------------------------------


@pytest.mark.parametrize(
    "md, expected",
    [
        (_md(prompt=None), "no **Prompt:** line"),
        (_md(agent=None), "no **Agent:** and no intelligence/ folder"),
        (_md(agent="ghost"), "ghost has no agent file"),
        (_md(model="opus"), "belongs in intelligence/<provider>.md"),
        (_md(model="two words"), "belongs in intelligence/<provider>.md"),
        (_md(effort="high"), "belongs in intelligence/<provider>.md"),
        (_md(arguments="project"), "is neither <name> nor [<name>]"),
        (_md(arguments="<Project>"), "a name is lowercase"),
        (_md(arguments="[<key>] <project>", prompt="{project}[ {key}]"), "follows an optional"),
        (_md(arguments="<project> <project>"), "declared twice"),
        (_md(prompt="for {project} and {other}"), "{other} names no argument"),
        (_md(arguments="<project> <slug>", prompt="for {project}"), "never uses <slug>"),
        (_md(arguments="<project> [<key>]", prompt="{project} {key}"), "outside a [ … ] segment"),
        (_md(prompt="{project} [unclosed"), "is never closed"),
        (_md(prompt="{project} [a [b] c]"), "do not nest"),
        (_md(prompt="{project} ]"), "closes no '['"),
        (_md(prompt="{project} {open"), "a '{' is never closed"),
        (_md(reporter="no-such-reporter", reads="product"), "'no-such-reporter' is not a name in REGISTRY"),
        (_md(reporter="prd"), "prd needs **Reads:**"),
        (_md(reads="product"), "names no **Reporter:**"),
        (_md(reporter="prd", reads="docs"), "'docs' is not product, project or instance"),
        (
            _md(arguments="<slug>", prompt="for {slug}", reporter="finish-line", reads="project"),
            "needs <project> in **Arguments:**",
        ),
    ],
)
def test_a_defective_declaration_is_refused_naming_the_file_before_anything_spawns(run, md, expected):
    skill_dir = run.skill("demo", md)
    run.project("some-project")

    # --dry-run too: a defect is refused on every path, not only a real launch.
    result = run("demo", "some-project", "--dry-run")

    assert result.returncode != 0
    assert expected in result.stderr, result.stderr
    assert str(skill_dir / "launcher.md") in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def _group_only_agent(run, name):
    """An agent held only as `skills/<name>/.claude/agents/<name>.md` under the instance, with no
    flat file for it anywhere, and no pin in force — a dry run before any pin exists on this host
    makes none, which is the state this agent has to be found in."""
    path = run.root / "skills" / name / ".claude" / "agents" / f"{name}.md"
    path.parent.mkdir(parents=True)
    path.write_text(f"---\nname: {name}\n---\n")
    run.env["KENSAIAPP_PIN"] = ""
    return path


def test_declared_agent_only_in_group_launches_without_defect(run):
    run.skill("demo", _md(agent="delegate"))
    run.project("some-project")
    _group_only_agent(run, "delegate")

    result = run("demo", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "has no agent file" not in result.stderr


def test_codex_prompt_names_group_agent_file(run):
    run.skill("demo", _md(agent="delegate"))
    run.project("some-project")
    group_file = _group_only_agent(run, "delegate")

    result = run("demo", "some-project", "--dry-run", "--provider", "codex")

    assert result.returncode == 0, result.stderr
    assert str(group_file.resolve()) in result.stdout


def test_unknown_agent_refusal_names_the_group_shape(run):
    run.skill("demo", _md(agent="ghost"))
    run.project("some-project")

    result = run("demo", "some-project", "--dry-run")

    assert result.returncode != 0
    assert (
        "**Agent:** ghost has no agent file in any group (skills/<group>/.claude/agents/ghost.md)"
        in result.stderr
    ), result.stderr
    assert f"{run.root}/.claude/agents/ghost.md" not in result.stderr


def test_an_agent_held_by_neither_is_still_a_defect(run):
    # Task 14: the existence check is judged through `pin.py agent-file` — an agent absent from
    # both the instance and the pin is still refused, naming the declaration, before anything
    # spawns on either provider. (The parametrized `agent="ghost"` case above already covers the
    # dry-run/Claude path; this covers a real, non-dry-run launch on the Codex path.)
    run.skill("demo", _md(agent="ghost"))
    run.project("some-project")

    result = run("demo", "some-project", "--provider", "codex")

    assert result.returncode != 0
    assert "ghost has no agent file" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
    assert run.codex_argv(wait=_ABSENT_WAIT) == []


def test_a_defect_is_reported_ahead_of_a_missing_argument(run):
    run.skill("demo", _md(prompt=None))

    result = run("demo")

    assert "no **Prompt:** line" in result.stderr
    assert "needs <project>" not in result.stderr


def test_a_bracket_in_the_arguments_field_is_never_expanded_against_the_instance(run):
    run.skill("demo", _md(arguments="<project> [<k>]", prompt="{project}[ {k}]"))
    run.project("some-project")
    (run.root / "k").write_text("a file a glob [<k>] could never match, but [k] would\n")

    result = run("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert run.launched_prompt() == "some-project"
