"""The lines of a run's phase ledger: how each is rendered, and how a ledger's text is read.

WHY THIS EXISTS: the program that hands a developer run its phase prompts, the commit hook that
refuses work done without its prompt, and the context-cap hook all write or read one run's ledger.
Three callers parsing one format apart would drift, so the format has this one owner.

A ledger is one JSON object per line, appended and never rewritten. A phase is stored by its
command-line name. This module does no I/O: a caller appends the line it renders and hands in the
text it read.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone

__version__ = "1.0.0"

_HANDED = "handed"
_CAP_FIRED = "cap-fired"
_TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


@dataclass(frozen=True)
class LedgerReading:
    """What a ledger's text says: the phases handed in the order handed, and whether the context
    cap fired."""

    handed: tuple[str, ...]
    cap_fired: bool


def handed_line(phase: str, at: datetime) -> str:
    """The line recording that `phase`'s prompt was handed to the run at `at`, newline included."""
    return _render({"event": _HANDED, "phase": phase, "at": _utc(at)})


def cap_fired_line(at: datetime) -> str:
    """The line recording that the context cap fired at `at`, newline included."""
    return _render({"event": _CAP_FIRED, "at": _utc(at)})


def read_ledger(text: str) -> LedgerReading:
    """Read a ledger's whole text. A line that is not a JSON object of a known event is skipped."""
    handed: list[str] = []
    cap_fired = False
    for line in text.splitlines():
        entry = _parse(line)
        if entry is None:
            continue
        if entry.get("event") == _HANDED and isinstance(entry.get("phase"), str):
            handed.append(entry["phase"])
        elif entry.get("event") == _CAP_FIRED:
            cap_fired = True
    return LedgerReading(handed=tuple(handed), cap_fired=cap_fired)


def _render(entry: dict) -> str:
    return json.dumps(entry, separators=(", ", ": ")) + "\n"


def _utc(at: datetime) -> str:
    return at.astimezone(timezone.utc).strftime(_TIME_FORMAT)


def _parse(line: str) -> dict | None:
    try:
        entry = json.loads(line)
    except ValueError:
        return None
    return entry if isinstance(entry, dict) else None
