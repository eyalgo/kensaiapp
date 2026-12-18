"""Tests of the item grammar: its parser and its check."""

from __future__ import annotations

import pytest

from kensai.domain.seed_items import Malformation, Tick, check_items, parse_items, with_box


def route(*lines):
    """A seed's text whose route section holds `lines`; the first of them is line 2."""
    return "\n".join(["## Stations — dynamic checklist", *lines]) + "\n"


def one(*lines):
    (item,) = parse_items(route(*lines))
    return item


def test_only_the_first_stations_section_holds_items():
    text = "\n".join([
        "- [ ] before — the route",
        "## Stations",
        "- [ ] inside — the route",
        "## Out",
        "- [ ] x — y",
        "## Stations again",
        "- [ ] later — route",
    ])

    assert [(item.line, item.name) for item in parse_items(text)] == [(3, "inside")]


@pytest.mark.parametrize(
    "text",
    ["", "# A seed\n- [ ] a — b\n", "### Stations\n- [ ] a — b\n", "## Stations\n\n## Out\n"],
)
def test_a_seed_with_no_route_item_gives_nothing(text):
    assert parse_items(text) == []


def test_every_box_line_starts_an_item_whatever_its_indent():
    items = parse_items(route("- [ ] a — b", "  - [ ] 4↳. **product-uxd** — author", "\t- [x] c"))

    assert [(item.line, item.slug) for item in items] == [(2, "a"), (3, "product-uxd"), (4, "c")]
    assert items[0].lines == ("- [ ] a — b",)


@pytest.mark.parametrize("line", ["- [] a — b", "- [xx] a — b", "-[ ] a — b", "[ ] a — b"])
def test_a_line_without_a_one_character_box_after_a_marker_starts_no_item(line):
    assert parse_items(route(line)) == []


@pytest.mark.parametrize(
    "line",
    ["* [ ] slug — clause", "+ [x] slug — clause", "-  [ ] slug — clause",
     "-\t[ ] slug — clause", "  * [ ] slug — clause"],
)
def test_another_list_marker_starts_an_item_malformed_f(line):
    item = one(line)

    assert (item.slug, item.clause) == ("slug", "clause")
    assert item.malformations == (Malformation.OTHER_MARKER,)


@pytest.mark.parametrize(
    ("box", "tick"),
    [(" ", Tick.OPEN), ("x", Tick.TICKED), ("~", Tick.WITHDRAWN), ("X", None), ("-", None)],
)
def test_tick_is_read_from_the_box_character(box, tick):
    item = one(f"- [{box}] slug — clause")

    assert (item.box, item.tick) == (box, tick)
    assert item.malformations == (() if tick else (Malformation.UNKNOWN_BOX,))


def test_an_item_takes_continuation_lines_and_inner_blank_lines():
    items = parse_items(route(
        "- [ ] a — b", "  more", "", "\tafter a blank", "", "", "first column", "  orphan",
        "- [ ] c — d", "",
    ))

    assert items[0].lines == ("- [ ] a — b", "  more", "", "\tafter a blank")
    assert items[1].lines == ("- [ ] c — d",)
    assert [item.line for item in items] == [2, 10]


def test_the_next_item_ends_the_one_above_it():
    items = parse_items(route("- [ ] a — b", "  * [ ] c — d", "    its own"))

    assert [item.lines for item in items] == [
        ("- [ ] a — b",), ("  * [ ] c — d", "    its own"),
    ]


@pytest.mark.parametrize(
    ("lines", "name", "clause"),
    [
        (["- [ ] slug — the clause"], "slug", "the clause"),
        (["- [ ] a name that", "  wraps — the", "  clause"], "a name that wraps", "the clause"),
        (["- [x] slug —", "      the clause"], "slug", "the clause"),
        (["- [ ] slug", "  — the clause"], "slug", "the clause"),
        (["- [ ] one — two — three"], "one", "two — three"),
        (["- [ ] a—b —c d— e — f"], "a—b —c d— e", "f"),
        (["- [ ] slug"], "slug", None),
        (["- [ ] slug", "", "  note — with a dash"], "slug", None),
    ],
)
def test_name_and_clause_split_at_the_first_spaced_em_dash(lines, name, clause):
    item = one(*lines)

    assert (item.name, item.clause) == (name, clause)


def test_note_is_the_lines_after_the_first_blank():
    item = one("- [ ] slug — the", "  clause", "", "  > a note", "", "  > goes on")

    assert item.clause == "the clause"
    assert item.note == "  > a note\n\n  > goes on"
    assert one("- [ ] slug — clause", "  more").note is None


