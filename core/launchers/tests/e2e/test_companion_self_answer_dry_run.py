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



def test_dry_run_prints_the_resolved_companion_seat_and_exact_command(run):
    product = run.project("example-product")
    run.document(product, "fdr")
    companion = run.companion(product, "fdr", skill="product-fdr")
    run.skill_launcher("product-fdr", agent="principal-pm")
    run.agent_file("principal-pm")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0
    assert str(companion) in result.stdout
    assert "principal-pm" in result.stdout
    assert "DRY RUN" in result.stdout
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_dry_run_spawns_no_watcher(run):
    product = run.project("example-product")
    run.document(product, "fdr")

    run("example-product", "fdr", "--dry-run")

    assert run.watcher_argv(wait=_ABSENT_WAIT) == []


def test_dry_run_prints_the_exact_command_the_real_launch_runs(run):
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")
    run.skill_launcher("product-fdr", agent="principal-pm")
    run.agent_file("principal-pm")

    dry = run("example-product", "fdr", "--dry-run")
    run("example-product", "fdr")

    printed = _dry_run_argv(dry.stdout)
    actual = ["claude", *run.launched_argv()]
    assert _without_session_id(printed) == _without_session_id(actual)


def test_every_guard_still_fires_under_dry_run(run):
    result = run("nope", "fdr", "--dry-run")

    assert result.returncode != 0
    assert "no project card at" in result.stderr
