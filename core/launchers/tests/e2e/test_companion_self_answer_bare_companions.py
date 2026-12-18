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
from test_companion_self_answer_document_homes import (
    _launched_prompt,
)



# --- the bare companion stem — a companion with no document entry behind it ------------------
#   product-architecture's companion answers for the ADR and the NFDR together and is named for
#   neither, so `docs/architecture.md` is never written. Owner's ruling 2026-08-31: the launcher's
#   guard relaxes; the skill needed the document file at no point.


def test_a_companion_with_no_document_behind_it_resolves_and_launches(run):
    product = run.project("example-product")
    run.companion(product, "architecture", skill="product-architecture")
    run.skill_launcher("product-architecture", agent="principal-architect")
    run.agent_file("principal-architect")
    assert not (product / "docs" / "architecture.md").exists()

    result = run("example-product", "architecture")

    assert result.returncode == 0, result.stderr
    argv = run.launched_argv()
    assert any("architecture_open_issues.md" in a for a in argv), argv
    assert "principal-architect" in argv


def test_a_bare_stem_reports_the_document_as_absent_rather_than_naming_a_file(run):
    product = run.project("example-product")
    run.companion(product, "architecture", skill="product-architecture")

    result = run("example-product", "architecture", "--dry-run")

    assert result.returncode == 0, result.stderr
    document_line = next(l for l in result.stdout.splitlines() if l.startswith("Document:"))
    assert "none" in document_line.lower()
    assert "products/thing/docs/architecture_open_issues.md" in result.stdout


