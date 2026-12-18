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
    _DELIVERED_PROVIDERS,
    _ENTRY,
    _await_hook_result,
    _document_to_answer,
    _dry_run_argv,
    _entry,
    _instance_provider_file,
    _publish_endpoint,
    run,
)
from test_companion_self_answer_shared_helpers_1 import (
    _codex_fixture,
)



def test_unforced_dry_run_on_the_delivered_file_runs_claude(run):
    _document_to_answer(run)

    result = run("example-product", "PRD", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _dry_run_argv(result.stdout)[:2] == ["claude", "--print"]


def test_forced_codex_dry_run_goes_to_codex(run):
    _codex_fixture(run)
    _document_to_answer(run)
    _publish_endpoint(run)

    result = run("example-product", "PRD", "--provider", "codex", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _dry_run_argv(result.stdout)[0] == "codex-skill"
    assert "kensai.provider=codex" in result.stdout


def test_the_flag_wins_over_the_variable(run):
    _codex_fixture(run)
    _document_to_answer(run)
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "gemini"

    spaced = run("example-product", "PRD", "--provider", "codex", "--dry-run")
    joined = run("example-product", "PRD", "--provider=codex", "--dry-run")

    assert spaced.returncode == 0 and joined.returncode == 0, spaced.stderr + joined.stderr
    assert _dry_run_argv(spaced.stdout)[0] == "codex-skill"
    assert _dry_run_argv(joined.stdout)[0] == "codex-skill"


def test_the_variable_forces_when_no_flag_is_given(run):
    _codex_fixture(run)
    _document_to_answer(run)
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"

    result = run("example-product", "PRD", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _dry_run_argv(result.stdout)[0] == "codex-skill"


def test_the_entry_decides_an_unforced_launch(run):
    _codex_fixture(run)
    _document_to_answer(run)
    _publish_endpoint(run)
    script = _instance_provider_file(run, _entry("codex"))

    result = run("example-product", "PRD", "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert _dry_run_argv(result.stdout)[0] == "codex-skill"
    assert "kensai.provider=codex" in result.stdout


def test_a_forced_launch_on_a_copy_without_the_entry_goes_to_codex(run):
    _codex_fixture(run)
    _document_to_answer(run)
    without_entry = _DELIVERED_PROVIDERS.replace(_ENTRY, "", 1)
    assert without_entry != _DELIVERED_PROVIDERS

    for text in (without_entry, None):
        script = _instance_provider_file(run, text)
        result = run("example-product", "PRD", "--provider", "codex", "--dry-run", script=script)

        assert result.returncode == 0, result.stderr
        assert _dry_run_argv(result.stdout)[0] == "codex-skill"


def test_an_empty_variable_is_unforced(run):
    _document_to_answer(run)
    run.env["KENSAIAPP_AGENT_PROVIDER"] = ""

    result = run("example-product", "PRD", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _dry_run_argv(result.stdout)[:2] == ["claude", "--print"]


@pytest.mark.parametrize("contents", [b"[launchers\n", b"\xff", None,
                                       b'[launchers]\ncompanion-self-answer = "grok"\n'],
                         ids=["malformed-toml", "non-utf8", "directory", "unknown-entry"])
@pytest.mark.parametrize("force_channel", ["flag", "environment"])
def test_a_force_bypasses_an_unreadable_or_invalid_provider_file(
    run, contents, force_channel
):
    """CP-296: both force channels reach Codex regardless of the instance file's condition."""
    _codex_fixture(run)
    _document_to_answer(run)
    script = _instance_provider_file(run, None)
    path = run.root / ".providers.toml"
    if contents is None:
        path.mkdir()
    else:
        path.write_bytes(contents)
    if force_channel == "environment":
        run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"
    args = ("--provider", "codex") if force_channel == "flag" else ()

    result = run("example-product", "PRD", *args, "--dry-run", script=script)

    assert result.returncode == 0, result.stderr
    assert _dry_run_argv(result.stdout)[0] == "codex-skill"
    assert ".providers.toml" not in result.stderr


def test_claude_overrides_inherited_codex(run):
    product = run.project("example-product")
    run.document(product, "PRD")
    run.companion(product, "PRD")
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"
    result = run("example-product", "PRD", "--provider", "claude")
    assert result.returncode == 0, result.stderr
    assert run.launched_argv()[:4] == _PRINT_RUN_HEAD


@pytest.mark.parametrize(
    "flags, refusal",
    [
        (("--provider",), "--provider needs claude, codex, gemini, hf or ollama"),
        (
            ("--provider", "unknown"),
            "provider must be claude, codex, gemini, hf or ollama (got 'unknown')",
        ),
    ],
)
def test_bad_provider_is_refused(run, flags, refusal):
    result = run("example-product", "PRD", *flags)
    assert result.returncode != 0
    assert refusal in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


@pytest.mark.parametrize("failed", [False, True])
def test_codex_completion_reaches_real_chain_hook_with_provider(run, failed):
    product = run.project("example-product")
    run.document(product, "PRD")
    run.companion(product, "PRD")
    _codex_fixture(run)
    run.env.pop("LAUNCH_COMPANION_SELF_ANSWER_WATCHER")
    run.env["KENSAIAPP_AGENT_PROVIDER"] = "codex"
    if failed:
        stub = run.root / "bin/codex"
        stub.write_text(stub.read_text().replace("'status': 'completed'", "'status': 'failed'"))
    hook_log = run.root / "hook-result"
    run.env["TEST_HOOK_RESULT"] = str(hook_log)
    hook = run.root / "completion-hook"
    hook.write_text('#!/bin/sh\n'
                    'printf "%s:%s" "$KENSAIAPP_AGENT_PROVIDER" "$1" > "$TEST_HOOK_RESULT"\n')
    hook.chmod(0o755)
    run.env["DETACH_WATCHER_ON_COMPLETE"] = str(hook)

    result = run("example-product", "PRD")

    assert result.returncode == 0, result.stderr
    _await_hook_result(hook_log)
    assert hook_log.read_text() == ("codex:failed" if failed else "codex:completed")
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_claude_completion_reaches_real_chain_hook_with_provider(run):
    product = run.project("example-product")
    run.document(product, "PRD")
    run.companion(product, "PRD")
    run.env.pop("LAUNCH_COMPANION_SELF_ANSWER_WATCHER")
    hook_log = run.root / "hook-result"
    run.env["TEST_HOOK_RESULT"] = str(hook_log)
    hook = run.root / "completion-hook"
    hook.write_text('#!/bin/sh\n'
                    'printf "%s:%s" "$KENSAIAPP_AGENT_PROVIDER" "$1" > "$TEST_HOOK_RESULT"\n')
    hook.chmod(0o755)
    run.env["DETACH_WATCHER_ON_COMPLETE"] = str(hook)

    result = run("example-product", "PRD")

    assert result.returncode == 0, result.stderr
    _await_hook_result(hook_log)
    assert hook_log.read_text() == "claude:completed"
