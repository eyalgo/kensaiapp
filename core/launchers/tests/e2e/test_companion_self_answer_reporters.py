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
    run,
)



# --- the reporter (fence 3 — asserted against the real REGISTRY) ---------------------------


def _registered_reporter_names():
    registry = Path(__file__).resolve().parents[3] / "tools" / "reporters.py"
    tree = ast.parse(registry.read_text())
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "REGISTRY" for t in node.targets
        ):
            return {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
    raise AssertionError(f"no REGISTRY mapping found in {registry}")


def test_the_reporter_the_launcher_passes_is_actually_registered(run):
    product = run.project("example-product")
    run.document(product, "fdr")

    run("example-product", "fdr")

    argv = run.watcher_argv()
    assert argv != []
    name = argv[argv.index("--reporter") + 1]
    assert name in _registered_reporter_names(), (
        f"--reporter {name} is not in reporters.py's REGISTRY — it would silently behave as generic"
    )


def test_watcher_is_spawned_with_the_companion_self_answer_reporter(run):
    product = run.project("example-product")
    run.document(product, "fdr")

    run("example-product", "fdr")

    argv = run.watcher_argv()
    assert argv != []
    assert argv[argv.index("--reporter") + 1] == "companion-self-answer"


def test_watcher_is_told_the_resolved_product_path_via_artifact_path(run, tmp_path_factory):
    """Fence 6: `--artifact-path` stays a ROOT — the reporter globs document homes under it, and
    the companion's own file path would find no report."""
    external = tmp_path_factory.mktemp("external_product")
    run.project("example-product", product_path=str(external))
    run.document(external, "fdr")

    run("example-product", "fdr")

    argv = run.watcher_argv()
    assert argv[argv.index("--artifact-path") + 1] == str(external)
    assert "--product-path" not in argv


def test_watcher_is_handed_the_runs_process_and_its_log(run):
    product = run.project("example-product")
    run.document(product, "fdr")

    run("example-product", "fdr")

    argv = run.watcher_argv()
    assert argv[argv.index("--provider") + 1] == "claude"
    assert argv[argv.index("--pid") + 1].isdigit()
    assert argv[argv.index("--log") + 1].startswith(
        str(run.root / "system" / "logs" / "claude-self-answer-example-product-fdr-")
    )


def test_the_watch_still_runs_when_no_notifier_is_installed(run):
    """The watch is what hands a chain its outcome, so it runs whether or not anything can be
    told; with no notifier it is told to notify nothing."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.no_notifier()

    result = run("example-product", "fdr")

    assert result.returncode == 0
    assert run.launched_argv() != []
    argv = run.watcher_argv()
    assert argv[argv.index("--notify") + 1] == "/usr/bin/true"
