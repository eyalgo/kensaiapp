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



# --- the document homes — a project's documents do not all live in its product's docs/ ------
#   The finish line is written into the instance, at system/projects/<project>/finish_line.md, and its
#   companion beside it. Measured on a live product, 2026-09-17: `<project> finish line` was refused
#   while `system/projects/<project>/finish_line_open_issues.md` stood open.


def _launched_prompt(companion):
    """The prompt argument of a launched Claude run: this launcher's own fixed prompt, then the
    sentence the Claude adapter appends for the level every run here starts at, `high`."""
    return (
        f"invoke the companion-self-answer skill for the companion at {companion}. "
        'Pass `--reasoning-effort "high"` to the builder; the launch already resolved this value.'
    )


def _project_home_companion(run, project, stem, skill=None):
    home = run.root / "system" / "projects" / project
    header = f"> Companion to `{stem}.md`.\n"
    if skill:
        header += f"> Answer inline, commit, then re-run `{skill}`.\n"
    path = home / f"{stem}_open_issues.md"
    path.write_text(f"# {stem} open issues\n\n{header}\n---\n\n## 1. Open issues\n")
    return path


def test_a_companion_in_the_projects_own_home_resolves_and_launches(run):
    run.project("example-product")
    companion = _project_home_companion(run, "example-product", "finish_line", skill="project-finish-line")
    (companion.parent / "finish_line.md").write_text("# Finish line\n")
    run.skill_launcher("project-finish-line", agent="cpo")
    run.agent_file("cpo")

    result = run("example-product", "FINISH_LINE")

    assert result.returncode == 0, result.stderr
    assert f"Document:  {companion.parent / 'finish_line.md'}" in result.stdout
    argv = run.launched_argv()
    assert _prompt_of(argv) == _launched_prompt(companion)
    assert argv[argv.index("--agent") + 1] == "cpo"


def test_a_companion_standing_alone_in_the_projects_home_resolves(run):
    run.project("example-product")
    companion = _project_home_companion(run, "example-product", "finish_line", skill="project-finish-line")

    result = run("example-product", "finish_line", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert f"Companion: present — {companion}" in result.stdout


def test_the_reporter_is_pointed_at_the_instance_for_a_document_in_the_projects_home(run):
    """The reporter walks `system/projects/*/trail/<doc>/` under the root it is given, and a
    product path holds no `system/`, so a project-home document's report is found only from the
    instance root."""
    run.project("example-product")
    _project_home_companion(run, "example-product", "finish_line", skill="project-finish-line")

    run("example-product", "finish_line")

    argv = run.watcher_argv()
    assert argv[argv.index("--artifact-path") + 1] == str(run.root)
    assert "example-product-finish_line" in argv


def test_neither_home_holding_the_document_names_every_path_looked_at(run):
    run.project("example-product")

    result = run("example-product", "finish_line")

    assert result.returncode != 0
    for looked in ("products/thing/docs/finish_line.md", "products/thing/docs/finish_line_open_issues.md",
                   "system/projects/example-product/finish_line.md", "system/projects/example-product/finish_line_open_issues.md"):
        assert looked in result.stderr, looked
    assert run.launched_argv(wait=_ABSENT_WAIT) == []


def test_a_document_in_both_homes_is_refused_rather_than_guessed(run):
    product = run.project("example-product")
    run.companion(product, "finish_line")
    _project_home_companion(run, "example-product", "finish_line")

    result = run("example-product", "finish_line", "--dry-run")

    assert result.returncode != 0
    assert "both" in result.stderr
    assert "products/thing/docs" in result.stderr and "system/projects/example-product" in result.stderr
    assert run.launched_argv(wait=_ABSENT_WAIT) == []
