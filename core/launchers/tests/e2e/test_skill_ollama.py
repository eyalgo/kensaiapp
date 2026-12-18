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
    _REPO,
    _SCRIPT,
    _dry_run_argv,
    _group_agent,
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
from test_skill_declarations import (
    _field,
    _named_actors,
)
from test_skill_hf_contract import (
    _settings_of,
)
from test_skill_phase_ledger import (
    _without_run_identity,
)



# --- ollama: the Claude run, aimed at the local Ollama server (CP-499 … CP-502) -----------------

_OLLAMA_SONNET = "qwen3-coder:30b"
_OLLAMA_FABLE = "qwen3.8:27b"
_NO_SERVER = "provider 'ollama' needs an Ollama server answering at {address}"


def _point_at(run, server):
    """Aim the run at an answering stub server; a case that skips this keeps the guard's
    address, where nothing listens."""
    run.env["KENSAIAPP_OLLAMA_URL"] = server.address


@pytest.mark.parametrize("channel", ["flag", "variable", "provider-file"])
def test_ollama_is_accepted_by_flag_variable_and_provider_file(demo, ollama_server, channel):
    _point_at(demo, ollama_server)
    args, script = [], _SCRIPT
    if channel == "flag":
        args = ["--provider", "ollama"]
    elif channel == "variable":
        demo.env["KENSAIAPP_AGENT_PROVIDER"] = "ollama"
    else:
        script = _instance_provider_file(demo, _skill_entry("ollama"))

    result = demo("demo", "some-project", *args, "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert "Provider:  ollama" in result.stdout


def test_ollama_dry_run_is_a_claude_turn_with_the_pin_delivery(demo, ollama_server):
    _point_at(demo, ollama_server)

    result = demo("demo", "some-project", "--provider", "ollama", "--dry-run")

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


def test_ollama_dry_run_prints_exactly_the_command_a_real_launch_spawns(demo, ollama_server):
    _point_at(demo, ollama_server)
    dry = demo("demo", "some-project", "--provider", "ollama", "--dry-run")
    assert dry.returncode == 0, dry.stderr
    printed = _dry_run_argv(dry.stdout)
    assert demo.launched_argv(wait=_ABSENT_WAIT) == []

    real = demo("demo", "some-project", "--provider", "ollama")
    assert real.returncode == 0, real.stderr

    assert printed[0] == "claude"
    assert _without_run_identity(printed[1:]) == _without_run_identity(demo.launched_argv())


def test_an_ollama_launch_carries_the_product_dir_and_the_telemetry_settings(
    run, tmp_path, ollama_server
):
    product = run.root / "external-product"
    product.mkdir()
    run.skill("demo", _md())
    run.project("some-project", product_path=str(product))
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    _point_at(run, ollama_server)

    result = run("demo", "some-project", "--provider", "ollama")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert _granted_dirs(argv) == [str(product), str(run.pin_root)]
    assert argv.count("--settings") == 1
    merged = json.loads(Path(argv[argv.index("--settings") + 1]).read_text())
    assert merged["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://127.0.0.1:9/v1"


@pytest.mark.parametrize(
    "tier, model", [("sonnet", _OLLAMA_SONNET), ("fable", _OLLAMA_FABLE)]
)
def test_an_ollama_tier_puts_the_local_model_on_the_command(demo, ollama_server, tier, model):
    _point_at(demo, ollama_server)

    result = demo("demo", "some-project", "--provider", "ollama", "--model-tier", tier)

    assert result.returncode == 0, result.stderr
    assert _models(demo.launched_argv()) == [model]


@pytest.mark.parametrize("mode", _MODES)
def test_a_folder_without_ollama_md_is_refused_naming_the_path(run, ollama_server, mode):
    skill_dir = run.skill("demo", _md())
    _intelligence(skill_dir, "claude")
    run.project("some-project")
    _point_at(run, ollama_server)
    flags = ["--dry-run"] if mode == "--dry-run" else []

    result = run("demo", "some-project", "--provider", "ollama", *flags)

    assert result.returncode != 0
    assert "intelligence/ollama.md" in result.stderr
    _nothing_spawned(run)


@pytest.mark.parametrize("mode", _MODES)
def test_an_ollama_skill_with_no_intelligence_folder_takes_the_provider_default(
    demo, ollama_server, mode
):
    _point_at(demo, ollama_server)

    result, argv = _launch(demo, "ollama", mode)

    assert result.returncode == 0, result.stderr
    assert _models(argv) == []
    assert _efforts(argv, "ollama") == []
    assert "Intelligence: none — provider default" in result.stdout


@pytest.mark.parametrize("mode", _MODES)
def test_ollama_with_no_server_is_refused_before_anything_spawns(demo, mode):
    flags = ["--dry-run"] if mode == "--dry-run" else []

    result = demo("demo", "some-project", "--provider", "ollama", *flags)

    assert result.returncode != 0
    assert _NO_SERVER.format(address=demo.env["KENSAIAPP_OLLAMA_URL"]) in result.stderr
    _nothing_spawned(demo)
    assert demo.watcher_argv(wait=_ABSENT_WAIT) == []


@pytest.mark.parametrize("mode", _MODES)
def test_an_ollama_launch_is_aimed_at_the_local_server(demo, ollama_server, mode):
    _point_at(demo, ollama_server)

    result, argv = _launch(demo, "ollama", mode)

    assert result.returncode == 0, result.stderr
    env = _settings_of(argv)["env"]
    assert env["ANTHROPIC_BASE_URL"] == ollama_server.address
    assert env["ANTHROPIC_AUTH_TOKEN"] == "ollama"


def test_an_ollama_run_is_watched_naming_provider_ollama(demo, ollama_server):
    _point_at(demo, ollama_server)

    result = demo("demo", "some-project", "--provider", "ollama")

    assert result.returncode == 0, result.stderr
    watcher = demo.watcher_argv()
    assert watcher[watcher.index("--provider") + 1] == "ollama"


_FIRST_WHAT_LEFT_DIR = _REPO / "skills" / "cpo" / ".claude" / "skills" / "first-what-left"
_FIRST_WHAT_LEFT_PROMPT = "invoke the first-what-left skill for the some-project project."
_FIRST_WHAT_LEFT_FILES = {
    "SKILL.md",
    "launcher.md",
    "prompts/thin.md",
    "intelligence/claude.md",
    "intelligence/codex.md",
    "intelligence/gemini.md",
    "intelligence/ollama.md",
}
_FIRST_WHAT_LEFT_ANCHORS = (
    "project.md",
    "nominal",
    "docs/what_left.md",
    "finish_line.md",
    "finish_line_open_issues.md",
    "docs/PRD.md",
)


def test_the_shipped_first_what_left_declaration_launches_under_cpo(run):
    shutil.copy(_group_agent("cpo"), run.root / ".claude" / "agents" / "cpo.md")
    run.skill("first-what-left", (_FIRST_WHAT_LEFT_DIR / "launcher.md").read_text(), group="cpo")
    run.project("some-project")

    result = run("first-what-left", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv[argv.index("--agent") + 1] == "cpo"
    assert _prompt_of(argv) == _FIRST_WHAT_LEFT_PROMPT
    assert "--model" not in argv


def test_the_shipped_first_what_left_declaration_takes_the_project_and_no_reporter_or_reads():
    declaration = (_FIRST_WHAT_LEFT_DIR / "launcher.md").read_text()

    assert _field(declaration, "Arguments") == "<project>"
    assert _field(declaration, "Reporter") is None
    assert _field(declaration, "Reads") is None


def test_the_first_what_left_directory_holds_exactly_the_planned_files():
    shipped = (p for p in _FIRST_WHAT_LEFT_DIR.rglob("*") if p.is_file())
    files = {p.relative_to(_FIRST_WHAT_LEFT_DIR).as_posix() for p in shipped}

    assert files == _FIRST_WHAT_LEFT_FILES
    assert not list(_FIRST_WHAT_LEFT_DIR.rglob("*.py"))
    assert not [p for p in _FIRST_WHAT_LEFT_DIR.rglob("*") if p.is_file() and os.access(p, os.X_OK)]
    assert not (_FIRST_WHAT_LEFT_DIR / "evals").exists()


def _first_what_left_frontmatter():
    text = (_FIRST_WHAT_LEFT_DIR / "SKILL.md").read_text()
    return text.split("---\n")[1]


def test_the_first_what_left_skill_md_frontmatter_is_well_formed():
    frontmatter = _first_what_left_frontmatter()

    assert re.search(r"^name: first-what-left$", frontmatter, re.M)
    description = re.search(r"^description: (.*)$", frontmatter, re.M).group(1)
    assert ": " not in description
    assert re.search(r'^  version: "\d+\.\d+\.\d+"$', frontmatter, re.M)


def test_the_first_what_left_skill_md_names_the_list_file_and_one_actor():
    skill_md = _FIRST_WHAT_LEFT_DIR / "SKILL.md"

    assert "docs/what_left.md" in skill_md.read_text()
    assert "--actor cpo" in skill_md.read_text()
    assert "--skill first-what-left" in skill_md.read_text()
    assert _named_actors(skill_md) == {"cpo"}


def test_the_first_what_left_checks_list_holds_the_six_anchors_in_order():
    text = (_FIRST_WHAT_LEFT_DIR / "SKILL.md").read_text()
    section = re.search(r"^## The checks, in order\n(.*?)(?=^## |\Z)", text, re.M | re.S).group(1)
    items = re.findall(r"^\d+\. (.*?)(?=^\d+\. |\Z)", section, re.M | re.S)

    opening = [re.match(r"`([^`]+)`", item.lstrip()).group(1) for item in items[:6]]

    assert len(items) >= len(_FIRST_WHAT_LEFT_ANCHORS)
    assert tuple(opening) == _FIRST_WHAT_LEFT_ANCHORS
