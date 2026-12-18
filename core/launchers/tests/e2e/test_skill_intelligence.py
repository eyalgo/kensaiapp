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
    _md,
    demo,
    run,
)



# --- a skill's intelligence: its model and its effort (CP-169 … CP-175) --------------------------

_PROVIDERS = ["claude", "codex", "gemini"]
_MODES = ["--dry-run", "real"]
_TIER_MODELS = (
    "gpt-5.6-sol",
    "gpt-5.6-terra",
    "gemini-3.1-pro-high",
    "gemini-3.1-pro-low",
)


def _intelligence(skill_dir, provider, model="claude-m-1", effort=None, text=None):
    """`<skill dir>/intelligence/<provider>.md`, with prose that mentions a label mid-line."""
    folder = skill_dir / "intelligence"
    folder.mkdir(exist_ok=True)
    if text is None:
        lines = [
            f"# demo — {provider} intelligence",
            "",
            "Prose for a reader. A **Model:** written mid-line like this one is never a field.",
            "",
            f"**Model:** {model}",
        ]
        if effort is not None:
            lines.append(f"**Effort:** {effort}")
        text = "\n".join(lines) + "\n"
    (folder / f"{provider}.md").write_text(text)
    return folder / f"{provider}.md"


def _launch(run, provider, mode, skill="demo", project="some-project"):
    """The provider's command: the dry run's printed one, or the real launch's recorded one."""
    args = [skill, project, "--provider", provider]
    if mode == "--dry-run":
        result = run(*args, "--dry-run")
        return result, (_dry_run_argv(result.stdout) if result.returncode == 0 else [])
    result = run(*args)
    reader = {
        "claude": run.launched_argv,
        "codex": run.codex_argv,
        "gemini": run.gemini_argv,
        "hf": run.launched_argv,
        "ollama": run.launched_argv,
    }[provider]
    return result, (reader() if result.returncode == 0 else [])


def _nothing_spawned(run):
    for reader in (run.launched_argv, run.codex_argv, run.gemini_argv):
        assert reader(wait=_ABSENT_WAIT) == []


def _efforts(argv, provider):
    """Every effort level the command carries, in that provider's own form."""
    if provider == "codex":
        return [a.split('"')[1] for a in argv if a.startswith("model_reasoning_effort=")]
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--effort"]


