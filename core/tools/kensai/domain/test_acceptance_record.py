"""Tests of the acceptance record's form and its judgement, from bytes alone."""

from __future__ import annotations

from datetime import date

import pytest

from kensai.domain.acceptance_record import (
    ACCEPTANCE_HOME,
    AcceptanceRecord,
    NotARecord,
    RecordJudgement,
    judge_record,
)

VALUES = {
    "who": "A Person",
    "when": "2026-12-01",
    "until": "2027-03-01",
    "report": "p/security-report.md",
    "line": "8",
}
LINE_REFUSAL = "line is not a whole number of 1 or more"
EARLIER_REFUSAL = "until is earlier than when"


def record(**changes: str | None) -> bytes:
    """A record's bytes: the five values, each replaced by `changes`; `None` leaves a key out."""
    values = {**VALUES, **changes}
    return "".join(
        f"{key}: {value}\n" for key, value in values.items() if value is not None
    ).encode()


def refusals(content: bytes) -> tuple[str, ...]:
    judgement = judge_record(content)
    assert (judgement.record, judgement.not_a_record) == (None, None)
    return judgement.refusals


def test_the_home_is_a_folder_path_from_the_top():
    assert ACCEPTANCE_HOME == "system/acceptances"


def test_a_record_with_all_five_values_is_taken():
    assert judge_record(record()) == RecordJudgement(
        AcceptanceRecord(
            "A Person", date(2026, 12, 1), date(2027, 3, 1), "p/security-report.md", 8
        ),
        (),
        None,
    )


@pytest.mark.parametrize("key", ["who", "when", "until"])
def test_each_of_who_when_and_until_absent_is_refused_on_its_own(key):
    assert refusals(record(**{key: None})) == (f"{key} is missing",)


@pytest.mark.parametrize("key", ["who", "when", "until"])
def test_each_of_who_when_and_until_blank_is_refused_on_its_own(key):
    assert refusals(record(**{key: "   \t "})) == (f"{key} is missing",)


def test_two_missing_values_are_refused_in_order():
    assert refusals(record(who=None, until=None)) == ("who is missing", "until is missing")


@pytest.mark.parametrize("key", ["report", "line"])
def test_a_missing_report_and_a_missing_line_are_refused(key):
    assert refusals(record(**{key: None})) == (f"{key} is missing",)
    assert refusals(record(**{key: ""})) == (f"{key} is missing",)


@pytest.mark.parametrize(
    "value",
    ["2026-02-30", "2026-12-1", "20261203", "2026-12-01T00:00", "0000-01-01", "２０２６-12-01"],
)
@pytest.mark.parametrize("key", ["when", "until"])
def test_a_value_that_is_no_date_is_refused(key, value):
    assert refusals(record(**{key: value})) == (f"{key} is not a date written YYYY-MM-DD",)


@pytest.mark.parametrize("value", ["0", "000", "eight", "-1", "+1", "1.0", "1 2", "８"])
def test_a_line_that_is_no_whole_number_of_one_or_more_is_refused(value):
    assert refusals(record(line=value)) == (LINE_REFUSAL,)


def test_a_line_too_long_to_convert_is_refused():
    assert refusals(record(line="9" * 5000)) == (LINE_REFUSAL,)


def test_a_line_with_a_leading_zero_is_its_number():
    assert judge_record(record(line="08")).record.line == 8


def test_until_earlier_than_when_is_refused():
    assert refusals(record(when="2026-12-05", until="2026-12-01")) == (EARLIER_REFUSAL,)
    assert judge_record(record(when="2026-12-05", until="2026-12-05")).record is not None


@pytest.mark.parametrize("when", [None, "2026-99-99"], ids=["missing", "malformed"])
def test_the_earlier_than_line_needs_two_dates(when):
    assert EARLIER_REFUSAL not in refusals(record(when=when, until="2000-01-01"))


@pytest.mark.parametrize("until", [None, "2000-99-99"], ids=["missing", "malformed"])
def test_the_earlier_than_line_needs_two_dates_when_until_is_the_one_lacking(until):
    assert EARLIER_REFUSAL not in refusals(record(when="2026-12-05", until=until))


def test_every_refusal_comes_in_the_fixed_order():
    scrambled = b"line: x\nuntil: soon\nwhen: now\n"

    assert refusals(scrambled) == (
        "who is missing",
        "report is missing",
        "when is not a date written YYYY-MM-DD",
        "until is not a date written YYYY-MM-DD",
        LINE_REFUSAL,
    )
    assert refusals(b"line: 0\nuntil: 2026-01-01\nwhen: 2026-02-01\n") == (
        "who is missing",
        "report is missing",
        LINE_REFUSAL,
        EARLIER_REFUSAL,
    )
    assert refusals(b"") == tuple(f"{key} is missing" for key in VALUES)


def test_bytes_that_are_not_utf8_are_not_a_record():
    assert judge_record(b"\xff\xfe") == RecordJudgement(None, (), NotARecord.NOT_UTF8)


@pytest.mark.parametrize(
    "content",
    [
        record() + b"a line with no colon\n",
        record() + b"untill: 2027-01-01\n",
        record().replace(b"who:", b"Who:"),
        record() + b"who: Another\n",
        record() + b"who:\n",
        b"\xef\xbb\xbf" + record(),
    ],
    ids=["no-colon", "unknown-key", "uppercase-key", "who-twice", "blank-twice", "byte-order-mark"],
)
def test_a_file_outside_the_form_is_not_a_record(content):
    assert judge_record(content) == RecordJudgement(None, (), NotARecord.NOT_IN_FORM)


def test_the_two_causes_are_worded_as_published():
    assert [cause.value for cause in NotARecord] == ["not UTF-8 text", "not in the record's form"]


def test_an_empty_file_misses_all_five_values():
    assert refusals(b"") == (
        "who is missing",
        "when is missing",
        "until is missing",
        "report is missing",
        "line is missing",
    )


def test_blank_lines_notes_and_crlf_endings_read_alike():
    noted = (b"# why: accepted\n\n   \n  # an indented note, no colon\n" + record()).replace(
        b"\n", b"\r\n"
    )

    assert judge_record(noted) == judge_record(record())
    assert judge_record(record().rstrip(b"\n")) == judge_record(record())


def test_whitespace_around_a_key_and_a_value_is_ignored_and_a_later_colon_is_kept():
    content = record(who=None) + b"  who \t:   A: B  \n"

    assert judge_record(content).record.who == "A: B"
