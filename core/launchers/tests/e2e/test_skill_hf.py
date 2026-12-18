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
    _SCRIPT,
    _dry_run_argv,
    _instance_provider_file,
    _md,
    _skill_entry,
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
from test_skill_phase_ledger import (
    _without_run_identity,
)



# --- hf: the Claude run, aimed at Hugging Face's router (CP-424 … CP-432) ------------------------

_HF_SENTINEL = "hf_SKILL_sentinel_do_not_leak"
_HF_SONNET = "MiniMaxAI/MiniMax-M3:novita"
_SKILL_USAGE = (
    "usage: <CORE>/launchers/skill/launcher.sh <skill> [<argument>...] "
    "[--provider claude|codex|gemini|hf|ollama] [--model-tier fable|opus|sonnet|haiku] "
    "[--dry-run] [--keep-awake]"
)


def _give_hf_token(run, value=_HF_SENTINEL):
    (run.home / ".env").write_text(f"HF_TOKEN={value}\n")


@pytest.mark.parametrize("channel", ["flag", "variable", "provider-file"])
def test_hf_is_accepted_by_flag_variable_and_provider_file(demo, channel):
    _give_hf_token(demo)
    args, script = [], _SCRIPT
    if channel == "flag":
        args = ["--provider", "hf"]
    elif channel == "variable":
        demo.env["KENSAIAPP_AGENT_PROVIDER"] = "hf"
    else:
        script = _instance_provider_file(demo, _skill_entry("hf"))

    result = demo("demo", "some-project", *args, "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert "Provider:  hf" in result.stdout


def test_hf_dry_run_is_a_claude_turn_with_the_pin_delivery(demo):
    _give_hf_token(demo)

    result = demo("demo", "some-project", "--provider", "hf", "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert argv[:4] == ["claude", "--print", "--output-format", "stream-json"]
    assert "--session-id" in argv
    assert argv[argv.index("--setting-sources") + 1] == "user"
    assert "--plugin-dir" in argv
    assert _granted_dirs(argv) == [str(demo.pin_root)]
    assert argv[argv.index("--agent") + 1] == "pm"
    assert "invoke the demo skill for the some-project project." in argv[-1]
    assert "Execute this fixed task:" not in argv[-1]


def test_hf_dry_run_prints_exactly_the_command_a_real_launch_spawns(demo):
    _give_hf_token(demo)
    dry = demo("demo", "some-project", "--provider", "hf", "--dry-run")
    assert dry.returncode == 0, dry.stderr
    printed = _dry_run_argv(dry.stdout)
    assert demo.launched_argv(wait=_ABSENT_WAIT) == []

    real = demo("demo", "some-project", "--provider", "hf")
    assert real.returncode == 0, real.stderr

    assert printed[0] == "claude"
    assert _without_run_identity(printed[1:]) == _without_run_identity(demo.launched_argv())


def test_an_hf_launch_carries_the_product_dir_and_the_telemetry_settings(run, tmp_path):
    product = run.root / "external-product"
    product.mkdir()
    run.skill("demo", _md())
    run.project("some-project", product_path=str(product))
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    _give_hf_token(run)

    result = run("demo", "some-project", "--provider", "hf")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert _granted_dirs(argv) == [str(product), str(run.pin_root)]
    assert argv.count("--settings") == 1
    merged = json.loads(Path(argv[argv.index("--settings") + 1]).read_text())
    assert merged["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://127.0.0.1:9/v1"


def test_an_hf_tier_puts_hfs_model_on_the_command(demo):
    _give_hf_token(demo)

    result = demo("demo", "some-project", "--provider", "hf", "--model-tier", "sonnet")

    assert result.returncode == 0, result.stderr
    assert _models(demo.launched_argv()) == [_HF_SONNET]


@pytest.mark.parametrize("mode", _MODES)
def test_the_fable_tier_is_refused_on_hf_before_anything_spawns(demo, mode):
    _give_hf_token(demo)
    flags = ["--dry-run"] if mode == "--dry-run" else []

    result = demo("demo", "some-project", "--provider", "hf", "--model-tier", "fable", *flags)

    assert result.returncode != 0
    assert "provider 'hf' has no model for tier 'fable'" in result.stderr
    _nothing_spawned(demo)


@pytest.mark.parametrize("mode", _MODES)
def test_an_hf_intelligence_file_puts_its_model_and_effort_on_the_command(run, mode):
    skill_dir = run.skill("demo", _md())
    hf_file = _intelligence(skill_dir, "hf", model="open/model-1", effort="low")
    run.project("some-project")
    _give_hf_token(run)

    result, argv = _launch(run, "hf", mode)

    assert result.returncode == 0, result.stderr
    assert _models(argv) == ["open/model-1"]
    assert _efforts(argv, "hf") == ["low"]
    if mode == "--dry-run":
        assert f"Intelligence: {hf_file}" in result.stdout


@pytest.mark.parametrize("mode", _MODES)
def test_a_folder_without_hf_md_is_refused_naming_the_path(run, mode):
    skill_dir = run.skill("demo", _md())
    _intelligence(skill_dir, "claude")
    run.project("some-project")
    _give_hf_token(run)
    flags = ["--dry-run"] if mode == "--dry-run" else []

    result = run("demo", "some-project", "--provider", "hf", *flags)

    assert result.returncode != 0
    assert "intelligence/hf.md" in result.stderr
    _nothing_spawned(run)


@pytest.mark.parametrize("token", [None, ""], ids=["no-env-file", "empty-token"])
@pytest.mark.parametrize("mode", _MODES)
def test_hf_with_no_token_is_refused_before_anything_spawns(demo, mode, token):
    if token is not None:
        _give_hf_token(demo, token)
    flags = ["--dry-run"] if mode == "--dry-run" else []

    result = demo("demo", "some-project", "--provider", "hf", *flags)

    assert result.returncode != 0
    assert "HF_TOKEN" in result.stderr
    _nothing_spawned(demo)
    assert demo.watcher_argv(wait=_ABSENT_WAIT) == []


def test_the_hf_token_leaks_nowhere(demo):
    _give_hf_token(demo)

    dry = demo("demo", "some-project", "--provider", "hf", "--dry-run")
    real = demo("demo", "some-project", "--provider", "hf")

    assert dry.returncode == 0 and real.returncode == 0, (dry.stderr, real.stderr)
    spoken = [dry.stdout, dry.stderr, real.stdout, real.stderr]
    spoken += demo.launched_argv() + demo.watcher_argv()
    assert not any(_HF_SENTINEL in text for text in spoken)
    kept_secret = demo.home / ".env"
    leaked = [
        str(path)
        for path in demo.root.rglob("*")
        if path.is_file() and path != kept_secret
        and _HF_SENTINEL.encode() in path.read_bytes()
    ]
    assert leaked == []


def test_an_hf_run_is_watched_naming_provider_hf(demo):
    _give_hf_token(demo)

    result = demo("demo", "some-project", "--provider", "hf")

    assert result.returncode == 0, result.stderr
    watcher = demo.watcher_argv()
    assert watcher[watcher.index("--provider") + 1] == "hf"


def test_an_unknown_provider_is_refused_naming_the_five(demo):
    result = demo("demo", "some-project", "--provider", "other")

    assert result.returncode != 0
    assert (
        "unknown provider 'other' — available providers: claude, codex, gemini, hf, ollama. "
        + _SKILL_USAGE
    ) in result.stderr
    _nothing_spawned(demo)


def test_a_provider_flag_with_no_value_is_refused_naming_the_five(demo):
    result = demo("demo", "some-project", "--provider")

    assert result.returncode != 0
    assert f"--provider needs claude, codex, gemini, hf or ollama. {_SKILL_USAGE}" in result.stderr


def test_the_usage_line_names_hf_and_ollama(run):
    result = run()

    assert result.returncode != 0
    assert _SKILL_USAGE in result.stderr


def test_the_header_usage_names_hf_and_ollama():
    header = {line.lstrip("#").strip() for line in _SCRIPT.read_text().splitlines()
              if line.startswith("#")}

    assert _SKILL_USAGE.removeprefix("usage: ") in header
    assert (
        "--keep-awake  keep the Mac awake for the observed run's duration, whatever the provider"
    ) in header
    assert (
        "--provider    claude, codex, gemini, hf or ollama; else KENSAIAPP_AGENT_PROVIDER, else the"
    ) in header
    assert (
        "`launchers.skill` entry of .providers.toml at the instance root, else a"
    ) in header
    assert (
        "refusal — there is no default. An hf run is the Claude run, aimed at Hugging"
    ) in header
    assert "Face's router, and it is refused unless ~/.env holds a non-empty HF_TOKEN." in header
    assert (
        "An ollama run is the Claude run, aimed at the local Ollama server, and it is"
    ) in header
    assert "refused unless that server answers" in header