def _models(argv):
    return [argv[i + 1] for i, a in enumerate(argv) if a == "--model"]


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize("provider", _PROVIDERS)
def test_an_intelligence_file_puts_its_model_and_effort_on_the_command(run, provider, mode):
    _intelligence(run.skill("demo", _md()), provider, model="claude-m-1", effort="low")
    run.project("some-project")

    result, argv = _launch(run, provider, mode)

    assert result.returncode == 0, result.stderr
    assert _models(argv) == ["claude-m-1"]
    assert _efforts(argv, provider) == ["low"]


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize("provider", _PROVIDERS)
def test_an_intelligence_file_with_no_effort_puts_no_effort_token(run, provider, mode):
    _intelligence(run.skill("demo", _md()), provider, model="claude-m-1")
    run.project("some-project")

    result, argv = _launch(run, provider, mode)

    assert result.returncode == 0, result.stderr
    assert _models(argv) == ["claude-m-1"]
    assert _efforts(argv, provider) == []


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_no_tier_is_resolved_and_no_agent_file_is_read_for_a_model(run, provider):
    tiered = run.root / ".claude" / "agents" / "tiered.md"
    tiered.write_text("---\nname: tiered\nmodel: opus\n---\n")
    _intelligence(run.skill("demo", _md(agent="tiered")), provider, model="claude-m-1")
    run.project("some-project")

    result = run("demo", "some-project", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _models(_dry_run_argv(result.stdout)) == ["claude-m-1"]
    for tier_model in _TIER_MODELS:
        assert tier_model not in result.stdout


@pytest.mark.parametrize("mode", _MODES)
def test_a_folder_without_the_providers_file_is_refused_naming_the_path(run, mode):
    skill_dir = run.skill("demo", _md())
    _intelligence(skill_dir, "claude")
    run.project("some-project")

    result, _ = _launch(run, "codex", mode)

    assert result.returncode == 1
    assert str(skill_dir / "intelligence" / "codex.md") in result.stderr
    _nothing_spawned(run)


_MALFORMED_INTELLIGENCE = [
    "# no model line\n",
    "**Model:**\n",
    "**Model:** two words\n",
    "**Model:** claude-m-1\n**Effort:** ultra\n",
    "**Model:** claude-m-1\n**Effort:** Low\n",
]


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize("text", _MALFORMED_INTELLIGENCE)
def test_a_malformed_intelligence_file_is_refused_naming_it(run, text, mode):
    path = _intelligence(run.skill("demo", _md()), "claude", text=text)
    run.project("some-project")

    result, _ = _launch(run, "claude", mode)

    assert result.returncode == 1
    assert str(path) in result.stderr
    _nothing_spawned(run)


@pytest.mark.parametrize("mode", _MODES)
@pytest.mark.parametrize("provider", _PROVIDERS)
def test_a_skill_with_no_intelligence_folder_launches_with_no_model_and_no_effort(
    demo, provider, mode
):
    result, argv = _launch(demo, provider, mode)

    assert result.returncode == 0, result.stderr
    assert _models(argv) == []
    assert _efforts(argv, provider) == []
    assert "Intelligence: none — provider default" in result.stdout


@pytest.mark.parametrize("provider", _PROVIDERS)
def test_a_dry_run_names_the_intelligence_file_it_read(run, provider):
    path = _intelligence(run.skill("demo", _md()), provider)
    run.project("some-project")

    result = run("demo", "some-project", "--provider", provider, "--dry-run")

    assert result.returncode == 0, result.stderr
    assert f"Intelligence: {path}" in result.stdout


def test_no_agent_and_no_intelligence_folder_is_a_declaration_defect(run):
    skill_dir = run.skill("demo", _md(agent=None))
    run.project("some-project")

    result = run("demo", "some-project", "--dry-run")

    assert result.returncode == 1
    assert str(skill_dir / "launcher.md") in result.stderr
    assert "no **Agent:** and no intelligence/ folder" in result.stderr
    _nothing_spawned(run)


@pytest.mark.parametrize("declared", [{"model": "opus"}, {"effort": "high"}])
def test_a_model_or_effort_line_in_launcher_md_is_a_declaration_defect(run, declared):
    skill_dir = run.skill("demo", _md(**declared))

    # No project argument: a defect is judged before any argument value, and before a missing one.
    result = run("demo")

    assert result.returncode == 1
    assert str(skill_dir / "launcher.md") in result.stderr
    assert "belongs in intelligence/<provider>.md" in result.stderr
    assert "needs <project>" not in result.stderr
    _nothing_spawned(run)


def test_the_header_names_the_intelligence_file_and_no_model_or_effort_field():
    header = "\n".join(l for l in _SCRIPT.read_text().splitlines() if l.startswith("#"))
    assert "intelligence/<provider>.md" in header
    assert not re.search(r"^#\s+\*\*(Model|Effort):\*\*", header, re.MULTILINE)


def _tracked_launcher_mds():
    tracked = subprocess.run(
        ["git", "ls-files", "--", "skills", ".claude/skills"],
        cwd=_REPO, capture_output=True, text=True, check=True,
    ).stdout.split()
    return [_REPO / name for name in tracked if name.endswith("/launcher.md")]


def test_no_shipped_launcher_md_carries_a_model_or_effort_line():
    declarations = _tracked_launcher_mds()
    assert len(declarations) >= 20, declarations
    carrying = [
        str(md.relative_to(_REPO))
        for md in declarations
        if re.search(r"^\*\*(Model|Effort):\*\*", md.read_text(), re.MULTILINE)
    ]
    assert carrying == []


def test_no_shipped_launcher_md_says_an_agent_pins_its_model():
    stale = ("pins its model", "pins the model", "no Model line")
    said = [
        str(md.relative_to(_REPO))
        for md in _tracked_launcher_mds()
        if any(phrase in md.read_text() for phrase in stale)
    ]
    assert said == []
