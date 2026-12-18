"""Tests of `kensai.domain.commit_builder.directional_check`: the referent look-up and its refusal,
over a real tree in the test's temporary folder."""

from __future__ import annotations

from pathlib import Path

import pytest

from kensai.adapters.referent_tree import DiskReferentTree
from kensai.domain.commit_builder.directional_check import (
    DirectionalResolution,
    _resolve_finish_line,
    _resolve_michi,
    _resolve_shukuba,
    commit_directional_refusal,
)

from test_commit_builder_support import (
    _REFUSAL_PREFIX,
    _write_finish_line,
    _write_michi,
    _write_station,
)

_TREE = DiskReferentTree()


# ── _resolve_finish_line / _resolve_michi — does the referent a --directional line
#    names actually exist in the tree the commit lands in? Three-valued:
#    RESOLVES / MISSING / UNCHECKABLE — MISSING is the only one that may ever
#    refuse a commit. Root is `--repo`, never instance_repo_root() —
#    a journey referent lives in whichever tree the commit is landing in. ────

def test_resolve_finish_line_present_resolves(tmp_path):
    _write_finish_line(tmp_path / "system" / "projects", "doctrine")
    assert (
        _resolve_finish_line(str(tmp_path), "doctrine", files=_TREE)
        == DirectionalResolution.RESOLVES
    )


