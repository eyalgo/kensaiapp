"""Tests of `kensai.domain.commit_builder.directional_check`, over a checked mock of `ReferentTree`.

The file's name carries its subject because pytest allows one file named `test_directional_check.py`
in a run, and the integration one has it. The unreadable folder and file are tested through the
mock, because `root` ignores a `chmod` and the gate runs as `root`.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

from kensai.domain.commit_builder.directional_check import (
    DirectionalResolution,
    _resolve_michi,
    _resolve_shukuba,
    commit_directional_refusal,
)
from kensai.ports.referent_tree import ReferentTree

_REPO = "/repo"
_PROJECTS = Path(_REPO) / "system" / "projects"
_MICHI = Path(_REPO) / "system" / "michi.md"
_SHUKUBA = _PROJECTS / "p" / "journey" / "shukuba"
_PREFIX = "commit_builder: refusing to commit —"


def _tree(*, directories=(), files=(), listings=None, texts=None):
    """A checked mock of the port, answering from what it is told is there. A path is its own
    resolved form. A listing or a text that is an exception is raised instead of returned."""
    listings = listings or {}
    texts = texts or {}
    tree = create_autospec(ReferentTree, spec_set=True, instance=True)

    def names(directory):
        listing = listings[directory]
        if isinstance(listing, Exception):
            raise listing
        return listing

    def read_text(path):
        text = texts[path]
        if isinstance(text, Exception):
            raise text
        return text

    tree.is_directory.side_effect = lambda path: path in directories
    tree.is_file.side_effect = lambda path: path in files
    tree.resolved.side_effect = lambda path: path
    tree.names.side_effect = names
    tree.read_text.side_effect = read_text
    return tree


def _station_tree(*, trail, parked=()):
    """One project `p` whose `trail/` lists as `trail` and whose `parked/` holds `parked`."""
    return _tree(
        directories={_PROJECTS, _PROJECTS / "p", _SHUKUBA, _SHUKUBA / "trail", _SHUKUBA / "parked"},
        listings={
            _PROJECTS: ["p"],
            _SHUKUBA: ["2026-08-24_open.md"],
            _SHUKUBA / "trail": trail,
            _SHUKUBA / "parked": list(parked),
        },
    )


# ── the refusal's whole text, for each of the three forms ──────────────────────

def test_refusal_text_for_a_missing_finish_line_referent():
    tree = _tree(directories={_PROJECTS})
    assert commit_directional_refusal(
        _REPO, "Finish-line: ghost — progress: x", files=tree
    ) == "\n".join([
        f"{_PREFIX} Finish-line: 'ghost' does not resolve.",
        "Looked in system/projects/ghost/finish_line.md — not found.",
        "Ways out: check the project name is spelled correctly, or use one of the names under "
        "system/projects/.",
    ])


def test_refusal_text_for_a_missing_michi_referent():
    tree = _tree(
        files={_MICHI},
        texts={_MICHI: "## Way 1 — a Way  (slug: `declared`)\n"},
    )
    assert commit_directional_refusal(
        _REPO, "Michi: ghost — serves: x", files=tree
    ) == "\n".join([
        f"{_PREFIX} Michi: 'ghost' does not resolve.",
        'Looked in system/michi.md, for a "(slug: `ghost`)" entry — not found.',
        "Ways out: check the slug is spelled correctly, or use one of the Ways declared in "
        "system/michi.md.",
    ])


def test_refusal_text_for_a_missing_shukuba_referent():
    tree = _station_tree(trail=[])
    assert commit_directional_refusal(
        _REPO, "Shukuba: ghost — progress: x", files=tree
    ) == "\n".join([
        f"{_PREFIX} Shukuba: 'ghost' does not resolve.",
        "Looked in every project's journey/shukuba/ (its open root), journey/shukuba/trail/, "
        "and journey/shukuba/parked/ — not found.",
        "Ways out: check the station slug is spelled correctly — trail/ and parked/ were searched "
        "too, so a genuinely closed or parked station should already have matched — or open the "
        "station first.",
    ])


# ── a folder that exists and cannot be listed holds no station, and the search goes on ─

def test_a_station_folder_whose_listing_raises_permission_error_holds_no_station():
    tree = _station_tree(trail=PermissionError("closed"))
    assert _resolve_shukuba(_REPO, "closed-one", files=tree) == DirectionalResolution.MISSING


def test_a_station_in_another_folder_still_resolves_when_one_folder_cannot_be_listed():
    tree = _station_tree(trail=PermissionError("closed"), parked=["2026-08-24_parked-one.md"])
    assert _resolve_shukuba(_REPO, "parked-one", files=tree) == DirectionalResolution.RESOLVES


def test_a_name_found_nowhere_is_missing_when_a_folder_cannot_be_listed():
    tree = _station_tree(trail=PermissionError("closed"), parked=["2026-08-24_parked-one.md"])
    assert _resolve_shukuba(_REPO, "nowhere", files=tree) == DirectionalResolution.MISSING


# ── a system/michi.md that cannot be read leaves a Michi: line unchecked ───────

def test_a_michi_file_whose_read_raises_permission_error_leaves_the_line_unchecked():
    tree = _tree(files={_MICHI}, texts={_MICHI: PermissionError("closed")})
    assert _resolve_michi(_REPO, "ghost", files=tree) == DirectionalResolution.UNCHECKABLE
    assert commit_directional_refusal(_REPO, "Michi: ghost — serves: x", files=tree) is None


def test_a_michi_file_whose_read_raises_is_a_directory_error_leaves_the_line_unchecked():
    tree = _tree(texts={_MICHI: IsADirectoryError("a folder")})
    assert _resolve_michi(_REPO, "ghost", files=tree) == DirectionalResolution.UNCHECKABLE
    assert commit_directional_refusal(_REPO, "Michi: ghost — serves: x", files=tree) is None
