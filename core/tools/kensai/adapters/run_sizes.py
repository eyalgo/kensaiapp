"""The real run-size adapters: local logs and records, and Claude usage through the gateway.

`GatewayClaudeUsage` is handed the telemetry gateway's `Telemetry` and its file port, or `None`
for the gateway when the telemetry package is not installed. This module names neither.
"""

from __future__ import annotations

from collections.abc import Iterator
import os
from pathlib import Path
import tempfile
from typing import Any

from kensai.domain.run_sizes.effects import ClaudeUsage, RecordError, RunFiles
from kensai.domain.run_sizes.model import Cost, CostGap, RunRecord, from_json, to_json

__all__ = ["GatewayClaudeUsage", "LocalRunFiles"]


class LocalRunFiles(RunFiles):
    def chain_logs(self, folder: Path) -> tuple[Path, ...]:
        return tuple(sorted(folder.glob("*.log"))) if folder.is_dir() else ()

    def lines(self, path: Path) -> Iterator[str] | None:
        if not path.is_file():
            return None
        return self._read(path)

    @staticmethod
    def _read(path: Path) -> Iterator[str]:
        with path.open(encoding="utf-8", errors="replace") as handle:
            yield from (line.rstrip("\n") for line in handle)

    def write_record(self, folder: Path, record: RunRecord) -> Path:
        path = folder / f"{record.run_id}.json"
        try:
            folder.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(dir=folder, suffix=".tmp")
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                handle.write(to_json(record))
            os.replace(temporary, path)
        except OSError as exc:
            raise RecordError(path, str(exc)) from exc
        return path

    def records(self, folder: Path) -> tuple[RunRecord, ...]:
        records = []
        for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
            try:
                records.append(from_json(path.read_text(encoding="utf-8")))
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise RecordError(path, str(exc)) from exc
        return tuple(records)


class GatewayClaudeUsage(ClaudeUsage):
    def __init__(self, telemetry: Any | None, files: Any) -> None:
        self._telemetry = telemetry
        self._files = files

    def cost(self, run_log: Path) -> Cost:
        if self._telemetry is None:
            return Cost((), None, CostGap.NO_PACKAGE)
        spend = self._telemetry.spend_by_model(self._telemetry.read_usage(run_log, self._files))
        if not spend:
            return Cost((), None, CostGap.NO_USAGE)
        classes = []
        for model, amount in spend.items():
            named = (("input", amount.input), ("output", amount.output),
                     ("thinking", amount.thinking), ("cache_read", amount.cache_read),
                     ("cache_write_1h", amount.cache_write_1h),
                     ("cache_write_5m", amount.cache_write_5m))
            classes.extend((model, name, tokens) for name, tokens in named if tokens is not None)
        return Cost(tuple(classes), self._telemetry.peak_context(run_log, self._files))
