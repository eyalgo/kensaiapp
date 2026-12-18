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
    _md,
    demo,
    run,
)
from test_skill_intelligence import (
    _intelligence,
)
from test_skill_phase_ledger import (
    _without_run_identity,
)



# --- a launch ----------------------------------------------------------------------------------


def test_a_launch_reports_the_skill_its_argument_and_the_two_watch_lines(demo):
    result = demo("demo", "some-project")

    assert result.returncode == 0, result.stderr
    assert "Skill:     demo" in result.stdout
    assert "Argument:  <project> some-project" in result.stdout
    assert "claude agents" not in result.stdout
    run_log = re.search(r"^Launched\. Run log: (.+\.jsonl)$", result.stdout, re.MULTILINE)
    assert run_log, result.stdout
    assert Path(run_log.group(1)).parent == demo.root / "system" / "logs"
    session = re.search(r"Session:  (\S+)   \(once the run has ended, claude --resume \1 opens it\)", result.stdout)
    assert session, result.stdout


def test_the_flags_may_sit_anywhere_after_the_skill(demo):
    result = demo("demo", "--dry-run", "some-project")

    assert result.returncode == 0, result.stderr
    assert "DRY RUN — would launch:" in result.stdout
    assert demo.launched_argv(wait=_ABSENT_WAIT) == []


