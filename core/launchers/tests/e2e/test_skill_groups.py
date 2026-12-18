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
    demo,
    run,
)
from test_skill_intelligence import (
    _intelligence,
)



# --- a grouped skill's group ------------------------------------------------------------------------


def test_a_grouped_skill_grants_its_group(run):
    # Codex only: on the Claude path the group is never `--add-dir`-granted (it reaches a Claude
    # run through the pin's plugin instead) — see test_claude_run_passes_no_group_add_dir_for_a_grouped_skill.
    run.skill("demo", _md(), group="pm")
    run.project("some-project")

    result = run("demo", "some-project", "--provider", "codex")

    assert result.returncode == 0, result.stderr
    group = run.root / "skills" / "pm"
    assert f"Group:     {group}" in result.stdout
    argv = run.codex_argv()
    assert _granted_dirs(argv) == [str(group)]


def test_the_group_is_read_off_the_skill_location_not_its_agent(run):
    _intelligence(run.skill("demo", _md(agent=None), group="elsewhere"), "codex")
    run.project("some-project")

    result = run("demo", "some-project", "--provider", "codex")

    assert result.returncode == 0, result.stderr
    argv = run.codex_argv()
    assert _granted_dirs(argv) == [str(run.root / "skills" / "elsewhere")]


def test_a_grouped_skill_with_an_external_product_grants_both(run):
    product = run.root / "external-product"
    product.mkdir()
    run.skill("demo", _md(), group="pm")
    run.project("some-project", product_path=str(product))

    result = run("demo", "some-project", "--provider", "codex")

    assert result.returncode == 0, result.stderr
    argv = run.codex_argv()
    granted = _granted_dirs(argv)
    assert granted == [str(run.root / "skills" / "pm"), str(product)]


def test_a_satellite_finds_its_skill_in_the_host_and_is_granted_the_hosts_group(run, tmp_path_factory):
    # A satellite holds no skills and no `skills` symlink: the skill lives only in the host, and
    # the host's group is what the run is granted. The project and the cwd stay the satellite's.
    host = tmp_path_factory.mktemp("host")
    test_support_instance_root.give_python(host)
    skill_dir = host / "skills" / "pm" / ".claude" / "skills" / "demo"
    skill_dir.mkdir(parents=True)
    (skill_dir / "SKILL.md").write_text("---\nname: demo\n---\n")
    (skill_dir / "launcher.md").write_text(_md())
    run.project("some-project")
    run.env["LAUNCH_SKILL_SKILLS_ROOT"] = str(host)
    assert not (run.root / "skills").exists()

    result = run("demo", "some-project", "--provider", "codex")

    assert result.returncode == 0, result.stderr
    assert f"Launcher:  {skill_dir / 'launcher.md'}" in result.stdout
    argv = run.codex_argv()
    assert _granted_dirs(argv) == [str(host / "skills" / "pm")]


def test_claude_run_passes_no_group_add_dir_for_a_grouped_skill(run):
    # The product `--add-dir` is still present for an absolute product path; the pin's own
    # trailing `--add-dir <pin root>` rides along too (pin delivery, unconditional) — only the
    # group's own directory is gone from the Claude command.
    product = run.root / "external-product"
    product.mkdir()
    run.skill("demo", _md(), group="pm")
    run.project("some-project", product_path=str(product))

    result = run("demo", "some-project")

    assert result.returncode == 0, result.stderr
    group = run.root / "skills" / "pm"
    argv = run.launched_argv()
    assert str(group) not in argv
    assert _granted_dirs(argv) == [str(product), str(run.pin_root)]


def test_a_grouped_skills_claude_launch_lists_its_group_and_no_other(run):
    # `tobiishi-drop` is a shipped `pm` skill with no `depends-on:`, so its grant reaches `pm`
    # alone; the session pin holds every other shipped group beside it.
    run.skill("tobiishi-drop", _md(), group="pm")
    run.project("some-project")

    result = run("tobiishi-drop", "some-project")

    assert result.returncode == 0, result.stderr
    listed, groups = _plugin_skills(run.launched_argv())
    assert "tobiishi-drop" in listed
    assert groups == {"pm"}


def test_a_flat_skills_claude_launch_lists_no_grouped_skill(demo):
    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    listed, groups = _plugin_skills(demo.launched_argv())
    assert "demo" in listed
    assert groups == set()


def test_a_skill_only_in_the_instance_is_not_found(run, tmp_path_factory):
    # The instance's own tree is never searched: a skill there and not in the host is refused.
    run.skill("demo", _md(), group="pm")
    run.project("some-project")
    host = tmp_path_factory.mktemp("host")
    test_support_instance_root.give_python(host)
    run.env["LAUNCH_SKILL_SKILLS_ROOT"] = str(host)

    result = run("demo", "some-project")

    assert result.returncode != 0
    assert f"no skill named 'demo' under {host}" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_a_flat_skill_grants_no_group(demo):
    # No group and no product — the pin's own trailing `--add-dir <pin root>` (Task 13) is the
    # only one left, not an empty list.
    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert "Group:" not in result.stdout
    argv = demo.launched_argv()
    granted = _granted_dirs(argv)
    assert granted == [str(demo.pin_root)]


def test_a_dry_run_prints_the_group_grant(run):
    # Codex only: on the Claude path the group is never granted with `--add-dir` (Task 13).
    run.skill("demo", _md(), group="pm")
    run.project("some-project")

    result = run("demo", "some-project", "--provider", "codex", "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert _granted_dirs(argv) == [str(run.root / "skills" / "pm")]
