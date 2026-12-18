"""The saved whole-change review result: the record of what it was made from, and whether it
still stands.

WHY THIS EXISTS: every developer run of a change made the language resolution and the design
coverage again, because a saved result counted only for the run that saved it. A result now says
which documents it was made from, so any later run can tell whether it still describes them. The
phase prompt program and the review-result command both ask here, so they give the same verdict.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from enum import Enum

from kensai.domain.document_parts import without_trailing_blank_lines

RESULT_FILE = "review_result.md"
# The record lists them in this order.
DOCUMENTS = ("tl_instruction.md", "change_design.md", "change_spec.md")

_HEADER = "Made from:"
_ABSENT = "absent"
_RUN_LINE = re.compile(r"^Run:", re.MULTILINE)
_LANGUAGE_HEADING = "Language resolution:"
_NEXT_BLOCK = "Step 1b review:"


class Standing(Enum):
    """What a saved result is worth to the run that asks."""

    UNSAVED = "unsaved"
    NO_RECORD = "no-record"
    STALE = "stale"
    COUNTS = "counts"


def made_from(documents: Mapping[str, bytes | None]) -> str:
    """The record block for `documents`, which maps every name in `DOCUMENTS` to its bytes, or to
    `None` when the file is absent."""
    lines = [_HEADER, *(f"- {name}: {_fingerprint(documents[name])}" for name in DOCUMENTS)]
    return "".join(f"{line}\n" for line in lines)


def standing(text: str | None, documents: Mapping[str, bytes | None]) -> Standing:
    """Where the result `text`, `None` when there is none, stands against `documents`."""
    if text is None or not _is_whole(text):
        return Standing.UNSAVED
    recorded = _recorded(text)
    if recorded is None:
        return Standing.NO_RECORD
    if recorded != [_fingerprint(documents[name]) for name in DOCUMENTS]:
        return Standing.STALE
    return Standing.COUNTS


def language_block(result: bytes) -> bytes:
    """The saved language block's bytes: from its heading to the next block or the end of the file,
    with no trailing blank line. Empty when the result has no heading."""
    lines = result.splitlines(keepends=True)
    texts = [line.decode("utf-8", "replace").rstrip("\r\n") for line in lines]
    start = next(
        (index for index, text in enumerate(texts) if text.startswith(_LANGUAGE_HEADING)),
        len(lines),
    )
    end = next(
        (
            index for index in range(start + 1, len(lines))
            if texts[index].startswith(_NEXT_BLOCK) or texts[index] == _HEADER
        ),
        len(lines),
    )
    return b"".join(without_trailing_blank_lines(lines[start:end]))


def _is_whole(text: str) -> bool:
    """Whether the result has a `Run:` line, then a `Language resolution:` line whose next
    non-blank line begins `- `."""
    if _RUN_LINE.search(text) is None:
        return False
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith(_LANGUAGE_HEADING):
            following = next((rest for rest in lines[index + 1:] if rest.strip()), "")
            return following.startswith("- ")
    return False


def _fingerprint(content: bytes | None) -> str:
    return _ABSENT if content is None else f"sha256 {hashlib.sha256(content).hexdigest()}"


def _recorded(text: str) -> list[str] | None:
    """The fingerprints the result's one record holds, in `DOCUMENTS` order, or `None` when the
    result holds no record that can be read."""
    lines = text.splitlines()
    headers = [index for index, line in enumerate(lines) if line == _HEADER]
    if len(headers) != 1:
        return None
    entries = [line for line in lines[headers[0] + 1:] if line.strip()][: len(DOCUMENTS)]
    if len(entries) != len(DOCUMENTS):
        return None
    matches = [
        re.fullmatch(rf"- {re.escape(name)}: (sha256 [0-9a-f]{{64}}|{_ABSENT})", entry)
        for name, entry in zip(DOCUMENTS, entries)
    ]
    return [match.group(1) for match in matches] if all(matches) else None
