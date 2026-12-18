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
    _dry_run_argv,
    run,
)



# --- Task 19 — the pin ---------------------------------------------------------------------


def test_dry_run_prints_the_pin_line(run):
    # pin_enter runs right after the CORE_DIR guard, ahead of everything else.
    run.project("example-product")
    run.document(run.root / "products" / "thing", "fdr")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert re.search(r"^Pin: .+\(inherited\)$", result.stdout, re.MULTILINE)


def test_claude_seat_and_model_forms_both_carry_the_delivery(run):
    """The two Claude forms this launcher can take — a resolved seat's --agent, and the seatless
    fallback — both go through the one adapter and both carry the pin delivery."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    run.skill_launcher("product-fdr", agent="principal-pm")
    run.agent_file("principal-pm")

    seated = run("example-product", "fdr", "--dry-run")
    assert seated.returncode == 0, seated.stderr
    seated_argv = _dry_run_argv(seated.stdout)
    assert seated_argv[seated_argv.index("--agent") + 1] == "principal-pm"
    assert "--setting-sources" in seated_argv
    assert "--plugin-dir" in seated_argv

    run.companion(product, "fdr")  # no skill named -> no seat -> the bare fallback
    fallback = run("example-product", "fdr", "--dry-run")
    assert fallback.returncode == 0, fallback.stderr
    fallback_argv = _dry_run_argv(fallback.stdout)
    assert "--model" not in fallback_argv
    assert "--agent" not in fallback_argv
    assert "--setting-sources" in fallback_argv
    assert "--plugin-dir" in fallback_argv


def test_the_claude_launch_grants_companion_self_answer(run):
    # `companion-self-answer` is grouped under `skills/companion/`: granting it reaches that group,
    # so the launched plugin lists it and no other group.
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0, result.stderr
    listed, groups = _plugin_skills(_dry_run_argv(result.stdout))
    assert "companion-self-answer" in listed
    assert groups == {"companion"}


def test_codex_prompt_paths_lie_in_the_pin(run):
    """Nothing on the Codex path is rebuilt — the <CORE> and SKILL.md paths it already derives
    from $CORE_DIR / $SKILLS_ROOT now resolve inside the pin, because pin_enter has already
    re-exec'd this script from there by the time those variables are read."""
    run.env.pop("LAUNCH_COMPANION_SELF_ANSWER_SKILLS_ROOT", None)
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr")

    result = run("example-product", "fdr", "--provider", "codex", "--dry-run")

    assert result.returncode == 0, result.stderr
    pin_match = re.search(r"^Pin: (\S+) \(inherited\)$", result.stdout, re.MULTILINE)
    assert pin_match, result.stdout
    pin_root = pin_match.group(1)
    prompt = _dry_run_argv(result.stdout)[-1]
    assert f"<CORE> resolves to: {pin_root}/core." in prompt
    argv = _dry_run_argv(result.stdout)
    assert argv[argv.index("--skill-path") + 1] == f"{pin_root}/skills/companion/.claude/skills/companion-self-answer/SKILL.md"
