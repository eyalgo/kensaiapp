"""When a listed advisory's exception window lapses.

`compute_lapse` counts a window's days from the advisory's publication, or from the greatest
renewal date the record holds for it.
"""

from __future__ import annotations

import datetime
import re
from collections.abc import Sequence
from dataclasses import dataclass

from kensai.domain.bookkeeping_shared import (
    NORMALISED_KEYS,
    SEVERITIES,
    BookkeepingRefusal,
    calendar_date,
)
from kensai.domain.exception_record import Renewal

__all__ = [
    "DEFAULT_WINDOW_DAYS",
    "Lapse",
    "ListedAdvisory",
    "Window",
    "compute_lapse",
    "read_listed_advisory",
]

DEFAULT_WINDOW_DAYS = {"Critical": 7, "unscored": 7, "High": 30, "Medium": 30, "Low": 30}
_SEVERITY_NAMES = "Critical, High, Medium, Low or unscored"
_WHOLE_NUMBER = re.compile(r"[0-9]+")
_MAX_WINDOW_DAYS = datetime.timedelta.max.days


@dataclass(frozen=True)
class Window:
    """The days each severity is given before an exception lapses: the owner's default, or the
    counts a product's NFDR names and the caller passed in."""

    given: dict[str, int] | None = None

    @classmethod
    def parse(cls, values: Sequence[str] | None) -> Window:
        if not values:
            return cls()
        given: dict[str, int] = {}
        for value in values:
            severity, separator, count = value.partition("=")
            if not separator:
                raise BookkeepingRefusal(f"--window {value} is not written as Severity=days.")
            if severity not in SEVERITIES:
                raise BookkeepingRefusal(
                    f'--window names the severity "{severity}", which is not {_SEVERITY_NAMES}.'
                )
            digits = count.lstrip("0")
            if _WHOLE_NUMBER.fullmatch(count) is None or not digits:
                raise BookkeepingRefusal(
                    f"--window gives {severity} the count {count}, which is not a positive "
                    "whole number of days."
                )
            # The length is checked before int(): Python refuses to read a whole number of more
            # than 4,300 digits, and a day difference holds no more than _MAX_WINDOW_DAYS.
            if len(digits) > len(str(_MAX_WINDOW_DAYS)) or int(digits) > _MAX_WINDOW_DAYS:
                raise BookkeepingRefusal(
                    f"--window gives {severity} the count {count}, which runs past the last date "
                    "the calendar holds."
                )
            if severity in given:
                raise BookkeepingRefusal(f"--window names {severity} twice.")
            given[severity] = int(count)
        return cls(given)

    @property
    def label(self) -> str:
        return "default" if self.given is None else "given"

    def days_for(self, severity: str, advisory: str) -> int:
        if self.given is None:
            return DEFAULT_WINDOW_DAYS[severity]
        if severity not in self.given:
            raise BookkeepingRefusal(
                f"the window given has no count for {severity}, the severity of {advisory}."
            )
        return self.given[severity]


@dataclass(frozen=True)
class ListedAdvisory:
    """The part of one object of `normalise`'s list that a lapse date needs."""

    advisory: str
    severity: str
    published: datetime.date


def read_listed_advisory(obj: object) -> ListedAdvisory:
    """One object of `normalise`'s list, checked whole, or a refusal naming the advisory."""
    if not isinstance(obj, dict):
        raise BookkeepingRefusal("--entry is not a JSON object.")
    if "advisory" not in obj:
        raise BookkeepingRefusal('the entry has no "advisory" key.')
    advisory = str(obj["advisory"])
    for key in NORMALISED_KEYS:
        if key not in obj:
            raise BookkeepingRefusal(f'the entry for {advisory} has no "{key}" key.')
    if obj["published"] is None:
        raise BookkeepingRefusal(
            f'the entry for {advisory} has no publication date: "published" is null.'
        )
    published = calendar_date(obj["published"])
    if published is None:
        raise BookkeepingRefusal(
            f"the entry for {advisory} has the publication date {obj['published']}, which is "
            "not a real calendar date written YYYY-MM-DD."
        )
    if obj["severity"] not in SEVERITIES:
        raise BookkeepingRefusal(
            f'the entry for {advisory} has the severity "{obj["severity"]}", which is not '
            f"{_SEVERITY_NAMES}."
        )
    return ListedAdvisory(advisory, obj["severity"], published)


@dataclass(frozen=True)
class Lapse:
    advisory: str
    lapses: datetime.date
    start: datetime.date
    days: int
    window: str

    def as_json_object(self) -> dict:
        return {
            "advisory": self.advisory,
            "lapses": self.lapses.isoformat(),
            "from": self.start.isoformat(),
            "days": self.days,
            "window": self.window,
        }


def compute_lapse(
    listed: ListedAdvisory, renewals: Sequence[Renewal], window: Window
) -> Lapse:
    """The date `listed`'s window lapses, counted from its publication or, where the record
    holds renewals for it, from the greatest renewal date wherever it sits in the file."""
    start = max((renewal.on for renewal in renewals), default=listed.published)
    days = window.days_for(listed.severity, listed.advisory)
    try:
        lapses = start + datetime.timedelta(days=days)
    except OverflowError:
        raise BookkeepingRefusal(
            f"the window gives {listed.advisory} {days} days from {start.isoformat()}, which runs "
            "past the last date the calendar holds."
        ) from None
    return Lapse(listed.advisory, lapses, start, days, window.label)
