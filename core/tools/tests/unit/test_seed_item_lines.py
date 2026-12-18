"""Tests of the parser and the check over the shared set of item lines."""

from __future__ import annotations

import pytest

from kensai.domain.seed_items import Malformation, Tick, check_items, parse_items
from testing.seed_item_lines import COPIED_FROM_A_SEALED_SEED, SHARED_ITEMS, WRITTEN_FOR_THE_SET

COPIED = [item for item in SHARED_ITEMS if item.source == COPIED_FROM_A_SEALED_SEED]


def route(text):
    return f"## Stations\n{text}\n"


@pytest.mark.parametrize("shared", SHARED_ITEMS)
def test_the_parser_reads_every_shared_item_as_expected(shared):
    (item,) = parse_items(route(shared.text))

    assert "\n".join(item.lines) == shared.text.rstrip()
    assert (item.tick, item.name, item.slug, item.clause, item.note, item.malformations) == (
        shared.tick, shared.name, shared.slug, shared.clause, shared.note, shared.malformations,
    )


@pytest.mark.parametrize("shared", SHARED_ITEMS)
def test_check_items_returns_exactly_the_malformed_shared_items(shared):
    returned = [item.malformations for item in check_items(route(shared.text))]

    assert returned == ([shared.malformations] if shared.malformations else [])


@pytest.mark.parametrize(
    "has_the_form",
    [
        pytest.param(lambda s: "\n  " in s.text, id="wrapped"),
        pytest.param(lambda s: s.name.startswith("**"), id="bold-name"),
        pytest.param(lambda s: s.name.startswith("1. **"), id="numbered-bold-name"),
        pytest.param(lambda s: s.note is not None, id="note"),
        pytest.param(lambda s: s.text.split("\n")[0].endswith("—"), id="dash-ends-the-line"),
        pytest.param(lambda s: s.tick is Tick.WITHDRAWN, id="withdrawn"),
    ],
)
def test_the_set_holds_the_six_named_forms_copied_from_seeds(has_the_form):
    assert any(has_the_form(item) for item in COPIED)


def test_every_item_is_marked_copied_or_written_and_names_no_seed():
    # A file under core names no seed and no path into a project: the owner's ruling of
    # 2026-08-31, held by `test_check_vendor_neutrality.py`. Where a copy came from is found by
    # the instance's own check in `system/tests/`, not written here.
    sources = {item.source for item in SHARED_ITEMS}

    assert sources == {COPIED_FROM_A_SEALED_SEED, WRITTEN_FOR_THE_SET}


@pytest.mark.parametrize("case", Malformation)
def test_each_malformed_case_has_a_written_item(case):
    assert any(
        item.source == WRITTEN_FOR_THE_SET and item.malformations == (case,)
        for item in SHARED_ITEMS
    )
