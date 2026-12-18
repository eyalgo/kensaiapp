"""Reading the advisory exception record into checked entries.

The record is a TOML file of `[[exception]]` tables, each with optional `[[exception.renewal]]`
tables under it. `parse_record` returns its entries in file order, or refuses the first entry and
key that depart from the measured shape.
"""

from __future__ import annotations

import datetime
import re
import tomllib
from dataclasses import dataclass

from kensai.domain.bookkeeping_shared import BookkeepingRefusal

__all__ = [
    "EXCEPTION_HEADER",
    "RECORD_ENTRY_KEYS",
    "RECORD_RENEWAL_KEYS",
    "RENEWAL_HEADER",
    "RecordEntry",
    "Renewal",
    "parse_record",
]

RECORD_ENTRY_KEYS = ("advisory", "distribution", "published", "reason")
RECORD_RENEWAL_KEYS = ("on", "reason")
EXCEPTION_HEADER = re.compile(
    r"^[ \t]*\[\[[ \t]*exception[ \t]*\]\][ \t]*(?:#[^\r\n]*)?\r?$", re.MULTILINE
)
RENEWAL_HEADER = re.compile(
    r"^[ \t]*\[\[[ \t]*exception[ \t]*\.[ \t]*renewal[ \t]*\]\][ \t]*(?:#[^\r\n]*)?\r?$",
    re.MULTILINE,
)


@dataclass(frozen=True)
class Renewal:
    on: datetime.date
    reason: str


@dataclass(frozen=True)
class RecordEntry:
    advisory: str
    distribution: str
    published: datetime.date
    reason: str
    renewals: tuple[Renewal, ...]

    def as_json_object(self) -> dict:
        return {
            "advisory": self.advisory,
            "distribution": self.distribution,
            "published": self.published.isoformat(),
            "reason": self.reason,
            "renewals": [
                {"on": renewal.on.isoformat(), "reason": renewal.reason}
                for renewal in self.renewals
            ],
        }


def _is_bare_date(value: object) -> bool:
    # A date-time subclasses date, so an isinstance test would let one through.
    return type(value) is datetime.date


def _check_renewal(path: str, entry_name: str, position: int, table: object) -> Renewal:
    where = f"{path}, entry {entry_name}, renewal {position}"
    if not isinstance(table, dict):
        raise BookkeepingRefusal(f'{where}: no "on" key.')
    for key in RECORD_RENEWAL_KEYS:
        if key not in table:
            raise BookkeepingRefusal(f'{where}: no "{key}" key.')
    for key in table:
        if key not in RECORD_RENEWAL_KEYS:
            raise BookkeepingRefusal(f'{where}: the key "{key}" is not in the record\'s shape.')
    if not isinstance(table["reason"], str):
        raise BookkeepingRefusal(f'{where}: "reason" is not a string.')
    if not _is_bare_date(table["on"]):
        raise BookkeepingRefusal(
            f'{where}: "on" is not a bare TOML date, written YYYY-MM-DD with no quotes and no time.'
        )
    return Renewal(table["on"], table["reason"])


def _check_entry(path: str, position: int, table: object) -> RecordEntry:
    name = str(position)
    if isinstance(table, dict) and isinstance(table.get("advisory"), str):
        name = table["advisory"]
    where = f"{path}, entry {name}"
    if not isinstance(table, dict):
        raise BookkeepingRefusal(f'{where}: no "advisory" key.')
    for key in RECORD_ENTRY_KEYS:
        if key not in table:
            raise BookkeepingRefusal(f'{where}: no "{key}" key.')
    for key in table:
        if key not in (*RECORD_ENTRY_KEYS, "renewal"):
            raise BookkeepingRefusal(f'{where}: the key "{key}" is not in the record\'s shape.')
    for key in ("advisory", "distribution", "reason"):
        if not isinstance(table[key], str):
            raise BookkeepingRefusal(f'{where}: "{key}" is not a string.')
    if not _is_bare_date(table["published"]):
        raise BookkeepingRefusal(
            f'{where}: "published" is not a bare TOML date, written YYYY-MM-DD with no quotes '
            "and no time."
        )
    tables = table.get("renewal", [])
    if not isinstance(tables, list):
        raise BookkeepingRefusal(f'{where}: the key "renewal" is not in the record\'s shape.')
    renewals = tuple(
        _check_renewal(path, name, index, renewal) for index, renewal in enumerate(tables, 1)
    )
    return RecordEntry(
        table["advisory"], table["distribution"], table["published"], table["reason"], renewals
    )


def parse_record(path: str, text: str) -> list[RecordEntry]:
    """The entries of the exception record at `path`, in file order, or a refusal naming the
    first entry and key that depart from the measured shape."""
    try:
        document = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        raise BookkeepingRefusal(f"{path} is not valid TOML: {error}") from None
    for key in document:
        if key != "exception":
            raise BookkeepingRefusal(
                f'{path} holds the top-level key "{key}", and the record holds only '
                "[[exception]] tables."
            )
    tables = document.get("exception", [])
    if not isinstance(tables, list):
        raise BookkeepingRefusal(f'{path}: "exception" is not a list of [[exception]] tables.')
    entries: list[RecordEntry] = []
    for position, table in enumerate(tables, 1):
        entry = _check_entry(path, position, table)
        if any(held.advisory == entry.advisory for held in entries):
            raise BookkeepingRefusal(
                f"{path} holds two entries for {entry.advisory}, and the record holds one per "
                "advisory."
            )
        entries.append(entry)
    return entries
