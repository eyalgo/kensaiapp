"""Read a Claude run log's file activity and times.

The log is one JSON object per line; an assistant record's `tool_use` blocks name the files the
run read and changed. A line that is not a JSON object is skipped and counted.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import json

_READS = {"Read": "file_path"}
_CHANGES = {"Edit": "file_path", "Write": "file_path", "MultiEdit": "file_path",
            "NotebookEdit": "notebook_path"}


@dataclass(frozen=True)
class RunActivity:
    """What a run touched: absolute paths as logged, once each, in first-seen order."""

    read: tuple[str, ...]
    changed: tuple[str, ...]
    began: str | None
    ended: str | None
    skipped_lines: int = 0


def _tool_uses(record: dict) -> Iterable[dict]:
    if record.get("type") != "assistant":
        return []
    content = record.get("message", {}).get("content")
    return [block for block in content or []
            if isinstance(block, dict) and block.get("type") == "tool_use"]


def claude_activity(lines: Iterable[str]) -> RunActivity:
    read: dict[str, None] = {}
    changed: dict[str, None] = {}
    times: list[str] = []
    skipped = 0
    for line in lines:
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            record = None
        if not isinstance(record, dict):
            skipped += 1
            continue
        moment = record.get("written_at") or record.get("timestamp")
        if moment:
            times.append(moment)
        for block in _tool_uses(record):
            names = block.get("name")
            field = _READS.get(names) or _CHANGES.get(names)
            path = (block.get("input") or {}).get(field) if field else None
            if path:
                (read if names in _READS else changed)[path] = None
    return RunActivity(tuple(read), tuple(changed), times[0] if times else None,
                       times[-1] if times else None, skipped)
