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

from test_skill_intelligence import (
    _MODES,
    _efforts,
    _launch,
    _models,
)
from test_skill_hf import (
    _give_hf_token,
)
from test_skill_shared_helpers_1 import (
    demo,
    run,
)



# --- hf, from the spec's own words (added by development-code-integrity) -------------------------

_HF_ROUTER = "https://router.huggingface.co"


def _settings_of(argv):
    return json.loads(Path(argv[argv.index("--settings") + 1]).read_text())


@pytest.mark.parametrize("mode", _MODES)
def test_an_hf_launch_is_aimed_at_hugging_faces_router(demo, mode):
    # CP-426: "It is pointed at Hugging Face's router."
    _give_hf_token(demo)

    result, argv = _launch(demo, "hf", mode)

    assert result.returncode == 0, result.stderr
    assert _settings_of(argv)["env"]["ANTHROPIC_BASE_URL"] == _HF_ROUTER


@pytest.mark.parametrize("mode", _MODES)
def test_an_hf_skill_with_no_intelligence_folder_takes_the_provider_default(demo, mode):
    # CP-427: no intelligence/ folder and no --model-tier → the provider default, as on claude.
    _give_hf_token(demo)

    result, argv = _launch(demo, "hf", mode)

    assert result.returncode == 0, result.stderr
    assert _models(argv) == []
    assert _efforts(argv, "hf") == []
    assert "Intelligence: none — provider default" in result.stdout
