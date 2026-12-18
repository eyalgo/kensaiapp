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
    _await_hook_result,
    _document_to_answer,
    _dry_run_argv,
    _entry,
    _instance_provider_file,
    _telemetry_command,
    run,
)
from test_companion_self_answer_effort import (
    _carries_effort_high,
)
from test_companion_self_answer_shared_helpers_1 import (
    _intelligence,
)
from test_companion_self_answer_shared_helpers_2 import (
    _models,
    _producer,
)



# --- hf: the Claude run, aimed at Hugging Face's router (CP-424 … CP-432) ------------------------

_HF_SENTINEL = "hf_SELF_ANSWER_sentinel_do_not_leak"
_COMPANION_USAGE = (
    "usage: <CORE>/launchers/companion-self-answer/launcher.sh <project> <document> "
    "[--provider claude|codex|gemini|hf|ollama] [--dry-run] [--keep-awake]"
)


def _give_hf_token(run, value=_HF_SENTINEL):
    (run.home / ".env").write_text(f"HF_TOKEN={value}\n")


def _hf_producer(run, model="open/model-1"):
    """The `_producer` fixture with an `hf.md` beside the `claude.md` it declares."""
    producer_dir = _producer(run, provider_files=("claude",))
    _intelligence(producer_dir, "hf", model)
    return producer_dir


@pytest.mark.parametrize("channel", ["flag", "equals-flag", "variable", "provider-file"])
def test_hf_is_accepted_by_flag_variable_and_provider_file(run, channel):
    _document_to_answer(run)
    _give_hf_token(run)
    args, script = [], _SCRIPT
    if channel == "flag":
        args = ["--provider", "hf"]
    elif channel == "equals-flag":
        args = ["--provider=hf"]
    elif channel == "variable":
        run.env["KENSAIAPP_AGENT_PROVIDER"] = "hf"
    else:
        script = _instance_provider_file(run, _entry("hf"))

    result = run("example-product", "PRD", *args, "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert _dry_run_argv(result.stdout)[:4] == [
        "claude", "--print", "--output-format", "stream-json"]


@pytest.mark.parametrize("seated", [True, False], ids=["seated", "seatless"])
def test_hf_seated_and_seatless_runs_are_claude_turns_at_effort_high(run, seated):
    product = run.project("example-product")
    run.document(product, "fdr")
    if seated:
        run.companion(product, "fdr", skill="product-fdr")
        run.skill_launcher("product-fdr", agent="principal-pm")
        run.agent_file("principal-pm")
    else:
        run.companion(product, "fdr")
    _give_hf_token(run)

    result = run("example-product", "fdr", "--provider", "hf", "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert argv[:4] == ["claude", "--print", "--output-format", "stream-json"]
    assert "--session-id" in argv
    assert "--setting-sources" in argv and "--plugin-dir" in argv
    assert "companion-self-answer" in _plugin_skills(argv)[0]
    assert ("--agent" in argv) is seated
    if seated:
        assert argv[argv.index("--agent") + 1] == "principal-pm"
    assert _carries_effort_high(argv), argv
    joined = "\n".join(argv)
    assert "Execute this fixed task:" not in joined
    assert "You are running a Kensaiapp unattended" not in joined


@pytest.mark.parametrize("mode", ["--dry-run", "real"])
def test_an_hf_run_takes_the_producers_hf_model(run, mode):
    producer_dir = _hf_producer(run)
    _give_hf_token(run)

    result = run("example-product", "fdr", "--provider", "hf",
                 *(["--dry-run"] if mode == "--dry-run" else []))

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout) if mode == "--dry-run" else run.launched_argv()
    assert _models(argv) == ["open/model-1"]
    if mode == "--dry-run":
        assert f"Intelligence: {producer_dir / 'intelligence' / 'hf.md'}" in result.stdout


