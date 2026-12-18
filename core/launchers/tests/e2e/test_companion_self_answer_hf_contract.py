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
    _await_hook_result,
    _document_to_answer,
    _dry_run_argv,
    run,
)
from test_companion_self_answer_hf import (
    _give_hf_token,
)



# --- hf, from the spec's own words (added by development-code-integrity) -------------------------

_HF_ROUTER = "https://router.huggingface.co"

# A Claude Code turn that dies before it writes any result: no terminal provider event.
_CLAUDE_STUB_WITH_NO_RESULT = """#!/usr/bin/env bash
printf '%s\\n' "$@" > "$CLAUDE_ARGV_LOG"
"""


@pytest.mark.parametrize("mode", ["--dry-run", "real"])
def test_an_hf_run_is_aimed_at_hugging_faces_router(run, mode):
    # CP-426: "It is pointed at Hugging Face's router."
    _document_to_answer(run)
    _give_hf_token(run)

    result = run("example-product", "PRD", "--provider", "hf",
                 *(["--dry-run"] if mode == "--dry-run" else []))

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout) if mode == "--dry-run" else run.launched_argv()
    settings = json.loads(Path(argv[argv.index("--settings") + 1]).read_text())
    assert settings["env"]["ANTHROPIC_BASE_URL"] == _HF_ROUTER


def test_hf_failure_reaches_real_chain_hook_with_provider(run):
    # CP-428: "Its completion, and its failure, reach the notifier and any chain hook naming
    # provider hf."
    _document_to_answer(run)
    _give_hf_token(run)
    stub = run.root / "bin" / "claude"
    stub.unlink()
    stub.write_text(_CLAUDE_STUB_WITH_NO_RESULT)
    stub.chmod(0o755)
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
    assert hook_log.read_text() == "hf:failed"