def test_resolve_finish_line_project_dir_present_finish_line_absent_is_missing(tmp_path):
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)
    assert (
        _resolve_finish_line(str(tmp_path), "doctrine", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_finish_line_no_projects_root_is_uncheckable(tmp_path):
    assert (
        _resolve_finish_line(str(tmp_path), "doctrine", files=_TREE)
        == DirectionalResolution.UNCHECKABLE
    )


def test_resolve_finish_line_observed_incident_versioning_against_doctrine_only_tree(tmp_path):
    # 06962bb0's actual trailer: `Finish-line: versioning` in a tree whose only
    # project is `doctrine` — the incident this whole plan exists for.
    _write_finish_line(tmp_path / "system" / "projects", "doctrine")
    assert (
        _resolve_finish_line(str(tmp_path), "versioning", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_finish_line_token_with_dotdot_never_escapes_projects_dir(tmp_path):
    # A file that really exists one level above system/projects/ — proves
    # a `..` token can't be used to read it.
    (tmp_path / "system" / "projects").mkdir(parents=True)
    (tmp_path / "system" / "finish_line.md").write_text("# not a project\n")
    assert (
        _resolve_finish_line(str(tmp_path), "../", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_finish_line_token_with_slash_never_escapes_projects_dir(tmp_path):
    # A decoy finish_line.md sitting exactly where `../doctrine` would resolve to
    # (one level above system/projects/) — proves the containment check
    # catches it even when a real file sits at the escaped path.
    (tmp_path / "system" / "projects").mkdir(parents=True)
    _write_finish_line(tmp_path / "system", "doctrine")
    assert (
        _resolve_finish_line(str(tmp_path), "../doctrine", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_michi_declared_way_resolves(tmp_path):
    _write_michi(tmp_path / "system", ["sharpen-by-living", "nothing-unproven"])
    assert (
        _resolve_michi(str(tmp_path), "sharpen-by-living", files=_TREE)
        == DirectionalResolution.RESOLVES
    )


def test_resolve_michi_undeclared_way_is_missing(tmp_path):
    _write_michi(tmp_path / "system", ["sharpen-by-living"])
    assert (
        _resolve_michi(str(tmp_path), "not-a-real-way", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_michi_file_absent_is_uncheckable(tmp_path):
    assert (
        _resolve_michi(str(tmp_path), "sharpen-by-living", files=_TREE)
        == DirectionalResolution.UNCHECKABLE
    )


def test_resolve_michi_placeholder_with_no_ways_is_uncheckable_not_missing(tmp_path):
    # A fresh instance before kensaiapp-michi has run — every commit must
    # not be refused just because the Michi hasn't been declared yet.
    system_dir = tmp_path / "system"
    system_dir.mkdir(parents=True)
    (system_dir / "michi.md").write_text(
        "# 道 Michi — <instance>'s Way(s)\n\n"
        "> PLACEHOLDER — declare at instance setup.\n"
    )
    assert (
        _resolve_michi(str(tmp_path), "sharpen-by-living", files=_TREE)
        == DirectionalResolution.UNCHECKABLE
    )


def test_resolve_michi_real_stamped_placeholder_is_uncheckable_not_missing(tmp_path):
    # The placeholder a fresh instance ACTUALLY carries — `spawn_satellite.py`
    # stamps `core/templates/michi_template.md` into `system/michi.md`,
    # substituting `<instance>` and nothing else, so the template's own
    # example marker lands verbatim. It declares no Ways, so every referent
    # against it is UNCHECKABLE: an instance before `kensaiapp-michi` has run
    # must not have every commit refused.
    template = (Path(__file__).resolve().parents[3] / "templates" / "michi_template.md").read_text(
        encoding="utf-8"
    )
    system_dir = tmp_path / "system"
    system_dir.mkdir(parents=True)
    (system_dir / "michi.md").write_text(template.replace("<instance>", "kensaiapp-fresh"))
    assert (
        _resolve_michi(str(tmp_path), "sharpen-by-living", files=_TREE)
        == DirectionalResolution.UNCHECKABLE
    )


def test_resolve_michi_several_ways_each_slug_resolves(tmp_path):
    slugs = ["sharpen-by-living", "nothing-unproven", "production-grade", "fit-to-publish"]
    _write_michi(tmp_path / "system", slugs)
    for slug in slugs:
        assert (
            _resolve_michi(str(tmp_path), slug, files=_TREE)
            == DirectionalResolution.RESOLVES
        )


def test_resolve_michi_slug_only_in_prose_with_no_marker_is_missing(tmp_path):
    system_dir = tmp_path / "system"
    _write_michi(system_dir, ["sharpen-by-living"])
    with (system_dir / "michi.md").open("a") as fh:
        fh.write("\nSee also the mention of `nothing-unproven` in this prose, with no marker.\n")
    assert (
        _resolve_michi(str(tmp_path), "nothing-unproven", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_shukuba_bare_slug_at_root_resolves(tmp_path):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    _write_station(shukuba, "2026-08-24_x")
    assert (
        _resolve_shukuba(str(tmp_path), "x", files=_TREE)
        == DirectionalResolution.RESOLVES
    )


def test_resolve_shukuba_full_dated_stem_at_root_resolves(tmp_path):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    _write_station(shukuba, "2026-08-24_x")
    assert (
        _resolve_shukuba(str(tmp_path), "2026-08-24_x", files=_TREE)
        == DirectionalResolution.RESOLVES
    )


def test_resolve_shukuba_station_only_in_trail_resolves_the_close_case(tmp_path):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    _write_station(shukuba, "2026-08-24_x", lifecycle="trail")
    assert (
        _resolve_shukuba(str(tmp_path), "x", files=_TREE)
        == DirectionalResolution.RESOLVES
    )


def test_resolve_shukuba_station_only_in_parked_resolves_the_park_case(tmp_path):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    _write_station(shukuba, "2026-08-24_x", lifecycle="parked")
    assert (
        _resolve_shukuba(str(tmp_path), "x", files=_TREE)
        == DirectionalResolution.RESOLVES
    )


def test_resolve_shukuba_no_matching_station_is_missing(tmp_path):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    _write_station(shukuba, "2026-08-24_x")
    assert (
        _resolve_shukuba(str(tmp_path), "not-a-real-slug", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_shukuba_resolves_regardless_of_which_project_owns_it(tmp_path):
    # Existence, not ownership — the search spans every project.
    shukuba = tmp_path / "system" / "projects" / "some-other-project" / "journey" / "shukuba"
    _write_station(shukuba, "2026-08-24_x")
    assert (
        _resolve_shukuba(str(tmp_path), "x", files=_TREE)
        == DirectionalResolution.RESOLVES
    )


def test_resolve_shukuba_readme_at_root_is_never_a_station(tmp_path):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    shukuba.mkdir(parents=True)
    (shukuba / "README.md").write_text("placeholder\n")
    assert (
        _resolve_shukuba(str(tmp_path), "README", files=_TREE)
        == DirectionalResolution.MISSING
    )


@pytest.mark.parametrize("lifecycle", ["trail", "parked"])
def test_resolve_shukuba_readme_in_a_lifecycle_folder_is_never_a_station(tmp_path, lifecycle):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    _write_station(shukuba, "README", lifecycle=lifecycle)
    assert (
        _resolve_shukuba(str(tmp_path), "README", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_shukuba_instance_router_is_never_searched(tmp_path):
    # A file at system/shukuba/<token>.md and nowhere else — the router is
    # not searched; Shukuba: names a project's station only.
    router = tmp_path / "system" / "shukuba"
    router.mkdir(parents=True)
    (router / "x.md").write_text("# router station\n")
    (tmp_path / "system" / "projects").mkdir(parents=True)
    assert (
        _resolve_shukuba(str(tmp_path), "x", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_shukuba_project_with_no_shukuba_folder_is_skipped_not_raised(tmp_path):
    (tmp_path / "system" / "projects" / "bare-project").mkdir(parents=True)
    assert (
        _resolve_shukuba(str(tmp_path), "x", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_resolve_shukuba_no_projects_root_is_uncheckable(tmp_path):
    assert (
        _resolve_shukuba(str(tmp_path), "x", files=_TREE)
        == DirectionalResolution.UNCHECKABLE
    )


def test_resolve_shukuba_token_with_dotdot_or_slash_is_missing_not_a_read(tmp_path):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    _write_station(shukuba, "2026-08-24_x")
    assert (
        _resolve_shukuba(str(tmp_path), "../x", files=_TREE)
        == DirectionalResolution.MISSING
    )
    assert (
        _resolve_shukuba(
            str(tmp_path), "p/journey/shukuba/2026-08-24_x", files=_TREE
        )
        == DirectionalResolution.MISSING
    )


def test_resolve_shukuba_non_md_file_matching_the_token_is_missing(tmp_path):
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    shukuba.mkdir(parents=True)
    (shukuba / "x.txt").write_text("not a station\n")
    assert (
        _resolve_shukuba(str(tmp_path), "x", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_directional_refusal_none_when_unparseable():
    assert commit_directional_refusal(".", "Role: Developer", files=_TREE) is None


def test_directional_refusal_none_when_reading_not_a_referent(tmp_path):
    assert commit_directional_refusal(
        str(tmp_path), "Shukuba: none — x", files=_TREE
    ) is None


@pytest.mark.parametrize("directional", [
    "Shukuba: progress: check-names-invalid-metric-values",
    "Shukuba: aside: hygiene",
    "Shukuba: progress — x",
    "Finish-line: progress: defines the done",
    "Finish-line: aside: hygiene",
])
def test_directional_refusal_when_shukuba_or_finish_line_names_nothing(tmp_path, directional):
    # The 2026-10-24 tobiishi-open commit in a satellite wrote the first line,
    # and the panel could not place the change under its station. A Shukuba:
    # or Finish-line: line names its station or project before its reading.
    refusal = commit_directional_refusal(str(tmp_path), directional, files=_TREE)
    assert refusal is not None
    assert refusal.splitlines()[0].startswith(_REFUSAL_PREFIX)
    form = directional.split(":")[0]
    assert "names no " in refusal
    assert f"{form}: <" in refusal


def test_directional_refusal_shukuba_naming_nothing_names_the_finish_line_fallback(tmp_path):
    # A committer who wrote `Shukuba: aside:` may have no station open; the
    # refusal names the line doctrine gives that case, not only a station.
    refusal = commit_directional_refusal(
        str(tmp_path), "Shukuba: aside: hygiene", files=_TREE
    )
    assert "Finish-line: <project> — " in refusal
    finish_line_refusal = commit_directional_refusal(
        str(tmp_path), "Finish-line: aside: hygiene", files=_TREE
    )
    assert "With no station open" not in finish_line_refusal


@pytest.mark.parametrize("directional", [
    "Michi: aside: hygiene",
    "Finish-line: none — x",
])
def test_directional_refusal_none_for_the_forms_that_name_nothing_legally(tmp_path, directional):
    assert commit_directional_refusal(str(tmp_path), directional, files=_TREE) is None


def test_directional_refusal_none_when_resolves(tmp_path):
    _write_finish_line(tmp_path / "system" / "projects", "doctrine")
    assert commit_directional_refusal(
        str(tmp_path), "Finish-line: doctrine — progress: x", files=_TREE
    ) is None


def test_directional_refusal_none_when_uncheckable(tmp_path):
    # No system/projects/ at all — an external product repo.
    assert commit_directional_refusal(
        str(tmp_path), "Finish-line: doctrine — progress: x", files=_TREE
    ) is None


def test_directional_refusal_message_when_missing(tmp_path):
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)
    refusal = commit_directional_refusal(
        str(tmp_path), "Finish-line: versioning — progress: x", files=_TREE
    )
    assert refusal is not None
    assert refusal != ""


def test_directional_refusal_first_line_has_the_house_prefix(tmp_path):
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)
    refusal = commit_directional_refusal(
        str(tmp_path), "Finish-line: versioning — progress: x", files=_TREE
    )
    assert refusal.splitlines()[0].startswith(_REFUSAL_PREFIX)


def test_directional_refusal_finish_line_names_form_and_referent_and_path(tmp_path):
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)
    refusal = commit_directional_refusal(
        str(tmp_path), "Finish-line: versioning — progress: x", files=_TREE
    )
    assert "Finish-line" in refusal
    assert "versioning" in refusal
    assert "system/projects/versioning/finish_line.md" in refusal


def test_directional_refusal_michi_names_form_and_referent_and_path(tmp_path):
    _write_michi(tmp_path / "system", ["sharpen-by-living"])
    refusal = commit_directional_refusal(
        str(tmp_path), "Michi: not-a-real-way — serves: x", files=_TREE
    )
    assert refusal is not None
    assert "Michi" in refusal
    assert "not-a-real-way" in refusal
    assert "system/michi.md" in refusal


def test_directional_refusal_shukuba_names_form_referent_and_all_three_folders(tmp_path):
    (tmp_path / "system" / "projects" / "p").mkdir(parents=True)
    refusal = commit_directional_refusal(
        str(tmp_path), "Shukuba: not-a-real-slug — progress: x", files=_TREE
    )
    assert refusal is not None
    assert "Shukuba" in refusal
    assert "not-a-real-slug" in refusal
    assert "journey/shukuba" in refusal
    assert "trail" in refusal
    assert "parked" in refusal


def test_directional_refusal_never_says_directional_required_or_removable(tmp_path):
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)
    refusal = commit_directional_refusal(
        str(tmp_path), "Finish-line: versioning — progress: x", files=_TREE
    )
    lowered = refusal.lower()
    assert "required" not in lowered
    assert "remove" not in lowered


# ── what a link, a line ending or a name that leaves the tree does to the reads ──

def test_a_linked_projects_folder_is_followed(tmp_path):
    real = tmp_path / "elsewhere" / "projects"
    _write_finish_line(real, "tools")
    _write_station(real / "tools" / "journey" / "shukuba", "2026-08-24_x")
    (tmp_path / "system").mkdir()
    (tmp_path / "system" / "projects").symlink_to(real)
    assert (
        _resolve_finish_line(str(tmp_path), "tools", files=_TREE)
        == DirectionalResolution.RESOLVES
    )
    assert _resolve_shukuba(str(tmp_path), "x", files=_TREE) == DirectionalResolution.RESOLVES


def test_a_linked_project_folder_is_followed(tmp_path):
    real = tmp_path / "elsewhere" / "tools"
    _write_station(real / "journey" / "shukuba", "2026-08-24_x")
    (tmp_path / "system" / "projects").mkdir(parents=True)
    (tmp_path / "system" / "projects" / "tools").symlink_to(real)
    assert _resolve_shukuba(str(tmp_path), "x", files=_TREE) == DirectionalResolution.RESOLVES


def test_a_linked_michi_file_is_followed(tmp_path):
    _write_michi(tmp_path / "elsewhere", ["way-a"])
    (tmp_path / "system").mkdir()
    (tmp_path / "system" / "michi.md").symlink_to(tmp_path / "elsewhere" / "michi.md")
    assert _resolve_michi(str(tmp_path), "way-a", files=_TREE) == DirectionalResolution.RESOLVES
    assert _resolve_michi(str(tmp_path), "ghost", files=_TREE) == DirectionalResolution.MISSING


def test_a_michi_file_with_windows_line_endings_gives_its_ways(tmp_path):
    (tmp_path / "system").mkdir()
    (tmp_path / "system" / "michi.md").write_bytes(
        b"# Michi\r\n\r\n## Way 1 \xe2\x80\x94 a Way  (slug: `way-a`)\r\n\r\n"
    )
    assert _resolve_michi(str(tmp_path), "way-a", files=_TREE) == DirectionalResolution.RESOLVES
    assert _resolve_michi(str(tmp_path), "ghost", files=_TREE) == DirectionalResolution.MISSING


# ── where a project name may lead (I-7) and which folders are searched for a station (I-6) ──

def test_a_project_folder_linked_outside_projects_is_missing_though_its_finish_line_exists(
    tmp_path,
):
    outside = tmp_path / "outside"
    _write_finish_line(outside, "tools")
    (tmp_path / "system" / "projects").mkdir(parents=True)
    (tmp_path / "system" / "projects" / "tools").symlink_to(outside / "tools")
    assert (outside / "tools" / "finish_line.md").is_file()
    assert (
        _resolve_finish_line(str(tmp_path), "tools", files=_TREE)
        == DirectionalResolution.MISSING
    )


def test_a_project_name_that_leads_back_inside_projects_resolves(tmp_path):
    _write_finish_line(tmp_path / "system" / "projects", "tools")
    assert (
        _resolve_finish_line(str(tmp_path), "../projects/tools", files=_TREE)
        == DirectionalResolution.RESOLVES
    )


def test_a_station_in_a_subfolder_other_than_trail_and_parked_is_missing(tmp_path):
    _write_station(
        tmp_path / "system" / "projects" / "tools" / "journey" / "shukuba",
        "2026-08-24_x",
        lifecycle="archive",
    )
    assert _resolve_shukuba(str(tmp_path), "x", files=_TREE) == DirectionalResolution.MISSING
