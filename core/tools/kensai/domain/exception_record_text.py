"""Writing an entry or a renewal into the exception record's text.

Each helper takes the record's old text and returns the new text, keeping the file's own line
ending. The TOML basic-string escaping that quotes a value is private to this module.
"""

from __future__ import annotations

from kensai.domain.bookkeeping_shared import BookkeepingRefusal
from kensai.domain.exception_record import EXCEPTION_HEADER, RENEWAL_HEADER, RecordEntry

__all__ = [
    "append_table",
    "insert_renewal",
    "render_entry",
    "render_renewal",
    "require_entry_tables",
]

_BASIC_STRING_ESCAPES = {
    "\\": "\\\\", '"': '\\"', "\b": "\\b", "\t": "\\t", "\n": "\\n", "\f": "\\f", "\r": "\\r",
}


def _toml_basic_string(text: str) -> str:
    """`text` as one-line TOML basic string: the standard escapes, \\uXXXX for every other
    control character and DEL, and non-ASCII characters as themselves."""
    pieces = []
    for character in text:
        if character in _BASIC_STRING_ESCAPES:
            pieces.append(_BASIC_STRING_ESCAPES[character])
        elif ord(character) < 0x20 or ord(character) == 0x7F:
            pieces.append(f"\\u{ord(character):04X}")
        else:
            pieces.append(character)
    return '"' + "".join(pieces) + '"'


def render_entry(
    newline: str, advisory: str, distribution: str, published: str, reason: str
) -> str:
    lines = [
        "[[exception]]",
        f"advisory = {_toml_basic_string(advisory)}",
        f"distribution = {_toml_basic_string(distribution)}",
        f"published = {published}",
        f"reason = {_toml_basic_string(reason)}",
    ]
    return newline.join(lines) + newline


def render_renewal(newline: str, on: str, reason: str) -> str:
    lines = ["[[exception.renewal]]", f"on = {on}", f"reason = {_toml_basic_string(reason)}"]
    return newline.join(lines) + newline


def append_table(old: str, table: str, newline: str) -> str:
    """`table` after the old bytes, with a blank line between it and the table before it."""
    if not old:
        return table
    ending = ""
    if not old.endswith("\n"):
        ending += newline
    if not old.endswith(newline * 2):
        ending += newline
    return old + ending + table


def require_entry_tables(path: str, old: str, entries: list[RecordEntry]) -> None:
    """Refuse a record whose entries are not all `[[exception]]` tables. The TOML reader returns
    an inline array of entries the same way, and a table appended after one is not valid TOML."""
    if len(EXCEPTION_HEADER.findall(old)) < len(entries):
        raise BookkeepingRefusal(f'{path}: "exception" is not a list of [[exception]] tables.')


def insert_renewal(path: str, old: str, entries: list[RecordEntry], advisory: str, table: str,
                    newline: str) -> str:
    """`table` placed after the target entry's last table and before the next entry header."""
    headers = [match.start() for match in EXCEPTION_HEADER.finditer(old)]
    if len(headers) != len(entries):
        raise BookkeepingRefusal(
            f"{path} has {len(headers)} [[exception]] header lines and {len(entries)} entries, "
            "so the tool cannot tell where the renewal goes."
        )
    index = next(i for i, entry in enumerate(entries) if entry.advisory == advisory)
    cut = headers[index + 1] if index + 1 < len(headers) else len(old)
    # The TOML reader returns an inline array of renewals the same way as [[exception.renewal]]
    # tables, and a renewal table appended after an inline array is not valid TOML.
    renewal_headers = RENEWAL_HEADER.findall(old, headers[index], cut)
    if len(renewal_headers) < len(entries[index].renewals):
        raise BookkeepingRefusal(
            f'{path}, entry {advisory}: the key "renewal" is not in the record\'s shape.'
        )
    before, after = old[:cut], old[cut:]
    lead = ""
    if before and not before.endswith("\n"):
        lead += newline
    if before and not before.endswith(newline * 2):
        lead += newline
    return before + lead + table + (newline if after else "") + after
