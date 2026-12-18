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
    demo,
    run,
)



# --- telemetry -----------------------------------------------------------------------------------


def test_a_present_instrument_endpoint_hands_the_spawn_settings(demo, tmp_path):
    # `--settings` is now unconditional under a pin (Task 7's merged document, always present) —
    # the meaningful assertion is the merged document's own `env`, not `--settings`'s bare presence.
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    demo.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    argv = demo.launched_argv()
    settings_path = Path(argv[argv.index("--settings") + 1])
    merged = json.loads(settings_path.read_text())
    assert merged["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://127.0.0.1:9/v1"


def test_claude_argv_carries_instrument_settings_once(demo, tmp_path):
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    demo.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert demo.launched_argv().count("--settings") == 1


def test_a_missing_instrument_library_leaves_the_launch_uninstrumented_but_successful(demo, tmp_path_factory):
    script = _isolated_core(tmp_path_factory, "skill_path.py", "detach_watcher.sh")

    result = demo("demo", "some-project", script=script)

    assert result.returncode == 0, result.stderr
    assert "no instrument library at" in result.stdout
    argv = demo.launched_argv()
    settings_path = Path(argv[argv.index("--settings") + 1])
    merged = json.loads(settings_path.read_text())
    assert "OTEL_EXPORTER_OTLP_ENDPOINT" not in merged.get("env", {})


_REFUSING_RUNNER = """\
import sys
sys.stderr.write("agent_run: refused for the test\\n")
sys.exit(2)
"""


def test_a_refusal_from_the_claude_builder_is_the_launchers_refusal(demo, tmp_path_factory):
    """The Claude argv is read from `agent_run.py --print-argv`. A refusal there used to be
    swallowed by the process substitution, and the launcher went on with an empty argv — under
    bash 3.2 it died on `claude_argv[@]: unbound variable`, under bash 4.4+ it launched nothing and
    said so. The runner's own message reaches the caller, the launcher names the refusal and its
    exit code, and nothing spawns."""
    script = _isolated_core(tmp_path_factory, "skill_path.py", "detach_watcher.sh")
    (script.parents[2] / "tools" / "agent_run.py").write_text(_REFUSING_RUNNER)

    result = demo("demo", "some-project", script=script)

    assert result.returncode != 0
    assert "agent_run: refused for the test" in result.stderr
    assert "the launch was refused (exit 2)" in result.stderr
    assert "unbound variable" not in result.stderr
    assert "Launched." not in result.stdout
    assert demo.launched_argv(wait=_ABSENT_WAIT) == []


_SILENT_RUNNER = """\
import sys
sys.exit(0)
"""


def test_a_builder_that_prints_no_command_is_refused(demo, tmp_path_factory):
    """The other half of the same fix: a builder that exits 0 and prints nothing leaves an empty
    argv, and the launcher refuses it by name rather than launching an empty command."""
    script = _isolated_core(tmp_path_factory, "skill_path.py", "detach_watcher.sh")
    (script.parents[2] / "tools" / "agent_run.py").write_text(_SILENT_RUNNER)

    result = demo("demo", "some-project", script=script)

    assert result.returncode == 1
    assert "the launch printed no run record" in result.stderr
    assert "unbound variable" not in result.stderr
    assert "Launched." not in result.stdout
    assert demo.launched_argv(wait=_ABSENT_WAIT) == []
