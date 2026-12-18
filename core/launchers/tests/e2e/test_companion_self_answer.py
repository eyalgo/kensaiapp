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
    run,
)



# --- Task 1 — <project> <document> resolves to the document and its companion ------------


def test_no_args_dies_naming_the_project_as_required(run):
    result = run()

    assert result.returncode != 0
    assert "<project> is required" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_project_with_no_document_dies_naming_the_document_as_required(run):
    run.project("example-product")

    result = run("example-product")

    assert result.returncode != 0
    assert "<document> is required" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_unknown_flag_dies_before_launching(run):
    run.project("example-product")
    run.document(run.root / "products" / "thing", "fdr")

    result = run("example-product", "fdr", "--nonsense")

    assert result.returncode != 0
    assert "unknown argument" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_extra_prose_after_the_document_dies_rather_than_being_silently_ignored(run):
    """A caller cannot append prose to what the run receives — anything after the positionals
    that is not a known flag is refused."""
    run.project("example-product")
    run.document(run.root / "products" / "thing", "fdr")

    result = run("example-product", "fdr", "and also summarise the previous round")

    assert result.returncode != 0
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_unknown_project_dies_naming_the_project_card_path(run):
    result = run("nope", "fdr")

    assert result.returncode != 0
    assert "no project card at" in result.stderr
    assert "system/projects/nope/project.md" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_project_card_without_product_path_dies(run):
    project_dir = run.root / "system" / "projects" / "example-product"
    project_dir.mkdir(parents=True)
    (project_dir / "project.md").write_text("# example-product\n\nno binding line here\n**Behave:** none — a test card\n")

    result = run("example-product", "fdr")

    assert result.returncode != 0
    assert "no 'Product path:' line" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_neither_the_document_nor_a_companion_is_refused_naming_both_paths(run):
    """Neither file is the one case that still refuses: there is nothing to answer. The message
    names BOTH paths it looked at, because after the bare-stem relaxation the document's absence
    alone is no longer the reason."""
    run.project("example-product")
    # neither docs/fdr.md nor docs/fdr_open_issues.md written

    result = run("example-product", "fdr")

    assert result.returncode != 0
    assert "products/thing/docs/fdr.md" in result.stderr
    assert "products/thing/docs/fdr_open_issues.md" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
