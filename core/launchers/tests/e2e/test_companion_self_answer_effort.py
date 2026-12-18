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
    _dry_run_argv,
    run,
)
from test_companion_self_answer_shared_helpers_1 import (
    _codex_fixture,
)



# --- every run starts at `--effort high` — both providers, every launch form -----------------


def _carries_effort_high(argv):
    """Parsed, never grepped: the run's paths can carry a branch name such as
    `…-pass-effort-high`, so a substring match on `effort` passes before the change."""
    return argv.count("--effort") == 1 and argv[argv.index("--effort") + 1] == "high"


def _codex_dry_run_argv(result):
    assert result.returncode == 0, result.stderr
    return _dry_run_argv(result.stdout)


def _codex_carries_effort_high(argv):
    """Codex's own spelling of the launcher's `--effort high`: one reasoning setting, `high`."""
    settings = [arg for arg in argv if arg.startswith("model_reasoning_effort=")]
    return settings == ['model_reasoning_effort="high"']


def test_a_seated_claude_run_carries_effort_high(run):
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    run.skill_launcher("product-fdr", agent="principal-pm")
    run.agent_file("principal-pm")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    argv = _dry_run_argv(result.stdout)
    assert argv[argv.index("--agent") + 1] == "principal-pm"
    assert _carries_effort_high(argv), argv


def _no_skill(run, product):
    run.companion(product, "fdr", skill=None)


def _seat_without_an_agent_file(run, product):
    run.companion(product, "fdr", skill="some-skill")
    run.skill_launcher("some-skill", agent="principal-architect")


def _posture_free_agent(run, product):
    run.companion(product, "fdr", skill="product-sdd")
    run.skill_launcher("product-sdd", agent="delegate")
    run.agent_file("delegate", loader=False)


@pytest.mark.parametrize(
    "setup", [_no_skill, _seat_without_an_agent_file, _posture_free_agent],
    ids=["no-skill-named", "no-agent-file", "posture-free-agent"],
)
def test_every_seatless_claude_run_carries_effort_high(run, setup):
    product = run.project("example-product")
    run.document(product, "fdr")
    setup(run, product)

    if setup is _seat_without_an_agent_file:
        # A real launch, read off the stubbed `claude`: this cause's fallback line puts an em dash
        # into the prompt, and the dry run's `printf %q` splits its bytes under the fixture's
        # locale, so the dry-run stdout is not decodable here.
        result = run("example-product", "fdr")
        assert result.returncode == 0, result.stderr
        assert "no agent file for it in any group" in result.stdout
        argv = run.launched_argv()
    else:
        result = run("example-product", "fdr", "--dry-run")
        assert result.returncode == 0, result.stderr
        argv = _dry_run_argv(result.stdout)
    assert "--model" not in argv
    # A token check — the pin delivery's `--agents` holds `--agent` as a substring.
    assert "--agent" not in argv
    assert _carries_effort_high(argv), argv


def test_a_seat_without_an_agent_file_dry_run_carries_effort_high(run):
    """The spec's own example for this cause is a `--dry-run`: the fallback prompt carries an em
    dash, and the printed command still parses to no `--model`, no `--agent`, and one
    `--effort high`."""
    product = run.project("example-product")
    run.document(product, "fdr")
    _seat_without_an_agent_file(run, product)

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    announced = result.stdout.split("DRY RUN — would launch:", 1)[0]
    assert "no agent file for it in any group" in announced
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
    argv = _dry_run_argv(result.stdout)
    assert "--model" not in argv
    assert "--agent" not in argv
    assert _carries_effort_high(argv), argv


def test_a_seatless_codex_run_carries_effort_high(run):
    product = run.project("example-product")
    run.document(product, "PRD")
    run.companion(product, "PRD")
    _codex_fixture(run)

    argv = _codex_dry_run_argv(run("example-product", "PRD", "--provider", "codex", "--dry-run"))

    assert "--model" not in argv
    assert _codex_carries_effort_high(argv), argv


def test_a_fable_agent_file_gives_a_codex_run_no_model_and_effort_high(run):
    product = run.project("example-product")
    run.document(product, "CONTENT")
    run.companion(product, "CONTENT", skill="product-content")
    run.skill_launcher("product-content", agent="content-manager")
    run.agent_file("content-manager")
    run.write_agent("content-manager", "---\nmodel: fable\n---\n# Content manager\n")
    _codex_fixture(run)

    argv = _codex_dry_run_argv(run("example-product", "CONTENT", "--provider", "codex", "--dry-run"))

    assert "--model" not in argv
    assert _codex_carries_effort_high(argv), argv


def test_a_callers_effort_is_refused_as_an_unknown_argument(run):
    """The level is the launcher's, not a caller's: the argument loop's catch-all arm refuses
    `--effort` as it refuses any flag it does not know, and nothing launches."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr")

    result = run("example-product", "fdr", "--effort", "low", "--dry-run")

    assert result.returncode != 0
    assert "companion-self-answer: unknown argument: --effort" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
