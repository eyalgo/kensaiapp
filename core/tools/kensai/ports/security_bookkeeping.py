"""The ports of the security bookkeeping — what it asks of the machine, and the errors they raise.

Each port is a plain class, never a structural interface: the real adapter subclasses it, and a
fake satisfies it by having its methods. Nothing here reaches the machine.
"""

from __future__ import annotations

import datetime

__all__ = [
    "AdvisoryDataError",
    "AdvisoryRecordSource",
    "Calendar",
    "FileAccessError",
    "TextFileStore",
]


class AdvisoryDataError(Exception):
    """The advisory data service gave no readable record. The domain turns it into a refusal
    that names the advisory."""


class FileAccessError(Exception):
    """A path could not be read as UTF-8 text, or could not be written. The domain turns it into
    a refusal that names the path."""


class TextFileStore:
    def read_text(self, path: str) -> str | None:
        """The text at `path` as UTF-8 with no newline translation, or None when the path has no
        file. Raises `FileAccessError` when the path cannot be read as UTF-8 text."""
        raise NotImplementedError

    def write_text(self, path: str, text: str) -> None:
        """Replace the file at `path` with `text` whole, making the parent folder. Raises
        `FileAccessError` when the file cannot be written."""
        raise NotImplementedError


class AdvisoryRecordSource:
    def fetch(self, advisory_id: str) -> dict:
        """The record the service publishes for `advisory_id`, as its JSON object. Raises
        `AdvisoryDataError` when the service gives no readable record."""
        raise NotImplementedError


class Calendar:
    def today(self) -> datetime.date:
        """Today's date on the machine's local calendar."""
        raise NotImplementedError
