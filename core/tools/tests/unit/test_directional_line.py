"""Tests of `kensai.domain.commit_builder.directional_line`: reading a `--directional` line."""

from __future__ import annotations

import pytest

from kensai.domain.commit_builder import directional_line
from kensai.domain.commit_builder.directional_line import (
    directional_referent,
    unnamed_referent_refusal,
)


# ── directional_referent — parse a --directional line into the one referent
#    that has to resolve, or None ("nothing to check here"). Pure — no
#    filesystem, no git. ────────────────────────────────────────────────────

def test_directional_referent_shukuba_with_progress():
    assert directional_referent(
        "Shukuba: commit-builder — progress: builds it"
    ) == ("Shukuba", "commit-builder")


def test_directional_referent_finish_line_with_progress():
    assert directional_referent(
        "Finish-line: tools — progress: x"
    ) == ("Finish-line", "tools")


def test_directional_referent_michi_with_serves():
    assert directional_referent(
        "Michi: sharpen-by-living — serves: x"
    ) == ("Michi", "sharpen-by-living")


def test_directional_referent_finish_line_none_is_not_a_referent():
    assert directional_referent("Finish-line: none — did a thing") is None


def test_directional_referent_michi_none_is_not_a_referent():
    assert directional_referent("Michi: none — did a thing") is None


def test_directional_referent_shukuba_none_is_not_a_referent():
    # Retired by `commit_format.md` in favour of `Finish-line:`; it names no referent.
    assert directional_referent(
        "Shukuba: none — sealed 2026-08-01_x"
    ) is None


def test_directional_referent_shukuba_bare_progress_is_not_a_referent():
    # No referent to resolve; `unnamed_referent_refusal` refuses the shape.
    assert directional_referent(
        "Shukuba: progress: sealed 2026-08-01_x"
    ) is None


def test_directional_referent_michi_aside_is_not_a_referent():
    assert directional_referent("Michi: aside: hygiene") is None


def test_directional_referent_shukuba_aside_is_not_a_referent():
    assert directional_referent("Shukuba: aside: parked") is None


def test_directional_referent_bare_reading_with_no_colon_is_not_a_referent():
    assert directional_referent("Shukuba: progress — x") is None


def test_directional_referent_role_trailer_is_not_a_directional():
    assert directional_referent("Role: Developer") is None


def test_directional_referent_merge_authorized_trailer_is_not_a_directional():
    assert directional_referent("Merge-Authorized: PM — x") is None


def test_directional_referent_empty_string():
    assert directional_referent("") is None


def test_directional_referent_shukuba_with_nothing_after_colon():
    assert directional_referent("Shukuba:") is None


def test_directional_referent_shukuba_colon_then_only_whitespace():
    assert directional_referent("Shukuba:    ") is None


def test_directional_referent_form_not_at_line_start_is_ignored():
    assert directional_referent("see Shukuba: x") is None


def test_directional_referent_tolerates_leading_whitespace():
    assert directional_referent(
        "  Shukuba: commit-builder — progress: builds it"
    ) == ("Shukuba", "commit-builder")


def test_directional_referent_dated_stem_returned_whole():
    assert directional_referent(
        "Shukuba: 2026-07-08_migrate-scripts-to-tools — progress: x"
    ) == ("Shukuba", "2026-07-08_migrate-scripts-to-tools")


@pytest.mark.parametrize("directional", ["Shukuba: Progress — x", "Finish-line: ASIDE — x"])
def test_directional_referent_reading_in_any_letter_case_is_not_a_referent(directional):
    assert directional_referent(directional) is None


def test_directional_skip_tokens_constant_is_progress_aside_serves():
    # Named module-level constant so this pins it directly, rather than only
    # through directional_referent's behaviour.
    assert directional_line._DIRECTIONAL_SKIP_TOKENS == frozenset(
        {"progress", "aside", "serves"}
    )


# ── unnamed_referent_refusal — the whole text it words, and when it says nothing ─

def test_unnamed_referent_refusal_text_for_a_shukuba_line():
    assert unnamed_referent_refusal("Shukuba: progress: x") == "\n".join([
        "commit_builder: refusing to commit — Shukuba: names no station: 'Shukuba: progress: x'.",
        "Write Shukuba: <YYYY-MM-DD>_<slug> — progress: <how>, or — aside: <why>.",
        "With no station open, write Finish-line: <project> — progress: <how>, "
        "or — aside: <why>, instead.",
    ])


def test_unnamed_referent_refusal_text_for_a_finish_line_line():
    assert unnamed_referent_refusal("Finish-line: aside: why") == "\n".join([
        "commit_builder: refusing to commit — Finish-line: names no project: "
        "'Finish-line: aside: why'.",
        "Write Finish-line: <project> — progress: <how>, or — aside: <why>.",
    ])


def test_unnamed_referent_refusal_is_none_for_michi_aside():
    assert unnamed_referent_refusal("Michi: aside: hygiene") is None


def test_unnamed_referent_refusal_is_none_for_a_line_that_names_its_referent():
    assert unnamed_referent_refusal("Shukuba: 2026-08-24_x — progress: y") is None


def test_unnamed_referent_refusal_is_none_for_a_line_that_is_no_directional():
    assert unnamed_referent_refusal("Role: Developer") is None


@pytest.mark.parametrize("directional", ["Shukuba: Progress: x", "Finish-line: ASIDE: x"])
def test_unnamed_referent_refusal_catches_a_reading_in_any_letter_case(directional):
    refusal = unnamed_referent_refusal(directional)
    assert refusal is not None
    assert f"{directional!r}." in refusal.splitlines()[0]