def test_the_bare_stems_case_is_read_off_the_companion_entry_not_composed(run):
    """The same rule the document half already follows. The argument is lower-case, the companion
    on disk is not, and the path that reaches the prompt is the entry's own."""
    product = run.project("example-product")
    docs = product / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "Architecture_open_issues.md").write_text(
        "# Architecture open issues\n\n> Answer inline, commit, then re-run `product-architecture`.\n"
    )

    result = run("example-product", "architecture", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "docs/Architecture_open_issues.md" in result.stdout
    assert "docs/architecture_open_issues.md" not in result.stdout


def test_a_bare_stem_still_reads_its_seat_off_the_companion(run):
    """Seat resolution reads the companion, not the document, so it is unaffected by the absent
    document — pinned because the relaxation is what makes this path reachable at all."""
    product = run.project("example-product")
    run.companion(product, "architecture", skill="product-architecture")
    run.skill_launcher("product-architecture", agent="principal-architect")
    run.agent_file("principal-architect")

    result = run("example-product", "architecture", "--dry-run")

    assert "Seat:      principal-architect" in result.stdout


def test_a_bare_stem_labels_the_watcher_with_the_stem_the_companion_carries(run):
    product = run.project("example-product")
    run.companion(product, "architecture", skill="product-architecture")

    run("example-product", "architecture")

    argv = run.watcher_argv()
    assert "example-product-architecture" in argv


def test_a_present_document_still_wins_over_the_bare_stem_path(run):
    """The relaxation is a fallback, never a replacement: with both files there, the document is
    resolved and reported exactly as it was before."""
    product = run.project("example-product")
    run.document(product, "fdr")
    run.companion(product, "fdr", skill="product-fdr")

    result = run("example-product", "fdr", "--dry-run")

    assert "Document:  " in result.stdout
    assert "products/thing/docs/fdr.md" in result.stdout
    assert "none" not in result.stdout.split("Companion:")[0].lower()


def test_a_document_name_the_fixture_invents_resolves_with_no_case_arm(run):
    """A launcher that grew a `case` arm naming a known document would fail on any name it
    does not enumerate — this name exists nowhere else in the repo or in this suite."""
    run.project("example-product")
    run.document(run.root / "products" / "thing", "zorpix")

    result = run("example-product", "zorpix", "--dry-run")

    assert result.returncode == 0
    assert "products/thing/docs/zorpix.md" in result.stdout


def test_the_argument_case_never_reaches_the_path_when_the_file_disagrees(run):
    """The negative half of the case rule: an upper-case argument against a lower-case file must
    not appear in the composed path. It is the assertion that separates "read the docs/ entry"
    from "echo what the caller typed" — the plan's § The argument surface, corrected 2026-08-30:
    "Resolve it against the docs/ directory entry and take the file's own case."
    """
    run.project("example-product")
    run.document(run.root / "products" / "thing", "fdr")

    result = run("example-product", "FDR", "--dry-run")

    assert result.returncode == 0
    assert "docs/fdr.md" in result.stdout
    assert "docs/FDR.md" not in result.stdout


def test_a_lower_case_argument_still_resolves_to_the_upper_case_file(run):
    """The symmetric case, and the one a caller actually hits: the six upper-case documents typed
    in lower case. `<document>` "matches <document> case-insensitively" against the docs/ entry
    (§ The argument surface), so `prd` must reach docs/PRD.md at the file's own case — neither
    refused nor re-spelled as docs/prd.md.
    """
    product = run.project("example-product")
    run.document(product, "PRD")

    result = run("example-product", "prd", "--dry-run")

    assert result.returncode == 0
    assert f"{product}/docs/PRD.md" in result.stdout
    assert "docs/prd.md" not in result.stdout


def test_a_document_named_in_upper_case_resolves_to_the_file_as_it_is_named(run):
    """§ The argument surface: `<document>` is "any document carrying the open-issues pattern,
    named as the document is named (FDR, PRD, ...)", and § Post-implementation acceptance names
    PRD-shaped documents as in scope. Only the FDR is lowercase on disk —
    `skills/principal-pm/.claude/skills/product-fdr/SKILL.md:68` states it outright: "The three names are lowercase,
    and they match each other on purpose." The sibling skills' Outputs tables name upper-case
    documents, and so do the two live products, which each hold docs/PRD.md, SRS.md, UXD.md,
    DESIGN.md, CONTENT.md, SDD.md beside a lowercase docs/fdr.md.
    """
    product = run.project("example-product")
    run.document(product, "PRD")
    companion = run.companion(product, "PRD", skill="product-prd")

    result = run("example-product", "PRD", "--dry-run")

    assert result.returncode == 0
    assert f"{product}/docs/PRD.md" in result.stdout
    assert "docs/prd.md" not in result.stdout
    assert str(companion) in result.stdout


def test_the_companion_case_is_read_off_disk_not_derived_from_the_document(run):
    """A companion's case does NOT reliably follow its document's, so it gets the same
    directory-entry lookup the document gets rather than a name composed from the document's
    stem.

    Measured on a live product, 2026-08-30: `docs/SRS.md` beside `docs/srs_open_issues.md`. The
    lower-case half is written by whichever run opened it — `companion-self-answer` finds that
    document's template by globbing `<CORE>/templates/*/*_open_issues_template.md`, whose
    filenames are all lower-case, and the skill states no destination name — so the run takes
    the template's stem. Composing `SRS_open_issues.md` here names a file no directory entry
    matches, and a case-insensitive volume opens it anyway, so the run is handed a path that is
    wrong and works. On a case-sensitive volume it is wrong and fails."""
    product = run.project("example-product")
    run.document(product, "SRS")
    docs = Path(product) / "docs"
    companion = docs / "srs_open_issues.md"
    companion.write_text(
        "# SRS open issues\n\n> Companion to `SRS.md`.\n"
        "> Answer inline, commit, then re-run `product-srs`.\n\n---\n\n"
        "## 1. Open issues\n\n### 1.1 A question\n- **Answer:** <the owner fills this in>\n")

    result = run("example-product", "SRS", "--dry-run")

    assert result.returncode == 0
    assert f"{product}/docs/SRS.md" in result.stdout      # the document keeps ITS case
    assert f"{product}/docs/srs_open_issues.md" in result.stdout   # the companion keeps ITS own
    assert "SRS_open_issues.md" not in result.stdout


def test_the_launched_prompt_names_the_companion_as_it_is_named_on_disk(run):
    """The composed prompt is the one string this launcher exists to produce, and the skill it
    launches is "given the companion to answer - a path, required" (SKILL.md description). It
    must carry the companion's real path, not a re-cased spelling of it.
    """
    product = run.project("example-product")
    run.document(product, "PRD")
    companion = run.companion(product, "PRD", skill="product-prd")

    result = run("example-product", "PRD")

    assert result.returncode == 0
    argv = run.launched_argv()
    assert _prompt_of(argv) == _launched_prompt(companion)


def test_the_fdr_still_resolves_to_the_lowercase_file_the_foundation_step_names(run):
    """The constraint that keeps the case question a decision rather than a find-replace: the FDR
    is the one document whose file is lowercase (`<CORE>/doctrine/setup/setting_up_a_project.md`
    § The foundation step), and the plan's own
    § Post-implementation acceptance runs `FDR` against a product carrying
    `docs/fdr_open_issues.md`. Whatever resolves `PRD` must not break this.
    """
    product = run.project("example-product")
    run.document(product, "fdr")
    companion = run.companion(product, "fdr", skill="product-fdr")

    result = run("example-product", "FDR", "--dry-run")

    assert result.returncode == 0
    assert f"{product}/docs/fdr.md" in result.stdout
    assert str(companion) in result.stdout


def test_missing_companion_is_reported_absent_and_does_not_refuse(run):
    run.project("example-product")
    run.document(run.root / "products" / "thing", "fdr")
    # no docs/fdr_open_issues.md written

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0
    assert "absent" in result.stdout.lower()


def test_present_companion_is_reported_present(run):
    run.project("example-product")
    run.document(run.root / "products" / "thing", "fdr")
    run.companion(run.root / "products" / "thing", "fdr")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0
    assert "products/thing/docs/fdr_open_issues.md" in result.stdout


def test_the_product_path_is_read_through_the_trailing_html_comment_every_card_carries(run):
    project_dir = run.root / "system" / "projects" / "example-product"
    project_dir.mkdir(parents=True)
    (project_dir / "project.md").write_text(
        "# example-product\n\n**Product path:** products/thing   <!-- set at scaffold -->\n**Behave:** none — a test card\n"
    )
    (run.root / "products" / "thing" / "docs").mkdir(parents=True)
    run.document(run.root / "products" / "thing", "fdr")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0
    assert "<!--" not in result.stdout


def test_relative_product_path_gets_no_extra_add_dir_beyond_the_pins_own(run):
    """Task 19: a relative product path itself gets no --add-dir, but the pin's own
    (Task 7's delivery, always present on a Claude run) still is."""
    run.project("example-product", product_path="products/thing")
    run.document(run.root / "products" / "thing", "fdr")

    result = run("example-product", "fdr", "--dry-run")

    argv = _dry_run_argv(result.stdout)
    granted = _granted_dirs(argv)
    assert len(granted) == 1
    assert "products/thing" not in granted[0]


def test_absolute_product_path_resolves_into_the_products_own_repo_and_gets_add_dir(
    run, tmp_path_factory
):
    external = tmp_path_factory.mktemp("external_product")
    run.project("example-product", product_path=str(external))
    run.document(external, "fdr")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0
    assert "--add-dir" in result.stdout
    assert str(external) in result.stdout


def test_tilde_product_path_expands_to_home_and_gets_add_dir(run):
    run.project("example-product", product_path="~/products/thing")
    run.document(run.home / "products" / "thing", "fdr")

    result = run("example-product", "fdr", "--dry-run")

    assert result.returncode == 0
    assert "--add-dir" in result.stdout
    assert str(run.home / "products" / "thing") in result.stdout
