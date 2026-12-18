"""The entries a consumer's `.claude/skills/` holds that are no journey seat's skill."""

from __future__ import annotations

import pytest

from kensai.domain.consumer_skills import consumer_skills_extras


def test_extras_leave_out_seat_names_and_dot_names():
    extras = consumer_skills_extras(
        ["seed-pick", "product-prd", ".hidden", "stray", ".DS_Store"], ["seed-pick", "other-seat"]
    )

    assert extras == ("product-prd", "stray")


def test_extras_come_back_in_utf8_byte_order():
    extras = consumer_skills_extras(["beta", "Zeta", "alpha", "épsilon"], [])

    assert extras == ("Zeta", "alpha", "beta", "épsilon")


@pytest.mark.parametrize(
    ("entry_names", "seat_skill_names"),
    [([], ["seed-pick"]), (["seed-pick", "seed-cut"], ["seed-cut", "seed-pick"]), ([".a"], [])],
)
def test_extras_of_nothing_is_the_empty_tuple(entry_names, seat_skill_names):
    assert consumer_skills_extras(entry_names, seat_skill_names) == ()