@pytest.mark.parametrize(
    ("name", "slug"),
    [
        ("the-item-grammar-has-one-owner", "the-item-grammar-has-one-owner"),
        ("**name-the-journey**", "name-the-journey"),
        ("`fenced`", "fenced"),
        ("1. **product-prd**", "product-prd"),
        ("1a. layer", "layer"),
        ("4↳. **product-uxd**", "product-uxd"),
        ("**2. `the-overlay`**", "the-overlay"),
        ("`**12. wrapped**`", "wrapped"),
        ("1. 2. twice", "twice"),
        ("**4. Rule …**", None),
        ("4. **EXPERIENCE**", None),
        ("**design run**", None),
        ("a-live-run (run …)", None),
        ("1a. **The doctrine layer**", None),
        ("-opens-with-a-dash", None),
        ("**", None),
        ("`", None),
        ("****", None),
        ("1.no-space", None),
    ],
)
def test_slug_from_name(name, slug):
    item = one(f"- [ ] {name} — clause")

    assert (item.name, item.slug) == (name, slug)
    assert item.malformations == ()


@pytest.mark.parametrize(
    ("lines", "cases"),
    [
        (["- [X] done-one — clause"], [Malformation.UNKNOWN_BOX]),
        (["- [ ]"], [Malformation.NOTHING_AFTER_BOX]),
        (["- [ ]   ", "  slug — clause"], [Malformation.NOTHING_AFTER_BOX]),
        (["- [x]done-one — clause"], [Malformation.NO_SPACE_AFTER_BOX]),
        (["- [ ] — a clause with no name"], [Malformation.NO_NAME]),
        (["- [ ] next-one —", ""], [Malformation.NO_CLAUSE]),
        (["* [ ] next-one — clause"], [Malformation.OTHER_MARKER]),
        (["* [X]— "], [
            Malformation.UNKNOWN_BOX, Malformation.NO_SPACE_AFTER_BOX, Malformation.NO_NAME,
            Malformation.NO_CLAUSE, Malformation.OTHER_MARKER,
        ]),
        (["- [ ] bare-slug"], []),
        (["- [ ]\tslug — clause"], []),
        (["- [ ] slug — clause", ""], []),
        (["- [ ] slug — clause\r"], []),
        (["- [ ]\r"], [Malformation.NOTHING_AFTER_BOX]),
    ],
)
def test_each_malformed_case(lines, cases):
    assert one(*lines).malformations == tuple(cases)


def test_check_items_returns_exactly_the_malformed_ones():
    text = route("- [ ] a — b", "- [X] c — d", "- [x] e", "- [ ]")

    assert [(item.line, item.malformations) for item in check_items(text)] == [
        (3, (Malformation.UNKNOWN_BOX,)),
        (5, (Malformation.NOTHING_AFTER_BOX,)),
    ]
    assert check_items(route("- [ ] a — b")) == []


def test_line_numbers_count_newlines_only():
    items = parse_items(route("- [ ] a — b\x0c\x85 c\rd", "- [ ] e — f"))

    assert [item.line for item in items] == [2, 3]


@pytest.mark.parametrize(
    "text",
    ["", "## Stations", "## Stations\r\n- [ ] a — b\r\n\r\n", "## Stations\n<!-- never closed\n",
     "## Stations\n- [\n- ]\n- [[]\n- []]\n]\n", "## Stations\n  \n\t\n- [ ] —"],
)
def test_parse_items_never_raises(text):
    assert isinstance(parse_items(text), list)


def _one_item(first_line):
    return parse_items(f"## Stations\n\n{first_line}\n")[0]


def test_with_box_ticks_an_open_item():
    assert with_box(_one_item("- [ ] a — c"), "x") == "- [x] a — c"


def test_with_box_opens_a_ticked_indented_item():
    assert with_box(_one_item("  - [x] a — c"), " ") == "  - [ ] a — c"


def test_with_box_keeps_another_marker():
    assert with_box(_one_item("* [ ] a — c"), "x") == "* [x] a — c"


def test_with_box_keeps_every_other_character_a_carriage_return_included():
    item = _one_item("- [ ] a — see [ ] below\r")
    assert with_box(item, "x") == "- [x] a — see [ ] below\r"


@pytest.mark.parametrize("box", ["", "xx"])
def test_with_box_refuses_a_box_that_is_not_one_character(box):
    with pytest.raises(ValueError):
        with_box(_one_item("- [ ] a — c"), box)
