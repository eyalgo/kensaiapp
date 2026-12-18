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
    _DELIVERED_PROVIDERS,
    _dry_run_argv,
    _instance_provider_file,
    _publish_endpoint,
    _skill_entry,
    demo,
    run,
)
from test_skill_intelligence import (
    _nothing_spawned,
)



def test_unforced_dry_run_goes_to_the_skills_entry(demo):
    result = demo("demo", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Provider:  claude" in result.stdout
    assert _dry_run_argv(result.stdout)[:2] == ["claude", "--print"]


def test_forced_codex_dry_run_goes_to_codex(demo):
    _publish_endpoint(demo)
    result = demo("demo", "some-project", "--provider", "codex", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Provider:  codex" in result.stdout
    assert _dry_run_argv(result.stdout)[0] == "codex-skill"
    assert "kensai.provider=codex" in result.stdout


def test_a_steps_entry_does_not_govern_the_skill_launcher(demo):
    text = _DELIVERED_PROVIDERS.replace('\ndesign = "claude"\n', '\ndesign = "codex"\n', 1)
    assert text != _DELIVERED_PROVIDERS
    script = _instance_provider_file(demo, text)

    result = demo("demo", "some-project", "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert "Provider:  claude" in result.stdout


def test_the_skill_entry_decides_an_unforced_launch(demo):
    _publish_endpoint(demo)
    script = _instance_provider_file(demo, _skill_entry("gemini"))

    result = demo("demo", "some-project", "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert "Provider:  gemini" in result.stdout
    assert _dry_run_argv(result.stdout)[0] == "agy"
    assert "kensai.provider=gemini" in result.stdout


def test_an_empty_variable_is_unforced(demo):
    demo.env["KENSAIAPP_AGENT_PROVIDER"] = ""

    result = demo("demo", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Provider:  claude" in result.stdout


def test_the_variable_forces_without_reading_the_file(demo):
    demo.env["KENSAIAPP_AGENT_PROVIDER"] = "gemini"
    without_entry = _DELIVERED_PROVIDERS.replace('\nskill = "claude"\n', "\n", 1)
    script = _instance_provider_file(demo, without_entry)

    result = demo("demo", "some-project", "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert "Provider:  gemini" in result.stdout


def test_a_forced_launch_on_a_copy_without_the_entry_goes_to_codex(demo):
    without_entry = _DELIVERED_PROVIDERS.replace('\nskill = "claude"\n', "\n", 1)
    assert without_entry != _DELIVERED_PROVIDERS

    for text in (without_entry, None):
        script = _instance_provider_file(demo, text)
        result = demo("demo", "some-project", "--provider", "codex", "--dry-run", script=script)

        assert result.returncode == 0, result.stderr
        assert "Provider:  codex" in result.stdout
        assert _dry_run_argv(result.stdout)[0] == "codex-skill"


def test_an_explicit_empty_provider_flag_is_refused_as_today(demo):
    result = demo("demo", "some-project", "--provider", "", "--dry-run")

    assert result.returncode != 0
    assert "unknown provider ''" in result.stderr
    _nothing_spawned(demo)


@pytest.mark.parametrize("contents", [b"[launchers\n", b"\xff", None,
                                       b'[launchers]\nskill = "grok"\n'],
                         ids=["malformed-toml", "non-utf8", "directory", "unknown-entry"])
@pytest.mark.parametrize("force_channel", ["flag", "environment"])
def test_a_force_bypasses_an_unreadable_or_invalid_provider_file(
    demo, contents, force_channel
):
    """CP-296: both force channels reach Codex regardless of the instance file's condition."""
    script = _instance_provider_file(demo, None)
    path = demo.root / ".providers.toml"
    if contents is None:
        path.mkdir()
    else:
        path.write_bytes(contents)
    if force_channel == "environment":
        demo.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"
    args = ("--provider", "codex") if force_channel == "flag" else ()

    result = demo("demo", "some-project", *args, "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert "Provider:  codex" in result.stdout
    assert _dry_run_argv(result.stdout)[0] == "codex-skill"
    assert ".providers.toml" not in result.stderr
