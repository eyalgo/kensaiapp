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
    _md,
    run,
)



# --- a project's product directory --------------------------------------------------------------


def test_an_absolute_product_path_that_exists_is_granted(run):
    product = run.root / "external-product"
    product.mkdir()
    run.skill("demo", _md())
    run.project("some-project", product_path=str(product))

    run("demo", "some-project")

    argv = run.launched_argv()
    # The pin grants its own root too (pin delivery, unconditional) — the product rides with it.
    assert _granted_dirs(argv) == [str(product), str(run.pin_root)]


def test_a_tilde_product_path_is_expanded_before_it_is_granted(run):
    (run.home / "prod").mkdir()
    run.skill("demo", _md())
    run.project("some-project", product_path="~/prod")

    run("demo", "some-project")

    argv = run.launched_argv()
    assert _granted_dirs(argv) == [str(run.home / "prod"), str(run.pin_root)]


@pytest.mark.parametrize(
    "product_path, card, warning",
    [
        ("products/thing", True, None),
        ("/no/such/product/dir", True, "does not exist"),
        (None, True, "no 'Product path:' line"),
        (None, False, "no project card"),
    ],
)
def test_no_product_grant_is_ever_a_refusal(run, product_path, card, warning):
    # No product `--add-dir` — the pin's own trailing `--add-dir <pin root>` (Task 13) is the only
    # one left, not an empty list.
    run.skill("demo", _md())
    run.project("some-project", product_path=product_path, card=card)

    result = run("demo", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    granted = _granted_dirs(argv)
    assert granted == [str(run.pin_root)]
    if warning:
        assert warning in result.stdout