def test_claude_dry_run_prints_the_pin_line_and_carries_the_delivery(demo):
    # The launcher enters the pin (Task 12), and the Claude argv comes from the adapter, carrying
    # the pin delivery (Task 13).
    result = demo("demo", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert re.search(r"^Pin: .+\(inherited\)$", result.stdout, re.MULTILINE)
    argv = _dry_run_argv(result.stdout)
    assert argv[argv.index("--setting-sources") + 1] == "user"
    assert "--plugin-dir" in argv
    assert _granted_dirs(argv) == [str(demo.pin_root)]


def test_dry_run_prints_exactly_the_command_a_real_launch_spawns(demo):
    dry = demo("demo", "some-project", "--dry-run")
    assert dry.returncode == 0, dry.stderr
    printed = _dry_run_argv(dry.stdout)
    assert demo.launched_argv(wait=_ABSENT_WAIT) == []
    assert demo.watcher_argv(wait=_ABSENT_WAIT) == []

    real = demo("demo", "some-project")
    assert real.returncode == 0, real.stderr

    assert printed[0] == "claude"
    assert _without_run_identity(printed[1:]) == _without_run_identity(demo.launched_argv())


def test_codex_dry_run_bootstraps_the_agent_and_names_no_model(demo):
    result = demo(
        "demo", "some-project", "--provider", "codex", "--dry-run"
    )

    assert result.returncode == 0, result.stderr
    assert "Provider:  codex" in result.stdout
    argv = _dry_run_argv(result.stdout)
    assert argv[0] == "codex-skill"
    assert "--model" not in argv
    assert not [token for token in argv if token.startswith("model_reasoning_effort")]
    prompt = argv[-1]
    assert f"{demo.root}/.claude/agents/pm.md" in prompt
    assert argv[argv.index("--skill-path") + 1] == f"{demo.root}/.claude/skills/demo/SKILL.md"
    assert "invoke the demo skill for the some-project project." in prompt
    assert demo.codex_argv(wait=_ABSENT_WAIT) == []


def test_gemini_dry_run_names_no_model_and_no_effort_without_an_intelligence_folder(demo):
    result = demo("demo", "some-project", "--provider", "gemini", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "Provider:  gemini" in result.stdout
    argv = _dry_run_argv(result.stdout)
    assert argv[0] == "agy"
    assert "--mode" in argv and argv[argv.index("--mode") + 1] == "accept-edits"
    assert "--model" not in argv
    assert "--effort" not in argv
    assert argv[argv.index("--output-format") + 1] == "stream-json"
    assert argv[argv.index("--add-dir") + 1] == f"{demo.root}/.claude/skills/demo"
    prompt = argv[-1]
    assert argv[-2] == "-p"
    assert f"{demo.root}/.claude/agents/pm.md" in prompt
    # Native skill loading: SKILL.md is not instructed to be read as text in the prompt
    assert f"{demo.root}/.claude/skills/demo/SKILL.md" not in prompt
    assert "invoke the demo skill for the some-project project." in prompt
    assert "`--surface Gemini`" in prompt


def test_codex_prompt_names_the_pinned_agent_file(run):
    # `developer` is a real shipped host agent, held only by the session pin's own group
    # `skills/developer/.claude/agents/` — never written into this test's own instance (unlike
    # `pm`, which the
    # `run` fixture always writes at `tmp_path/.claude/agents/pm.md`). Task 14: the Codex prompt's
    # agent path is resolved through `pin.py agent-file`, not a hardcoded instance path, so it
    # names the pin's copy.
    run.skill("demo", _md(agent="developer"))
    run.project("some-project")

    result = run("demo", "some-project", "--provider", "codex", "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    prompt = argv[-1]
    pinned_agent_file = (
        run.core_dir.parent / "skills" / "developer" / ".claude" / "agents" / "developer.md"
    )
    assert f"read and follow the agent instructions in: {pinned_agent_file}" in prompt
    assert str(run.root / ".claude" / "agents") not in prompt


def test_codex_launches_detached_through_agent_run_and_writes_jsonl(demo):
    result = demo("demo", "some-project", "--provider", "codex")

    assert result.returncode == 0, result.stderr
    argv = demo.codex_argv()
    assert argv[0] == "app-server"
    assert "--model" not in argv
    assert not [token for token in argv if token.startswith("model_reasoning_effort")]
    assert "--skill-path" in argv
    prompt = argv[-1]
    assert "as the pm agent" in prompt
    assert "Execute this fixed task:" in prompt
    assert "invoke the demo skill for the some-project project." in prompt
    match = re.search(r"Launched\. Run log: (.+)", result.stdout)
    assert match, result.stdout
    log_path = Path(match.group(1))
    # The stub runs detached, so it writes after the launcher returns. This waits for that write —
    # it does not time it — so the deadline is generous: a loaded machine delays it, and only a
    # stub that never writes should fail here.
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if log_path.exists() and "turn.completed" in log_path.read_text():
            break
        time.sleep(0.02)
    else:
        raise AssertionError("Codex stub did not write its terminal JSON event")


def test_codex_declaration_with_no_agent_bootstraps_the_skill_on_its_intelligence(run):
    _intelligence(run.skill("demo", _md(agent=None)), "codex")
    run.project("some-project")

    result = run(
        "demo", "some-project", "--provider", "codex", "--dry-run"
    )

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert argv[argv.index("--model") + 1] == "claude-m-1"
    # Under the pin every `<CORE>`-derived path is the pin's own, this one included (Task 12).
    assert f"Kensaiapp core resolution: `<CORE>` = `{run.core_dir}`." in argv[-1]
    assert "/.claude/agents/" not in argv[-1]
    assert argv[argv.index("--skill-path") + 1] == f"{run.root}/.claude/skills/demo/SKILL.md"


@pytest.mark.parametrize(
    "cli, expected",
    [
        (
            ("--provider", "other"),
            "unknown provider 'other' — available providers: claude, codex, gemini, hf, ollama.",
        ),
        (("--provider",), "--provider needs claude, codex, gemini, hf or ollama."),
    ],
)
def test_codex_provider_refuses_unsupported_or_malformed_calls(demo, cli, expected):
    result = demo("demo", "some-project", *cli)

    assert result.returncode != 0
    assert expected in result.stderr
    assert demo.launched_argv(wait=_ABSENT_WAIT) == []
    assert demo.codex_argv(wait=_ABSENT_WAIT) == []


def test_codex_keep_awake_is_bound_to_the_process_observer(demo):
    demo.hold_watcher_until_kept_awake()

    result = demo("demo", "some-project", "--provider", "codex", "--keep-awake")

    assert result.returncode == 0, result.stderr
    assert "Completion watch:" in result.stdout
    argv = demo.caffeinate_argv()
    assert argv == ["-i", "-s"]


def _chain_hook_that_signals(root):
    """A chain hook that hands its outcome through a named pipe, and the reader that waits for it.

    The watcher is detached and polls the run every few seconds, so when its hook fires is the
    machine's to decide; under a loaded `-n 32` run a fixed wait ran out first. Opening the pipe
    blocks until the hook writes, so the case waits for the hook itself — no clock. Every exit
    `watch_process.py` takes (completed, stopped, failed, timeout) runs the hook."""
    pipe = root / "hook-outcome"
    os.mkfifo(pipe)
    hook = root / "hook.sh"
    hook.write_text(
        "#!/usr/bin/env bash\n"
        f"printf '%s' \"$1\" > {shlex.quote(str(pipe))}\n"
    )
    hook.chmod(0o755)

    def _outcome():
        with open(pipe) as reader:
            return reader.read()

    return hook, _outcome


def test_codex_completion_observer_runs_the_chain_hook_without_a_notifier(demo):
    hook, hook_outcome = _chain_hook_that_signals(demo.root)
    demo.env["DETACH_WATCHER_ON_COMPLETE"] = str(hook)
    demo.env["LAUNCH_SKILL_NOTIFIER"] = str(demo.root / "missing-notifier")
    demo.env.pop("LAUNCH_SKILL_WATCHER")

    result = demo("demo", "some-project", "--provider", "codex")

    assert result.returncode == 0, result.stderr
    assert hook_outcome() == "completed"


def test_provider_can_be_selected_by_environment(demo):
    demo.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"

    result = demo("demo", "some-project", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _dry_run_argv(result.stdout)[0] == "codex-skill"


def test_a_declaration_with_no_agent_passes_its_intelligence_model_and_no_agent(run):
    _intelligence(run.skill("demo", _md(agent=None)), "claude", model="claude-opus-5-5")
    run.project("some-project")

    result = run("demo", "some-project")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv[argv.index("--model") + 1] == "claude-opus-5-5"
    assert "--agent" not in argv


def test_a_declaration_with_no_arguments_takes_none(run):
    run.skill("demo", _md(arguments=None, prompt="invoke the demo skill."))

    ok = run("demo")
    assert ok.returncode == 0, ok.stderr
    assert run.launched_prompt() == "invoke the demo skill."

    extra = run("demo", "anything")
    assert extra.returncode != 0
    assert "unexpected argument: anything" in extra.stderr


@pytest.mark.parametrize(
    "cli, expected",
    [
        (("some-project",), "invoke demo for some-project."),
        (("some-project", "k1"), "invoke demo for some-project at unit k1."),
    ],
)
def test_an_optional_segment_is_kept_only_when_its_argument_is_given(run, cli, expected):
    run.skill(
        "demo",
        _md(arguments="<project> [<unit-key>]", prompt="invoke demo for {project}[ at unit {unit-key}]."),
    )
    run.project("some-project")

    result = run("demo", *cli)

    assert result.returncode == 0, result.stderr
    assert run.launched_prompt() == expected


def test_a_value_is_never_scanned_for_a_placeholder(run):
    run.skill("demo", _md(arguments="<slug> <other>", prompt="a {slug} b {other}"))

    result = run("demo", "{other}", "x")

    assert result.returncode == 0, result.stderr
    assert run.launched_prompt() == "a {other} b x"
