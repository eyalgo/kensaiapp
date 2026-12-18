"""Compose one run's record from its launch, and every run's from the chain logs.

The launch block in a chain log names a run and its run log. The provider's reader gives the files
the run touched, `Sizer` sizes them, and the cost comes from the provider's own usage.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from kensai.domain.run_sizes.claude_log import RunActivity, claude_activity
from kensai.domain.run_sizes.codex_log import codex_activity, codex_cost
from kensai.domain.run_sizes.effects import ClaudeUsage, RecordError, RunFiles
from kensai.domain.run_sizes.launches import Launch, launches
from kensai.domain.run_sizes.model import Cost, CostGap, RunRecord
from kensai.domain.run_sizes.sizing import Roots, Sized, Sizer
from kensai.ports.git import Git


def no_record_line(run_log: str) -> str:
    """The one line that says a run gets no record, because no chain log names its run log."""
    return (f"No chain log on this machine names the run log {run_log}, "
            "so the run gets no run-size record.")


class NotRecorded(str, Enum):
    """Why a named run got no record, each the phrase a summary prints."""

    NO_RUN_LOG = "with no run log"
    NO_RUN_ID = "with no run ID"
    NOT_WRITTEN = "whose record could not be written"


@dataclass(frozen=True)
class RecordAllSummary:
    named: int
    recorded: int
    not_recorded: tuple[tuple[NotRecorded, int], ...]


class Recorder:
    def __init__(self, *, files: RunFiles, git: Git, claude_usage: ClaudeUsage, roots: Roots,
                 records_folder: Path) -> None:
        self._files = files
        self._claude_usage = claude_usage
        self._sizer = Sizer(git, roots)
        self._records_folder = records_folder

    def record_run(self, run_log: Path) -> RunRecord | None:
        """The run that wrote `run_log`, recorded; `None` when no chain log beside it names it."""
        launch = next((item for item in self._launches(run_log.parent)
                       if item.log_path == str(run_log)), None)
        if launch is None or launch.run_id is None:
            return None
        return self._record(launch, run_log)

    def record_all(self, logs_dir: Path) -> RecordAllSummary:
        named, recorded, reasons = 0, 0, Counter()
        for launch in self._launches(logs_dir):
            named += 1
            if launch.log_path is None:
                reasons[NotRecorded.NO_RUN_LOG] += 1
            elif launch.run_id is None:
                reasons[NotRecorded.NO_RUN_ID] += 1
            else:
                try:
                    self._record(launch, Path(launch.log_path))
                    recorded += 1
                except RecordError:
                    reasons[NotRecorded.NOT_WRITTEN] += 1
        counted = tuple((reason, reasons[reason]) for reason in NotRecorded if reasons[reason])
        return RecordAllSummary(named, recorded, counted)

    def _launches(self, folder: Path) -> tuple[Launch, ...]:
        found = []
        for log in self._files.chain_logs(folder):
            lines = self._files.lines(log)
            found.extend(launches("\n".join(lines)) if lines is not None else ())
        return tuple(found)

    def _record(self, launch: Launch, run_log: Path) -> RunRecord:
        if self._files.lines(run_log) is None:
            activity, sized, cost = RunActivity((), (), None, None), Sized((), 0, 0), Cost(
                (), None, CostGap.NO_RUN_LOG)
        else:
            activity = self._activity(launch, run_log)
            sized = self._sizer.size(activity, launch)
            cost = self._cost(launch, run_log)
        record = RunRecord(
            run_id=launch.run_id, walk_id=launch.walk_id, project=launch.project, key=launch.key,
            skill=launch.skill, provider=launch.provider or "unknown", model=launch.model,
            began=activity.began, ended=activity.ended, files=sized.files,
            uncounted_read=sized.uncounted_read, uncounted_changed=sized.uncounted_changed,
            cost=cost)
        self._files.write_record(self._records_folder, record)
        return record

    def _activity(self, launch: Launch, run_log: Path) -> RunActivity:
        read = codex_activity if launch.provider == "codex" else claude_activity
        return read(self._files.lines(run_log))

    def _cost(self, launch: Launch, run_log: Path) -> Cost:
        if launch.provider == "codex":
            return codex_cost(self._files.lines(run_log), launch.model)
        return self._claude_usage.cost(run_log)
