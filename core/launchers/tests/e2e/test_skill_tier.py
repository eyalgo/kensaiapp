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
    _isolated_core,
    _md,
    demo,
    run,
)
from test_skill_intelligence import (
    _MODES,
    _efforts,
    _intelligence,
    _launch,
    _models,
    _nothing_spawned,
)



# --- a caller-named tier (CP-190 … CP-192) --------------------------------------------------------
#     change 2026-09-30_runs-record-provider-model-effort-and-source

_TIER_VOCABULARY = ("fable", "opus", "sonnet", "haiku")
_CP_192 = "its model and effort come from its intelligence file, not from a tier"


def _stderr_lines(result):
    return [line for line in result.stderr.splitlines() if line.strip()]


@pytest.mark.parametrize("mode", _MODES)
def test_bogus_tier_is_refused_naming_the_four_tiers(demo, mode):
    cli = ["demo", "some-project", "--provider", "codex", "--model-tier", "bogus"]

    result = demo(*cli, *(["--dry-run"] if mode == "--dry-run" else []))

    assert result.returncode != 0
    lines = _stderr_lines(result)
    assert len(lines) == 1, result.stderr
    assert "bogus" in lines[0]
    for tier in _TIER_VOCABULARY:
        assert tier in lines[0]
    _nothing_spawned(demo)
    assert demo.watcher_argv(wait=_ABSENT_WAIT) == []


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize(
    "files", [("codex",), ("claude",)], ids=["providers-file", "other-file-only"]
)
def test_tier_on_a_skill_with_an_intelligence_folder_is_refused(run, mode, files):
    """CP-192 holds whenever the folder exists — including a folder with no file for the selected
    provider, which without a tier would be refused as the missing file instead."""
    skill_dir = run.skill("demo", _md())
    for provider in files:
        _intelligence(skill_dir, provider, model="claude-m-1", effort="low")
    run.project("some-project")
    cli = ["demo", "some-project", "--provider", "codex", "--model-tier", "sonnet"]

    result = run(*cli, *(["--dry-run"] if mode == "--dry-run" else []))

    assert result.returncode != 0
    lines = _stderr_lines(result)
    assert len(lines) == 1, result.stderr
    assert _CP_192 in lines[0]
    assert str(skill_dir / "intelligence" / "codex.md") not in result.stderr
    _nothing_spawned(run)


def test_tier_on_a_skill_with_a_malformed_intelligence_file_is_refused_as_cp_192(run):
    skill_dir = run.skill("demo", _md())
    path = _intelligence(skill_dir, "codex", text="**Model:** two words\n")
    run.project("some-project")

    result = run("demo", "some-project", "--provider", "codex", "--model-tier", "sonnet")

    assert result.returncode != 0
    assert _CP_192 in result.stderr
    assert str(path) not in result.stderr
    _nothing_spawned(run)


def test_bogus_tier_on_an_intelligence_skill_gets_the_vocabulary_line(run):
    _intelligence(run.skill("demo", _md()), "codex", model="claude-m-1")
    run.project("some-project")

    result = run("demo", "some-project", "--provider", "codex", "--model-tier", "bogus")

    assert result.returncode != 0
    assert _CP_192 not in result.stderr
    for tier in _TIER_VOCABULARY:
        assert tier in result.stderr
    _nothing_spawned(run)


def test_model_tier_without_a_value_is_refused(demo):
    result = demo("demo", "some-project", "--model-tier")

    assert result.returncode != 0
    assert "--model-tier" in result.stderr
    _nothing_spawned(demo)


def test_model_tier_may_sit_anywhere_after_the_skill(demo):
    result = demo(
        "demo", "--model-tier", "sonnet", "some-project", "--provider", "codex", "--dry-run"
    )

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert _models(argv) == ["gpt-5.6-terra"]
    assert _efforts(argv, "codex") == ["medium"]


@pytest.mark.parametrize(
    "provider, model, effort",
    [("claude", "sonnet", []), ("codex", "gpt-5.6-terra", ["medium"]),
     ("gemini", "gemini-3.8-flash-medium", ["medium"])],
)
def test_a_tier_reaches_the_real_launch_on_every_provider(demo, provider, model, effort):
    """The tier path hands the runner the tier, on all three branches — the real launch, not only
    the dry run, goes at model_assignment.py's answer."""
    result, argv = _launch(demo, provider, "real")
    assert result.returncode == 0, result.stderr
    assert _models(argv) == []  # without the tier, the provider default
    for name in ("claude_argv.log", "codex_argv.log", "gemini_argv.log"):
        (demo.root / name).unlink(missing_ok=True)

    result = demo("demo", "some-project", "--provider", provider, "--model-tier", "sonnet")

    assert result.returncode == 0, result.stderr
    readers = {"claude": demo.launched_argv, "codex": demo.codex_argv, "gemini": demo.gemini_argv}
    reader = readers[provider]
    argv = reader()
    assert _models(argv) == [model]
    assert _efforts(argv, provider) == effort


def test_a_bogus_tier_is_judged_before_the_skill_resolves(run):
    """The refusal order is provider → tier vocabulary → skill resolution → CP-192
    (tl_instruction Task 2): a bogus tier on a skill that does not exist gets the vocabulary
    line."""
    run.project("some-project")

    result = run("no-such-skill", "some-project", "--provider", "codex", "--model-tier", "bogus")

    assert result.returncode != 0
    lines = _stderr_lines(result)
    assert len(lines) == 1, result.stderr
    for tier in _TIER_VOCABULARY:
        assert tier in lines[0]
    assert "no-such-skill" not in lines[0]
    _nothing_spawned(run)


def test_an_absent_intelligence_resolver_is_refused_naming_it(demo, tmp_path_factory):
    """tl_instruction Task 3: with run_intelligence.py absent the launcher dies naming it, as it
    did for intelligence.py — a run is never launched at a model nothing resolved."""
    script = _isolated_core(tmp_path_factory, "skill_path.py", "detach_watcher.sh")
    (script.parents[2] / "tools" / "run_intelligence.py").unlink()

    result = demo("demo", "some-project", script=script)

    assert result.returncode == 1, result.stdout
    assert "no intelligence resolver at" in result.stderr
    assert "run_intelligence.py" in result.stderr


def test_a_launch_records_its_run_and_watcher_for_the_engine_that_named_a_file(demo):
    identity = demo.root / "launch.identity.json"
    demo.env["DETACHED_RUN_IDENTITY_FILE"] = str(identity)

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert_launch_recorded_its_identity(result.stdout, identity)


def test_a_launch_no_engine_started_leaves_a_run_record_the_board_reads(demo):
    logs = demo.root / "system" / "logs"
    demo.env.pop("DETACHED_RUN_IDENTITY_FILE", None)

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    identity = logs / "skill-demo@some-project.identity.json"
    assert_launch_recorded_its_identity(result.stdout, identity)
    record = json.loads((logs / "skill-demo@some-project.run.json").read_text())
    assert (record["skill"], record["project"], record["identity"]) == (
        "demo", "some-project", str(identity))
    assert datetime.fromisoformat(record["started_at"]).tzinfo is not None


def test_a_launch_an_engine_started_leaves_no_run_record(demo):
    demo.env["DETACHED_RUN_IDENTITY_FILE"] = str(demo.root / "launch.identity.json")

    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert list((demo.root / "system" / "logs").glob("skill-*")) == []
