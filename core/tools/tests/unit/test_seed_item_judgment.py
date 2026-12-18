"""Tests of which items of one committed seed the commit refuses."""

from __future__ import annotations

import pytest

from kensai.domain.seed_item_judgment import RefusedItem, judge_seed, stamped_items
from kensai.domain.seed_items import Malformation

TEMPLATE = "\n".join([
    "## Stations",
    "- [ ] 1. **product-prd** — author <project>'s PRD, run through",
    "  `<CORE>/launchers/skill/launcher.sh product-prd <project>`.",
    "",
    "  > A note about <project>.",
    "",
])
NO_STAMP = stamped_items([])
STAMPED = stamped_items([TEMPLATE])
BOLD = "- [ ] **name-the-journey** — one owner for the concepts"


def seed(*items):
    return "\n".join(["# Seed", "", "## Stations", *items, ""])


def judge(item, *counterparts, stamped=NO_STAMP):
    return judge_seed(seed(item), [seed(c) for c in counterparts], stamped)


def test_a_new_seed_has_every_item_judged():
    refused = judge_seed(seed(BOLD, "- [ ] fine — x", BOLD + " too"), [], NO_STAMP)

    assert [item.line for item in refused] == [4, 6]


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(BOLD, BOLD, id="unchanged"),
        pytest.param(BOLD, BOLD.replace("[ ]", "[x]"), id="ticked"),
        pytest.param("- [X] odd — x", "- [X] odd — x", id="malformed-unchanged"),
        pytest.param("* [ ] odd — x", "* [x] odd — x", id="other-marker-ticked"),
    ],
)
def test_an_item_on_disk_passes_whatever_its_form(before, after):
    assert judge(after, before) == []


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(BOLD.replace("[ ]", "[x]"), BOLD, id="untick"),
        pytest.param("- [ ] slug — clause", "- [~] slug — clause", id="withdraw"),
        pytest.param("- [ ] **a** — [ ] x", "- [x] **a** — [x] x", id="a-second-box-changed"),
    ],
)
def test_untick_and_withdraw_are_judged(before, after):
    assert len(judge(after, before)) == 1


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param(BOLD, BOLD + ", reworded", id="clause"),
        pytest.param(BOLD + "\n  and more", BOLD + "\n  and less", id="continuation-line"),
    ],
)
def test_a_reworded_item_is_judged(before, after):
    assert len(judge(after, before)) == 1


@pytest.mark.parametrize(
    "item",
    [
        "- [ ] a-new-station — reaches X",
        "- [ ] a-new-station",
        "- [ ] a-new-station   ",
        "- [x] `a-new-station` — reaches X",
        "  - [ ]\ta-new-station — reaches X",
        "- [ ] a-new-station — reaches X\r",
        "- [ ] a-new-station — reaches\n  X",
    ],
)
def test_a_well_formed_readable_added_item_passes(item):
    assert judge(item) == []


@pytest.mark.parametrize(
    ("item", "box"),
    [
        pytest.param("- [ ] a-station —\n  the clause", " ", id="dash-at-end"),
        pytest.param(BOLD, " ", id="bold-name"),
        pytest.param("- [ ] 1. **product-prd** — author it", " ", id="numbered-bold-name"),
        pytest.param("- [~] a-station — x", "~", id="withdrawn"),
        pytest.param("- [ ] a-station (run 1) — x", " ", id="words-after-the-slug"),
    ],
)
def test_an_item_open_cannot_read_is_refused(item, box):
    assert judge(item) == [RefusedItem(line=4, box=box, malformations=(), unreadable_by_open=True)]


@pytest.mark.parametrize("break_", ["\x0c", "\x85", " ", "\r"])
def test_a_line_break_open_sees_inside_the_first_line_is_refused(break_):
    (refused,) = judge(f"- [ ] slug —{break_} clause")

    assert refused.unreadable_by_open


def test_a_malformed_unreadable_item_carries_both():
    assert judge("- [X] a-new-station — reaches X") == [
        RefusedItem(
            line=4, box="X", malformations=(Malformation.UNKNOWN_BOX,), unreadable_by_open=True
        )
    ]


def test_a_malformed_item_with_a_readable_first_line_is_refused():
    # The dash is on the second line, so `open.py` reads the first and the grammar still refuses.
    assert judge("- [ ] a-station\n  —") == [
        RefusedItem(
            line=4, box=" ", malformations=(Malformation.NO_CLAUSE,), unreadable_by_open=False
        )
    ]


@pytest.mark.parametrize("box", ["[ ]", "[x]"])
def test_a_stamped_item_passes_filled_open_or_ticked(box):
    filled = "\n".join([
        f"- {box} 1. **product-prd** — author demo's PRD, run through",
        "  `/somewhere/launchers/skill/launcher.sh product-prd demo`.",
        "",
        "  > A note about demo.",
    ])

    assert judge(filled, stamped=STAMPED) == []


@pytest.mark.parametrize(
    "item",
    [
        pytest.param("- [ ] 1. **product-prd** — author the PRD first", id="reworded"),
        pytest.param(
            "- [ ] 1. **product-prd** — author demo's PRD, run through\n"
            "  `<CORE>/launchers/skill/launcher.sh product-prd demo`.",
            id="shortened",
        ),
        pytest.param(
            "- [ ] 1. **product-prd** — author a long\n  name's PRD, run through\n"
            "  `x/launchers/skill/launcher.sh product-prd demo`.\n\n  > A note about demo.",
            id="a-placeholder-over-two-lines",
        ),
        pytest.param(
            "- [~] 1. **product-prd** — author demo's PRD, run through\n"
            "  `x/launchers/skill/launcher.sh product-prd demo`.\n\n  > A note about demo.",
            id="withdrawn",
        ),
    ],
)
def test_a_reworded_or_shortened_stamped_item_is_judged(item):
    assert len(judge(item, stamped=STAMPED)) == 1


def test_counterparts_from_several_bases_each_count():
    other = "- [ ] **another** — x"

    assert judge_seed(seed(BOLD, other), [seed(BOLD), seed(other)], NO_STAMP) == []


def test_removed_items_and_a_seed_with_no_route_refuse_nothing():
    assert judge_seed(seed(), [seed(BOLD)], NO_STAMP) == []
    assert judge_seed("# Seed\n\n" + BOLD + "\n", [], NO_STAMP) == []
