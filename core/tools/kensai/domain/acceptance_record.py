"""The acceptance record — its form, and what its bytes amount to.

A record is a file in which a person accepts one line a security report leaves for the PM. Its
judgement is a function of its bytes alone: taken, refused with each thing to fix, or no record at
all. Where records live is `ACCEPTANCE_HOME`, which code names nowhere else.

Pure: it reaches nothing outside the bytes it is handed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from enum import Enum

ACCEPTANCE_HOME = "system/acceptances"
"""The folder that holds the records, from the repository's top level."""

# In the order the missing ones are refused.
_KEYS = ("who", "when", "until", "report", "line")
_DATE_KEYS = ("when", "until")
_NOTE_MARK = "#"
# ASCII digits only: `date.fromisoformat` and `str.isdigit` each take forms a record may not use.
_DATE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")
_DIGITS = re.compile(r"[0-9]+")


class NotARecord(str, Enum):
    """Why a file is no record at all."""

    NOT_UTF8 = "not UTF-8 text"
    NOT_IN_FORM = "not in the record's form"


@dataclass(frozen=True)
class AcceptanceRecord:
    """A person's acceptance of the left line that begins on line `line` of `report`."""

    who: str
    when: date
    until: date
    report: str
    line: int


@dataclass(frozen=True)
class RecordJudgement:
    """What one file's bytes amount to: exactly one of the three fields holds."""

    record: AcceptanceRecord | None
    """The record taken."""
    refusals: tuple[str, ...]
    """Each thing a record is refused for, in the order they are told."""
    not_a_record: NotARecord | None


def judge_record(content: bytes) -> RecordJudgement:
    """Judge one record's bytes."""
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        return _no_record(NotARecord.NOT_UTF8)
    values = _values(text)
    if values is None:
        return _no_record(NotARecord.NOT_IN_FORM)
    return _judged(values)


def _no_record(cause: NotARecord) -> RecordJudgement:
    return RecordJudgement(None, (), cause)


def _values(text: str) -> dict[str, str] | None:
    """The values by key, or `None` when the text is not in the record's form."""
    values: dict[str, str] = {}
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith(_NOTE_MARK):
            continue
        key, colon, value = stripped.partition(":")
        key = key.strip()
        if not colon or key not in _KEYS or key in values:
            return None
        values[key] = value.strip()
    return values


def _judged(values: dict[str, str]) -> RecordJudgement:
    refusals = [f"{key} is missing" for key in _KEYS if not values.get(key)]
    dates: dict[str, date] = {}
    for key in _DATE_KEYS:
        if not values.get(key):
            continue
        parsed = _date(values[key])
        if parsed is None:
            refusals.append(f"{key} is not a date written YYYY-MM-DD")
        else:
            dates[key] = parsed
    number = _line_number(values.get("line", ""))
    if values.get("line") and number is None:
        refusals.append("line is not a whole number of 1 or more")
    if len(dates) == len(_DATE_KEYS) and dates["until"] < dates["when"]:
        refusals.append("until is earlier than when")
    if refusals:
        return RecordJudgement(None, tuple(refusals), None)
    record = AcceptanceRecord(
        values["who"], dates["when"], dates["until"], values["report"], number
    )
    return RecordJudgement(record, (), None)


def _date(value: str) -> date | None:
    shape = _DATE.fullmatch(value)
    if shape is None:
        return None
    try:
        return date(*(int(part) for part in shape.groups()))
    except ValueError:
        return None


def _line_number(value: str) -> int | None:
    if _DIGITS.fullmatch(value) is None:
        return None
    try:
        number = int(value)
    except ValueError:
        # Python converts no more than a few thousand digits.
        return None
    return number if number >= 1 else None
