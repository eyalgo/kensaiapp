"""Read a Codex run log's file activity, times and token use.

Each line is a JSON object; Codex's own notifications sit under `event`, stamped `emittedAtMs`.
A path counts as read when any object in the line has `"type": "read"` and a `path`, and as
changed when it is a `changes[].path` of a `fileChange` item. A line that is not a JSON object is
skipped and counted.
"""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta, timezone
import json

from kensai.domain.run_sizes.claude_log import RunActivity
from kensai.domain.run_sizes.model import Cost, CostGap

_CLASSES = (("inputTokens", "input"), ("cachedInputTokens", "cached_input"),
            ("cacheWriteInputTokens", "cache_write_input"), ("outputTokens", "output"),
            ("reasoningOutputTokens", "reasoning_output"))
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _objects(value) -> Iterator[dict]:
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from _objects(item)
    elif isinstance(value, list):
        for item in value:
            yield from _objects(item)


def _events(lines: Iterable[str]) -> tuple[list[dict], int]:
    events, skipped = [], 0
    for line in lines:
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            record = None
        if isinstance(record, dict):
            events.append(record.get("event") if isinstance(record.get("event"), dict) else record)
        else:
            skipped += 1
    return events, skipped


def _iso(milliseconds: int) -> str:
    return (_EPOCH + timedelta(milliseconds=milliseconds)).isoformat()


def codex_activity(lines: Iterable[str]) -> RunActivity:
    events, skipped = _events(lines)
    read: dict[str, None] = {}
    changed: dict[str, None] = {}
    for event in events:
        for item in _objects(event):
            if item.get("type") == "read" and isinstance(item.get("path"), str):
                read[item["path"]] = None
            elif item.get("type") == "fileChange":
                for change in item.get("changes") or []:
                    if isinstance(change, dict) and isinstance(change.get("path"), str):
                        changed[change["path"]] = None
    moments = [event["emittedAtMs"] for event in events
               if isinstance(event.get("emittedAtMs"), int)]
    return RunActivity(tuple(read), tuple(changed), _iso(moments[0]) if moments else None,
                       _iso(moments[-1]) if moments else None, skipped)


def codex_cost(lines: Iterable[str], model: str | None) -> Cost:
    """The last `total` by class, and the largest `last.inputTokens` as the peak context."""
    events, _ = _events(lines)
    total, peak = None, None
    for event in events:
        if event.get("method") != "thread/tokenUsage/updated":
            continue
        usage = (event.get("params") or {}).get("tokenUsage") or {}
        total = usage.get("total", total)
        last = (usage.get("last") or {}).get("inputTokens")
        if isinstance(last, int):
            peak = last if peak is None else max(peak, last)
    if total is None:
        return Cost((), None, CostGap.NO_USAGE)
    return Cost(tuple((model or "", name, total[key]) for key, name in _CLASSES if key in total),
                peak)
