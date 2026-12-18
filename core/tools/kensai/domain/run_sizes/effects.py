"""Collaborators the run-size recorder is handed, whose signatures carry its own record types.

What the recorder asks of the machine's logs, record store and usage.

`RunFiles` and `ClaudeUsage` are plain classes, never structural interfaces: the real adapters
subclass them, and a fake satisfies them by subclassing them. Nothing here reaches the machine, so
a unit that is handed them imports no `os` and opens no file.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from kensai.domain.run_sizes.model import Cost, RunRecord

__all__ = ["ClaudeUsage", "RecordError", "RunFiles"]


class RecordError(Exception):
    """A run-size record could not be written or read; `path` is its file, `reason` the cause."""

    def __init__(self, path: Path, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


class RunFiles:
    def chain_logs(self, folder: Path) -> tuple[Path, ...]:
        """Every `*.log` file in `folder`, sorted by name; empty when the folder is absent."""
        raise NotImplementedError

    def lines(self, path: Path) -> Iterator[str] | None:
        """The lines of the log at `path`, or `None` when no such file exists."""
        raise NotImplementedError

    def write_record(self, folder: Path, record: RunRecord) -> Path:
        """Write `record` as `<run_id>.json` in `folder`, replacing one there; return its path.

        `RecordError` when it cannot be written.
        """
        raise NotImplementedError

    def records(self, folder: Path) -> tuple[RunRecord, ...]:
        """Every record in `folder`, in file-name order.

        `RecordError` for one that cannot be read.
        """
        raise NotImplementedError


class ClaudeUsage:
    def cost(self, run_log: Path) -> Cost:
        """The token use and peak context of the Claude run that wrote `run_log`."""
        raise NotImplementedError
