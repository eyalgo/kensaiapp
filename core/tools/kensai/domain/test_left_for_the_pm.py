"""Tests of cutting a report's left lines, deciding their states and rendering the new part."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import pytest

from kensai.domain.acceptance_record import AcceptanceRecord, NotARecord, RecordJudgement
from kensai.domain.left_for_the_pm import (
    GatheredRecord,
    LeftLine,
    UnreadableRecord,
    left_for_the_pm_blocks,
    left_lines,
    printable_path,
)

HEADING = "## Left for the PM"
JUDGED = date(2026, 12, 3)
P = "p/security-report.md"
Q = "q/security-report.md"


def section(*lines: str) -> str:
    return "\n".join([HEADING, "", *lines]) + "\n"


def taken(
    path: str,
    *,
    report: str = P,
    line: int = 8,
    until: date = date(2027, 1, 1),
    when: date = date(2026, 11, 1),
    who: str = "A Person",
) -> GatheredRecord:
    record = AcceptanceRecord(who, when, until, report, line)
    return GatheredRecord(path, RecordJudgement(record, (), None), None)


def rendered(
    reports: Sequence[tuple[str, Sequence[LeftLine]]] = (),
    records: Sequence[GatheredRecord] = (),
    judged_on: date = JUDGED,
) -> str:
    blocks = left_for_the_pm_blocks(judged_on, reports, records)
    return "\n\n".join("\n".join(lines) for lines in blocks)


def entries(text: str) -> list[str]:
    """The state lines under `## Left for the PM`."""
    body = text.split("## Acceptance records not taken")[0]
    return [line for line in body.split("\n") if line.startswith("- ")]


def not_taken(text: str) -> list[str]:
    return text.split("## Acceptance records not taken\n\n")[1].split("\n")


ONE_LINE = [(P, [LeftLine(8, "words")])]


# --- cutting -----------------------------------------------------------------------------------


def test_a_bullet_with_its_continuation_is_one_left_line():
    text = "# Security report\n\nSecurity: clean\n\n## Scanners\n\nx\n" + section(
        "- The dependency audit did not run: …",
        "  so none ran.",
        "",
        "Nothing else is left: …",
    )
    heading_number = text.split("\n").index(HEADING) + 1

    assert left_lines(text) == (
        LeftLine(heading_number + 2, "- The dependency audit did not run: … so none ran."),
        LeftLine(heading_number + 5, "Nothing else is left: …"),
    )


def test_the_numbers_count_from_one_by_line_feeds_alone():
    text = "a\r b c\n" + HEADING + "\nfirst\n"

    assert left_lines(text) == (LeftLine(3, "first"),)


def test_an_indented_first_line_begins_a_left_line():
    assert left_lines(section("  indented text", "  more")) == (
        LeftLine(3, "indented text more"),
    )


def test_an_indented_line_after_a_blank_one_still_continues():
    assert left_lines(section("- a", "", "  b")) == (LeftLine(3, "- a b"),)


def test_a_left_line_may_open_with_either_bullet_or_none():
    assert [line.text for line in left_lines(section("- a", "* b", "c"))] == ["- a", "* b", "c"]


@pytest.mark.parametrize("heading", ["# Next", "## Next"])
def test_the_section_ends_at_a_first_or_second_level_heading_only(heading):
    text = section("- a", "### inside", heading, "- after")

    assert [line.text for line in left_lines(text)] == ["- a", "### inside"]


def test_only_the_exact_heading_opens_a_section():
    assert left_lines(f"{HEADING}   \t\n- a\n") == (LeftLine(2, "- a"),)
    for other in ("## Left for the PM now", " ## Left for the PM", "### Left for the PM"):
        assert left_lines(f"{other}\n- a\n") == ()
    assert left_lines("# Security report\n\n- a\n") == ()


def test_two_sections_give_the_lines_of_both():
    text = section("- a") + section("- b") + "## Other\n- x\n" + section("- c")

    assert [line.text for line in left_lines(text)] == ["- a", "- b", "- c"]


@pytest.mark.parametrize("word", ["none", "None ", "  NONE"])
def test_a_section_reading_none_leaves_nothing(word):
    assert left_lines(section("", word, "", "## Next", "- x")) == ()


def test_none_is_judged_for_each_section_alone():
    assert [line.text for line in left_lines(section("none") + section("- a"))] == ["- a"]


@pytest.mark.parametrize(
    ("lines", "texts"),
    [
        (("none", "- a"), ["none", "- a"]),
        (("None.",), ["None."]),
        (("- none",), ["- none"]),
        (("none", "  but one"), ["none but one"]),
    ],
)
def test_none_beside_another_line_or_with_a_period_is_listed(lines, texts):
    assert [line.text for line in left_lines(section(*lines))] == texts


def test_a_crlf_report_cuts_like_any_other():
    crlf = section("- a", "  b", "", "- c").replace("\n", "\r\n")

    assert left_lines(crlf) == (LeftLine(3, "- a b"), LeftLine(6, "- c"))
    assert left_lines(section("none").replace("\n", "\r\n")) == ()


def test_a_tab_and_line_breaks_in_a_left_line_print_as_single_spaces():
    assert left_lines(section("- a\tb\rc d  ")) == (LeftLine(3, "- a b c d"),)


def test_a_line_of_whitespace_alone_is_blank_wherever_it_stands():
    # The guide: blank lines, lines of whitespace alone included, are ignored wherever they stand.
    assert left_lines(section("  \t", "- a", "   ", "  b")) == (LeftLine(4, "- a b"),)
    assert left_lines(section(" \t ")) == ()


@pytest.mark.parametrize(
    "text",
    [f"{HEADING}\n## Next\n- x\n", f"{HEADING}\n", f"{HEADING}\n\n   \n# Next\n- x\n"],
    ids=["heading-follows", "report-ends", "blank-lines-only"],
)
def test_a_section_with_no_nonblank_line_leaves_nothing(text):
    assert left_lines(text) == ()


# --- states ------------------------------------------------------------------------------------


def test_three_lines_show_the_three_states_and_the_counts_match():
    reports = [(P, [LeftLine(8, "one"), LeftLine(9, "two"), LeftLine(10, "three")])]
    records = [
        taken("system/a", line=9, until=date(2026, 12, 3)),
        taken("system/b", line=10, until=date(2026, 12, 2)),
    ]

    text = rendered(reports, records)

    assert entries(text) == [
        f"- `{P}` line 8 — not accepted",
        f"- `{P}` line 9 — accepted by A Person on 2026-11-01, until 2026-12-03 — `system/a`",
        f"- `{P}` line 10 — lapsed after 2026-12-02, accepted by A Person on 2026-11-01"
        " — `system/b`",
    ]
    assert "Lines: 3 left, 1 accepted, 1 lapsed, 1 not accepted\n" in text
    assert "Acceptance records: 2 read, 0 not taken" in text
    assert not_taken(text) == ["none"]


def test_when_decides_no_state():
    records = [taken("r", when=date(2026, 12, 10), until=date(2027, 1, 1))]

    assert " — accepted by " in entries(rendered(ONE_LINE, records))[0]


def test_a_record_covers_only_the_line_it_names():
    reports = [(P, [LeftLine(8, "same words")]), (Q, [LeftLine(8, "same words")])]
    records = [taken("other-line", line=9), taken("other-report", report=Q)]

    text = rendered(reports, records)

    assert entries(text) == [
        f"- `{P}` line 8 — not accepted",
        f"- `{Q}` line 8 — accepted by A Person on 2026-11-01, until 2027-01-01"
        " — `other-report`",
    ]
    assert not_taken(text) == ["- `other-line` — names no line the commit leaves"]
    assert "Acceptance records: 2 read, 1 not taken" in text


def test_a_record_in_force_wins_over_a_lapsed_one():
    records = [
        taken("lapsed", until=date(2026, 12, 1)),
        taken("in-force", until=date(2026, 12, 20)),
    ]

    for order in (records, records[::-1]):
        text = rendered(ONE_LINE, order)
        assert entries(text)[0].endswith("until 2026-12-20 — `in-force`")
        assert not_taken(text) == ["none"]


def test_between_lapsed_records_the_latest_until_is_named():
    records = [taken("a", until=date(2026, 11, 2)), taken("b", until=date(2026, 12, 1))]

    assert entries(rendered(ONE_LINE, records))[0].startswith(
        f"- `{P}` line 8 — lapsed after 2026-12-01, "
    )


def test_the_latest_until_is_named_and_an_equal_one_goes_to_the_first_path_by_bytes():
    # As code points the surrogate (U+DCF0) sorts before U+FFFD; as bytes 0xf0 sorts after 0xef.
    surrogate = b"r\xf0".decode("utf-8", "surrogateescape")
    later = [taken("a", until=date(2026, 12, 20)), taken("z", until=date(2027, 1, 10))]
    tied = [taken(surrogate), taken("r￮"), taken("s")]

    for order in (later, later[::-1]):
        assert entries(rendered(ONE_LINE, order))[0].endswith("until 2027-01-10 — `z`")
    for order in (tied, tied[::-1]):
        assert entries(rendered(ONE_LINE, order))[0].endswith(" — `r￮`")


def test_a_record_path_with_a_non_utf8_byte_or_a_line_break_prints_replaced():
    byte = b"r\xff\n".decode("utf-8", "surrogateescape")
    report = b"p\xfe\r/security-report.md".decode("utf-8", "surrogateescape")
    refused = GatheredRecord(byte + "x", None, UnreadableRecord.SYMBOLIC_LINK)

    text = rendered([(report, [LeftLine(8, "w")])], [taken(byte, report=P), taken(byte), refused])

    text.encode("utf-8")
    assert printable_path(byte) == "r��"
    assert printable_path(report) == "p��/security-report.md"
    assert entries(text)[0] == "- `p��/security-report.md` line 8 — not accepted"
    assert "- `r��x` — a symbolic link" in text
    covered = rendered(ONE_LINE, [taken(byte), taken(byte + "b")])
    covered.encode("utf-8")
    assert entries(covered)[0].endswith(" — `r��`")


def test_each_record_not_taken_is_listed_with_its_reason():
    refusals = RecordJudgement(None, ("who is missing", "until is missing"), None)
    records = [
        GatheredRecord("e", refusals, None),
        GatheredRecord("d", RecordJudgement(None, (), NotARecord.NOT_UTF8), None),
        GatheredRecord("c", RecordJudgement(None, (), NotARecord.NOT_IN_FORM), None),
        GatheredRecord("b", None, UnreadableRecord.SYMBOLIC_LINK),
        GatheredRecord("a", None, UnreadableRecord.SUBMODULE),
        taken("f", line=99),
        taken("g"),
    ]

    text = rendered(ONE_LINE, records)

    assert not_taken(text) == [
        "- `e` — who is missing; until is missing",
        "- `d` — not UTF-8 text",
        "- `c` — not in the record's form",
        "- `b` — a symbolic link",
        "- `a` — a submodule",
        "- `f` — names no line the commit leaves",
    ]
    assert "Acceptance records: 7 read, 6 not taken" in text


def test_no_report_and_no_record_say_none_under_both_sections():
    assert rendered() == (
        "## Left for the PM\n\n"
        "Judged on: 2026-12-03 — the committer date of the commit read, in UTC\n"
        "Lines: 0 left, 0 accepted, 0 lapsed, 0 not accepted\n"
        "Acceptance records: 0 read, 0 not taken\n\n"
        "none\n\n"
        "## Acceptance records not taken\n\n"
        "none"
    )


def test_the_new_part_is_exactly_the_shape():
    reports = [(P, [LeftLine(8, "- first"), LeftLine(10, "- second")]), (Q, [])]
    records = [taken("system/r", who="A \t Person\r\nof two ")]

    assert left_for_the_pm_blocks(JUDGED, reports, records) == [
        ["## Left for the PM"],
        [
            "Judged on: 2026-12-03 — the committer date of the commit read, in UTC",
            "Lines: 2 left, 1 accepted, 0 lapsed, 1 not accepted",
            "Acceptance records: 1 read, 0 not taken",
        ],
        [
            f"- `{P}` line 8 — accepted by A Person of two on 2026-11-01, until 2027-01-01"
            " — `system/r`",
            "  > - first",
            f"- `{P}` line 10 — not accepted",
            "  > - second",
        ],
        ["## Acceptance records not taken"],
        ["none"],
    ]
