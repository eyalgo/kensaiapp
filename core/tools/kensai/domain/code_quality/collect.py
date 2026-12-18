"""One local operation with explicit coverage gaps and a stable-input completion check."""
from __future__ import annotations

from dataclasses import dataclass

from kensai.domain.code_quality.budget import judge, over_budget_paths
from kensai.domain.code_quality.model import (
    AnalysisResult, GateVerdict, MeasurementStatus, Population, QualityReport, RunOutcome,
    SizeBudget, SourceSnapshot, run_outcome,
)
from kensai.domain.code_quality.effects import (
    Analyzer, BaseReader, ReportStore, SnapshotReader,
)
from kensai.ports.code_quality import AnalysisError, ToolNotInstalled


@dataclass(frozen=True)
class AnalyzerJob:
    name: str
    version: str
    languages: tuple[str, ...]
    measure: str
    analyzer: Analyzer


class Collector:
    def __init__(self, *, reader: SnapshotReader, store: ReportStore,
                 jobs: tuple[AnalyzerJob, ...], config_identity: str,
                 tools: tuple[tuple[str, str], ...],
                 roots: tuple[tuple[str, tuple[str, ...]], ...],
                 setting: SizeBudget | None, base_reader: BaseReader | None,
                 owners_mac: bool = False) -> None:
        self._base_reader = base_reader
        self._setting = setting
        self._owners_mac = owners_mac
        self._reader = reader
        self._store = store
        self._jobs = jobs
        self._config = config_identity
        self._tools = tools
        self._roots = roots

    def snapshot(self):
        return self._reader.take()

    def run(self) -> QualityReport:
        self._store.invalidate()
        snapshot = self._reader.take()
        results = []
        for population in Population:
            for language, _ in self._roots:
                sources = tuple(source for source in snapshot.files
                                if source.population is population and source.language == language)
                for job in self._jobs:
                    if language not in job.languages:
                        continue
                    status, rows, reason = MeasurementStatus.MEASURED, (), ""
                    if not sources:
                        status, reason = MeasurementStatus.INAPPLICABLE, "no-files"
                    else:
                        try:
                            rows = job.analyzer.analyze(sources)
                        except ToolNotInstalled as exc:
                            status, reason = MeasurementStatus.NOT_INSTALLED, str(exc)
                        except AnalysisError as exc:
                            status, reason = MeasurementStatus.FAILED, str(exc)
                    results.append(
                        AnalysisResult(
                            job.name,
                            job.version,
                            language,
                            population,
                            job.measure,
                            tuple(source.path for source in sources),
                            status,
                            rows,
                            reason,
                        )
                    )
        outcome = run_outcome(tuple(results))
        error = ""
        if self._reader.take().identity != snapshot.identity:
            outcome = RunOutcome.FAILED
            error = ("Source changed during measurement. Run the measurement again against "
                     "a stable source snapshot.")
        gate = self._judge(tuple(results), snapshot)
        report = QualityReport(snapshot.revision, snapshot.identity, snapshot.files, (), outcome,
            tuple(results), self._config, self._tools, self._roots, snapshot.excluded, error, gate)
        self._store.publish(report)
        return report

    def _judge(self, results: tuple[AnalysisResult, ...],
               snapshot: SourceSnapshot) -> GateVerdict | None:
        if self._setting is None:
            return None
        if self._base_reader is None:
            return judge(results, self._setting, owners_mac=self._owners_mac)
        sources = {source.path: source for source in snapshot.files}
        sides = {path: self._base_reader.side(sources[path])
                 for path in over_budget_paths(results)}
        return judge(results, self._setting, owners_mac=self._owners_mac, base=sides,
                     base_revision=self._base_reader.revision())
