"""Contract tests for `companion-self-answer/launcher.sh` (rebuilt v2).

**v1 is deleted (`b68d56de`) and is not the model.** It addressed a bare `<target>` — a
`REFERENCE_ROOT/../<target>` guess that could not reach a satellite living elsewhere, could not
take `<satellite>/<project>` addressing, and could not be told which companion to answer at all
(its prompt was fixed at "scoped to the target"). This suite proves none of that comes back.

**The model was the product document launchers', `product-fdr`'s first.** This launcher takes `<project> <document>`, resolves
the project card exactly as every `product-*` sibling does (`Product path:`, stripped through its
trailing HTML comment, external-vs-internal `--add-dir`), and resolves `<document>` against the
`docs/` **directory entry** — matched case-insensitively, used at the case the FILE carries, and
the companion taken beside it. Never a path, never an instance, never a `case` arm naming a
document. The case is read rather than composed because six of the seven documents are upper-case
on disk and the FDR alone is lower, so no casing rule fits all seven and any that tried would
need the list this launcher may not hold.

**The one designed part, kept from v1 because it was never the defect: seat resolution.** The
seat is read at launch time from the companion the run will answer — never mapped from a table —
in this order: read the companion's `re-run \\`<skill>\\`` line, read that skill's own launcher's
`--agent` value (bare-identity folder first, then the fixed prompt-literal grep). Two fallbacks,
neither a halt: no seat derivable, or a seat whose agent file is not on disk — both launch a
seatless session. The run's model is the producing skill's own (`intelligence/<provider>.md`),
never a fallback of this launcher's.

Two env overrides beyond the usual watcher/notifier pair, kept from v1 for the same reason:
`LAUNCH_COMPANION_SELF_ANSWER_LAUNCHERS_DIR` / `_AGENT_GROUPS_DIR` stand in for `<CORE>/launchers/`
and the groups directory `skills/`, so seat resolution is proven on a fixture tree, never on
whatever this repo happens to hold that day.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance.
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
from pathlib import Path
import pytest
import test_support_instance_root
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails
import launcher_telemetry_test_support as support
from provenance_test_support import (
    assert_provenance_stamped,
    telemetry_pairs,
)
from test_skill_launcher_telemetry import install_telemetry_command
from kensaiapp_launchers_conftest import (
    _PRINT_RUN_HEAD,
    assert_launch_recorded_its_identity,
    _granted_dirs,
    _plugin_skills,
    _prompt_of,
    _provider_argv,
    _without_session_id,
)

from test_companion_self_answer_shared_helpers_3 import (
    _ABSENT_WAIT,
    _SCRIPT,
    _dry_run_argv,
    _telemetry_command,
    run,
)
from test_companion_self_answer_shared_helpers_1 import (
    _codex_args,
    _codex_fixture,
    _intelligence,
)



# --- executable --------------------------------------------------------------------------


def test_launcher_is_executable():
    assert os.access(_SCRIPT, os.X_OK), f"{_SCRIPT} is not executable"


def test_dry_run_states_the_arm_it_would_run_under(run, tmp_path):
    """`a-launcher-tags-its-own-run` — a dry run that hides the instrument is a dry run that
    lies. With a runnable telemetry command and a published endpoint file present,
    `run_telemetry` prints the arm it derived (this launcher's own directory name) even though
    nothing is actually spawned."""
    endpoint_file = tmp_path / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    _telemetry_command(run)
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    run.skill_launcher("product-fdr", agent="principal-pm")
    run.agent_file("principal-pm")
    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "kensai.arm=companion-self-answer" in result.stdout
    assert "--settings" in result.stdout, "a dry run that hides the settings hides what a backgrounded run needs"


@pytest.mark.parametrize("flags", [(), ("--provider", "codex"), ("--provider=codex",)])
def test_codex_self_answer_routes_seat_and_completion(run, flags):
    product = run.project("example-product", str(run.root / "external product"))
    run.document(product, "CONTENT")
    companion = run.companion(product, "CONTENT", skill="product-content")
    declaration = run.root / "skills/content-manager/.claude/skills/product-content"
    declaration.mkdir(parents=True)
    (declaration / "launcher.md").write_text("**Agent:** content-manager\n")
    _intelligence(declaration, "codex", "claude-m-1")
    run.agent_file("content-manager")
    agent = run.agent_path("content-manager")
    skill, log = _codex_fixture(run)
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex" if not flags else "claude"
    hook = run.root / "chain-completion.sh"
    hook.write_text("#!/bin/sh\nexit 0\n")
    run.env["DETACH_WATCHER_ON_COMPLETE"] = str(hook)

    dry = run("example-product", "CONTENT", *flags, "--dry-run")
    assert dry.returncode == 0, dry.stderr
    launch = _dry_run_argv(dry.stdout)
    assert launch[launch.index("--model") + 1] == "claude-m-1"
    result = run("example-product", "CONTENT", *flags)

    assert result.returncode == 0, result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
    args = _codex_args(log)
    assert args[0] == "app-server"
    assert "--skill-path" in args and "--model" in args
    assert str(agent) in args[-1]
    assert args[args.index("--skill-path") + 1] == str(skill / "SKILL.md")
    assert str(companion) in args[-1]
    assert "Take the content-manager seat" in args[-1]
    assert str(product) in args
    assert "--settings" not in args
    watcher = run.watcher_argv()
    for flag, expected in (("--provider", "codex"), ("--reporter", "companion-self-answer"),
                           ("--artifact-path", str(product)), ("--document-stem", "CONTENT"),
                           ("--on-complete", str(hook))):
        assert watcher[watcher.index(flag) + 1] == expected
    assert "--pid" in watcher and "--log" in watcher
    assert "claude agents" not in result.stdout


def test_codex_self_answer_fallback_dry_run(run):
    product = run.project("example-product")
    run.document(product, "PRD")
    run.companion(product, "PRD")
    _, log = _codex_fixture(run)
    result = run("example-product", "PRD", "--provider", "codex", "--dry-run")
    assert result.returncode == 0, result.stderr
    args = _dry_run_argv(result.stdout)
    assert args[0] == "codex-skill"
    assert "--model" not in args
    assert not log.exists()
    assert not (run.root / "system/logs").exists()
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_gemini_self_answer_fallback_dry_run(run):
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "PRD")
    run.companion(product, "PRD")
    result = run("example-product", "PRD", "--provider", "gemini", "--dry-run")
    assert result.returncode == 0, result.stderr
    args = _dry_run_argv(result.stdout)
    assert args[0] == "agy"
    assert "--mode" in args and args[args.index("--mode") + 1] == "accept-edits"
    assert "--model" not in args
    assert args[args.index("--effort") + 1] == "high"
    assert "--output-format" in args and args[args.index("--output-format") + 1] == "stream-json"
    assert not (run.root / "system/logs").exists()
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_a_seated_gemini_run_carries_effort_high_and_reads_no_model_from_the_agent(run):
    _codex_fixture(run)
    product = run.project("example-product")
    run.document(product, "CONTENT")
    run.companion(product, "CONTENT", skill="product-content")
    run.skill_launcher("product-content", agent="content-manager")
    run.agent_file("content-manager")
    run.write_agent("content-manager", "---\nmodel: fable\n---\n# Content manager\n")

    result = run("example-product", "CONTENT", "--provider", "gemini", "--dry-run")
    assert result.returncode == 0, result.stderr
    args = _dry_run_argv(result.stdout)
    assert args[0] == "agy"
    assert "--model" not in args
    assert args[args.index("--effort") + 1] == "high"
    prompt = args[-1]
    assert args[-2] == "-p"
    assert "content-manager" in prompt
    assert "invoke the companion-self-answer skill" in prompt
    assert "`--surface Gemini`" in prompt
