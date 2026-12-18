"""What more than one module of the security bookkeeping uses.

The refusal every job raises, the reader names, the outcome a job gives back, the reading an audit
parser returns, the severities and the six keys of the normalised list, and the small text helpers
the record and register modules share.
"""

from __future__ import annotations

import datetime
import json
import re
from dataclasses import dataclass
from enum import Enum

__all__ = [
    "MESSAGE_PREFIX",
    "NORMALISED_KEYS",
    "SEVERITIES",
    "AuditReading",
    "BookkeepingRefusal",
    "Outcome",
    "PrintedAdvisory",
    "Reader",
    "calendar_date",
    "json_text",
    "line_ending",
]

MESSAGE_PREFIX = "security_bookkeeping: "
SEVERITIES = ("Critical", "High", "Medium", "Low", "unscored")
NORMALISED_KEYS = ("advisory", "package", "version", "severity", "fixed", "published")
_CALENDAR_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class BookkeepingRefusal(Exception):
    """A job refused its input. `run`, the entry point, converts it to a message on standard
    error and exit status 1; no job prints or changes a file once it has raised this."""


class Reader(str, Enum):
    """Which program printed the two streams `normalise` reads. The value is the spelling the
    command line gives it."""

    UV_AUDIT = "uv-audit"
    OSV_SCANNER = "osv-scanner"
    CARGO_AUDIT = "cargo-audit"


@dataclass(frozen=True)
class Outcome:
    """What a job that succeeded gives back: the text for standard output, and any note for
    standard error."""

    stdout: str
    note: str = ""


@dataclass(frozen=True)
class PrintedAdvisory:
    """One advisory as uv's audit printed it: the id, the package heading it sat under, and the
    `Fixed in:` value as printed (None where it printed none). Severity and date are not in
    uv's text."""

    advisory: str
    package: str
    version: str
    fixed: str | None


@dataclass(frozen=True)
class AuditReading:
    """What a finished uv audit or osv-scanner scan holds: its advisories in printed order, and
    how many adverse project statuses uv's summary counted (a status is not an advisory and is
    not listed; a scan reports none)."""

    advisories: tuple[PrintedAdvisory, ...]
    adverse_statuses: int


def json_text(value: object) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def calendar_date(text: object) -> datetime.date | None:
    """The date `text` spells as YYYY-MM-DD, or None when it is not a real calendar date."""
    # The pattern comes first: from 3.11 the standard parser also accepts other spellings.
    if not isinstance(text, str) or _CALENDAR_DATE.fullmatch(text) is None:
        return None
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        return None


def line_ending(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"