@pytest.mark.parametrize("mode", ["--dry-run", "real"])
def test_a_producer_folder_without_hf_md_is_refused_naming_the_path(run, mode):
    producer_dir = _producer(run, provider_files=("claude",))
    _give_hf_token(run)

    result = run("example-product", "fdr", "--provider", "hf",
                 *(["--dry-run"] if mode == "--dry-run" else []))

    assert result.returncode != 0
    assert str(producer_dir / "intelligence" / "hf.md") in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_an_hf_run_carries_the_telemetry_settings(run):
    _document_to_answer(run)
    _give_hf_token(run)
    endpoint_file = run.root / "real-instrument-endpoint"
    endpoint_file.write_text("http://127.0.0.1:9/v1\n")
    run.env["INSTRUMENT_RUN_ENDPOINT_FILE"] = str(endpoint_file)
    _telemetry_command(run)

    result = run("example-product", "PRD", "--provider", "hf")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert argv.count("--settings") == 1
    merged = json.loads(Path(argv[argv.index("--settings") + 1]).read_text())
    assert merged["env"]["OTEL_EXPORTER_OTLP_ENDPOINT"] == "http://127.0.0.1:9/v1"


@pytest.mark.parametrize("token", [None, ""], ids=["no-env-file", "empty-token"])
@pytest.mark.parametrize("mode", ["--dry-run", "real"])
def test_hf_with_no_token_is_refused_before_anything_spawns(run, mode, token):
    _document_to_answer(run)
    if token is not None:
        _give_hf_token(run, token)

    result = run("example-product", "PRD", "--provider", "hf",
                 *(["--dry-run"] if mode == "--dry-run" else []))

    assert result.returncode != 0
    assert "HF_TOKEN" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
    assert run.watcher_argv(wait=_ABSENT_WAIT) == []


def test_the_hf_token_leaks_nowhere(run):
    _document_to_answer(run)
    _give_hf_token(run)

    dry = run("example-product", "PRD", "--provider", "hf", "--dry-run")
    real = run("example-product", "PRD", "--provider", "hf")

    assert dry.returncode == 0 and real.returncode == 0, (dry.stderr, real.stderr)
    spoken = [dry.stdout, dry.stderr, real.stdout, real.stderr]
    spoken += run.launched_argv() + run.watcher_argv()
    assert not any(_HF_SENTINEL in text for text in spoken)
    kept_secret = run.home / ".env"
    leaked = [
        str(path)
        for path in run.root.rglob("*")
        if path.is_file() and path != kept_secret
        and _HF_SENTINEL.encode() in path.read_bytes()
    ]
    assert leaked == []


def test_hf_completion_reaches_real_chain_hook_with_provider(run):
    _document_to_answer(run)
    _give_hf_token(run)
    run.env.pop("LAUNCH_COMPANION_SELF_ANSWER_WATCHER")
    hook_log = run.root / "hook-result"
    run.env["TEST_HOOK_RESULT"] = str(hook_log)
    hook = run.root / "completion-hook"
    hook.write_text('#!/bin/sh\n'
                    'printf "%s:%s" "$KENSAIAPP_AGENT_PROVIDER" "$1" > "$TEST_HOOK_RESULT"\n')
    hook.chmod(0o755)
    run.env["DETACH_WATCHER_ON_COMPLETE"] = str(hook)

    result = run("example-product", "PRD", "--provider", "hf")

    assert result.returncode == 0, result.stderr
    _await_hook_result(hook_log)
    assert hook_log.read_text() == "hf:completed"


def test_the_usage_line_names_hf_and_ollama(run):
    result = run()

    assert result.returncode != 0
    assert _COMPANION_USAGE in result.stderr


def test_the_header_usage_names_hf_and_ollama():
    header = {line.lstrip("#").strip() for line in _SCRIPT.read_text().splitlines()
              if line.startswith("#")}

    assert _COMPANION_USAGE.removeprefix("usage: ") in header
    assert (
        "--provider    claude, codex, gemini, hf or ollama; else KENSAIAPP_AGENT_PROVIDER, else the"
    ) in header
    assert "`launchers.companion-self-answer` entry of .providers.toml at the instance" in header
    assert "root, else a refusal — there is no default. An hf run is the Claude run," in header
    assert "aimed at Hugging Face's router, and it is refused unless ~/.env holds a" in header
    assert "non-empty HF_TOKEN. An ollama run is the Claude run, aimed at the local" in header
    assert "Ollama server, and it is refused unless that server answers" in header
