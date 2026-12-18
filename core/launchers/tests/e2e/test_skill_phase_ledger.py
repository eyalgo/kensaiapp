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
    demo,
    run,
)



# --- the run's phase ledger and its declared settings --------------------------------------------

_LEDGER_NAME = "KENSAIAPP_PHASE_LEDGER"
_RESUME_NAME = "KENSAIAPP_RESUME_AFTER"
_RESUME_MD = {
    "arguments": "<project> [<after>]",
    "prompt": "invoke demo for {project}[ after task {after}].",
    "settings": f"{_RESUME_NAME}={{after}}",
}


def _without_run_identity(argv):
    """`argv` with what names one launch masked: its session id, and the phase ledger, whose path
    carries the launch's own time and process — in a Codex override, or in the settings document
    Claude is handed, which is read in place of its file name."""
    masked = []
    argv = _without_session_id(argv)
    for index, token in enumerate(argv):
        if token.startswith(f"shell_environment_policy.set.{_LEDGER_NAME}="):
            token = f"shell_environment_policy.set.{_LEDGER_NAME}=<ledger>"
        elif argv[index - 1] == "--settings" and Path(token).is_file():
            document = json.loads(Path(token).read_text())
            document.get("env", {}).pop(_LEDGER_NAME, None)
            token = json.dumps(document, sort_keys=True)
        masked.append(token)
    return masked


def _printed_tokens(stdout):
    """Every word of the command a dry run printed, after its `DRY RUN` line."""
    after = stdout.split("DRY RUN — would launch:", 1)[1]
    return shlex.split(after)


def _printed_env(stdout, provider, name):
    """The value the printed command hands the run for `name`, or None when it hands none: Claude
    carries it in the settings document it names, Codex as a `shell_environment_policy.set` override,
    Gemini in the `env` prefix."""
    tokens = _printed_tokens(stdout)
    if provider == "claude":
        settings = json.loads(Path(tokens[tokens.index("--settings") + 1]).read_text())
        return settings.get("env", {}).get(name)
    if provider == "codex":
        prefix = f"shell_environment_policy.set.{name}="
        values = [token[len(prefix):] for token in tokens if token.startswith(prefix)]
        return json.loads(values[0]) if values else None
    values = [token[len(name) + 1:] for token in tokens if token.startswith(f"{name}=")]
    return values[0] if values else None


def test_dry_run_shows_the_runs_phase_ledger_beside_its_log(demo):
    result = demo("demo", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    ledger = Path(_printed_env(result.stdout, "claude", _LEDGER_NAME))
    assert ledger.parent == demo.root / "system" / "logs"
    assert re.fullmatch(r"claude-demo-\d{8}-\d{6}-\d+\.phases\.jsonl", ledger.name), ledger.name


def test_a_launched_run_carries_the_ledger_named_for_its_own_log(demo):
    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    run_log = re.search(r"^Launched\. Run log: (.+\.jsonl)$", result.stdout, re.MULTILINE)
    assert run_log, result.stdout
    ledger = json.loads(Path(demo.launched_argv()[demo.launched_argv().index("--settings") + 1]).read_text())["env"][_LEDGER_NAME]
    assert ledger == run_log.group(1)[: -len(".jsonl")] + ".phases.jsonl"


def test_dry_run_shows_each_declared_setting(run):
    run.skill("demo", _md(**_RESUME_MD))
    run.project("some-project")

    result = run("demo", "some-project", "3", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _printed_env(result.stdout, "claude", _RESUME_NAME) == "3"
    assert _printed_env(result.stdout, "claude", _LEDGER_NAME)


def test_a_setting_whose_optional_argument_is_absent_is_dropped(run):
    run.skill("demo", _md(**_RESUME_MD))
    run.project("some-project")

    result = run("demo", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _printed_env(result.stdout, "claude", _RESUME_NAME) is None
    assert _printed_env(result.stdout, "claude", _LEDGER_NAME)


def test_a_setting_naming_no_argument_is_a_declaration_defect(run):
    run.skill("demo", _md(arguments="<project>", settings="KENSAIAPP_X={nothing}"))
    run.project("some-project")

    result = run("demo", "some-project")

    assert result.returncode != 0
    assert (
        f"{run.root}/.claude/skills/demo/launcher.md: **Settings:** 'KENSAIAPP_X={{nothing}}' "
        "names no argument that **Arguments:** declares — a token is NAME={argument}"
    ) in result.stderr, result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_a_setting_with_a_bad_name_is_a_declaration_defect(run):
    run.skill("demo", _md(**{**_RESUME_MD, "settings": "resume={after}"}))
    run.project("some-project")

    result = run("demo", "some-project", "3")

    assert result.returncode != 0
    assert (
        f"{run.root}/.claude/skills/demo/launcher.md: **Settings:** 'resume' — a name is capitals, digits and '_'"
    ) in result.stderr, result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


@pytest.mark.parametrize("provider", ["codex", "gemini"])
def test_settings_reach_the_codex_and_gemini_commands_too(run, provider):
    run.skill("demo", _md(**_RESUME_MD))
    run.project("some-project")

    result = run("demo", "some-project", "3", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _printed_env(result.stdout, provider, _RESUME_NAME) == "3"
    ledger = _printed_env(result.stdout, provider, _LEDGER_NAME)
    assert re.fullmatch(rf".+/system/logs/{provider}-demo-\d{{8}}-\d{{6}}-\d+\.phases\.jsonl", ledger), ledger
