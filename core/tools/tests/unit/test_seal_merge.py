"""Which change a merge subject says was sealed to `main`."""

from __future__ import annotations

import pytest

from kensai.domain.seal_merge import sealed_key

KEY = "2026-12-17_one-change"


@pytest.mark.parametrize(
    "subject",
    [f"merge: {KEY} → main", f"merge: {KEY} → main — the change, in words — and more"],
)
def test_a_seal_merge_names_its_change(subject):
    assert sealed_key(subject) == KEY


@pytest.mark.parametrize(
    "subject",
    [
        f"merge: main → {KEY} — take main's advance",
        f"merge: {KEY}__audit-qa → {KEY} — audit findings",
        f"merge: {KEY} → maintenance",
        f"merge: {KEY} → main, in words",
        f"tools: merge: {KEY} → main",
        f"developer: {KEY} — implementation complete",
        "",
    ],
)
def test_any_other_subject_names_none(subject):
    assert sealed_key(subject) is None
