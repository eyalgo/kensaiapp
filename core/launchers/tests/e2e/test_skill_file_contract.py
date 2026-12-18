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
    _CORE_DIR,
    _SCRIPT,
    demo,
    run,
)



# --- the file itself -----------------------------------------------------------------------------


def _code_lines():
    return [l for l in _SCRIPT.read_text().splitlines() if not l.lstrip().startswith("#")]


def test_the_launcher_names_no_skill():
    code = "\n".join(_code_lines())
    assert "tobiishi" not in code


def test_the_shared_homes_are_used_never_copied():
    code = "\n".join(_code_lines())
    assert "source \"$DETACH_LIB\"" in code
    assert "nohup python3" not in code
    assert not any("caffeinate" in l for l in _code_lines())
    assert "backgrounded" not in code


def test_no_worktree_and_no_branch_is_ever_created(demo):
    code = "\n".join(_code_lines())
    assert re.search(r"git\s+(worktree|branch|checkout)\b", code) is None

    demo("demo", "some-project")

    assert not (demo.root / ".worktrees").exists()


def test_a_script_with_no_launchers_ancestor_exits_one(tmp_path):
    orphan_dir = tmp_path / "somewhere" / "with" / "no" / "ancestor"
    orphan_dir.mkdir(parents=True)
    orphan = orphan_dir / "launcher.sh"
    shutil.copy(_SCRIPT, orphan)
    orphan.chmod(0o755)

    result = subprocess.run([str(orphan)], cwd=str(tmp_path), capture_output=True, text=True)

    assert result.returncode == 1
    stderr_lines = [l for l in result.stderr.splitlines() if l.strip()]
    assert len(stderr_lines) == 1
    assert "/launchers/" in stderr_lines[0] and str(orphan_dir) in stderr_lines[0]


def test_the_launcher_is_mode_0755_and_opens_with_the_env_bash_shebang():
    assert _SCRIPT.stat().st_mode & 0o777 == 0o755
    with open(_SCRIPT) as fh:
        assert fh.readline().rstrip("\n") == "#!/usr/bin/env bash"


def test_the_structure_map_records_the_launcher_its_suite_and_launcher_md():
    text = (_CORE_DIR / "doctrine" / "setup" / "kensaiapp_structure.md").read_text()
    start = text.index("### Owner-run launcher folder")
    launchers_section = text[start : text.index("\n### ", start + 1)]
    assert "core/launchers/skill/launcher.sh" in launchers_section
    assert "core/launchers/tests/e2e/test_skill.py" in launchers_section

    start = text.index("#### Skills — vendored skill definitions")
    skills_section = text[start : text.index("\n#### ", start + 1)]
    assert "launcher.md" in skills_section
