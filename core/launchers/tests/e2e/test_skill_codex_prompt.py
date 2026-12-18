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
    _dry_run_argv,
    _md,
    demo,
    run,
)
from test_skill_intelligence import (
    _intelligence,
)



# --- characterization: the Codex prompt, composed whole (refactor sweep, 2026-09-23) -----------
# These pin the exact sentence sequence the launcher composes for Codex, in both arms, so a
# change to how the prompt is assembled that alters one byte of it goes red. The adapter may
# wrap the prompt with text of its own, so each asserts the composed prompt is contained whole.


def test_codex_prompt_with_an_agent_is_composed_exactly(demo):
    result = demo("demo", "some-project", "--provider", "codex", "--dry-run")

    assert result.returncode == 0, result.stderr
    prompt = _dry_run_argv(result.stdout)[-1]
    expected = (
        "You are running a Kensaiapp unattended skill as the pm agent. "
        f"For every instruction in this run, <CORE> resolves to: {demo.core_dir}. "
        f"The instance root is: {demo.root}. "
        "Before doing anything else, read and follow the agent instructions in: "
        f"{demo.root}/.claude/agents/pm.md. "
        "Execute this fixed task: invoke the demo skill for the some-project project."
    )
    assert expected in prompt


def test_codex_prompt_without_an_agent_is_composed_exactly(run):
    _intelligence(run.skill("demo", _md(agent=None)), "codex")
    run.project("some-project")

    result = run("demo", "some-project", "--provider", "codex", "--dry-run")

    assert result.returncode == 0, result.stderr
    prompt = _dry_run_argv(result.stdout)[-1]
    expected = (
        "You are running a Kensaiapp unattended skill. "
        f"For every instruction in this run, <CORE> resolves to: {run.core_dir}. "
        f"The instance root is: {run.root}. "
        "Execute this fixed task: invoke the demo skill for the some-project project."
    )
    assert expected in prompt
