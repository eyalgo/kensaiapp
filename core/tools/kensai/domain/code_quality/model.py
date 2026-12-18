"""Measurement values keep absence distinct from a measured zero or empty result."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
import hashlib
import json


class MeasurementStatus(str, Enum):
    MEASURED = "measured"
    FAILED = "failed"
    MISSING = "missing"
    NOT_INSTALLED = "not-installed"
    TOOL_OUTPUT_INVALID = "tool-output-invalid"
    INAPPLICABLE = "inapplicable"


class Population(str, Enum):
    PRODUCTION = "production"
    TEST = "test"


class RunOutcome(str, Enum):
    COMPLETE = "complete"
    INCOMPLETE = "incomplete"
    FAILED = "failed"


class SizeBudget(str, Enum):
    """What a product's measurement does with a production file over its file budget."""
    FAIL = "fail"
    REPORT = "report"


class ScopeError(ValueError):
    """The entry point reports an invalid or unreadable source scope to the caller."""


def _require_immutable(value: object) -> None:
    if isinstance(value, tuple):
        for item in value:
            _require_immutable(item)
    elif not isinstance(value, (str, bytes, int, float, bool, type(None), Enum)):
        raise TypeError("measurement values must be immutable")


@dataclass(frozen=True)
class Measurement:
    status: MeasurementStatus
    analyzer: str
    definition: str
    value: int | float | tuple | None = None
    reason: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.status, MeasurementStatus):
            raise TypeError("measurement status must be a MeasurementStatus")
        _require_immutable(self.value)
        if self.status is MeasurementStatus.MEASURED:
            if self.value is None:
                raise ValueError("a measured value is required")
        elif self.value is not None or not self.reason.strip():
            raise ValueError("an unavailable measurement requires a reason and no value")


@dataclass(frozen=True)
class QualityConfig:
    language_roots: tuple[tuple[str, tuple[str, ...]], ...]
    exclusions: tuple[str, ...]
    production_patterns: tuple[str, ...]
    test_patterns: tuple[str, ...]
    tools_manifest: str
    size_budget: SizeBudget | None = None

    def __post_init__(self) -> None:
        for value in (self.language_roots, self.exclusions,
                      self.production_patterns, self.test_patterns):
            if not isinstance(value, tuple):
                raise TypeError("configuration collections must be tuples")
            _require_immutable(value)
        for entry in self.language_roots:
            if not isinstance(entry, tuple) or len(entry) != 2:
                raise TypeError("each language needs a name and a tuple of roots")
            language, roots = entry
            if not isinstance(language, str) or not isinstance(roots, tuple):
                raise TypeError("language roots must be named tuples of paths")
            if not roots:
                raise ValueError(f"language {language} has no configured roots")
        if not isinstance(self.tools_manifest, str) or not self.tools_manifest:
            raise ValueError("an analyzer manifest reference is required")
        if self.size_budget is not None and not isinstance(self.size_budget, SizeBudget):
            raise TypeError("the size budget setting must be a SizeBudget")


@dataclass(frozen=True)
class SourceFile:
    path: str
    language: str
    population: Population
    content: bytes


@dataclass(frozen=True)
class ExcludedSource:
    path: str
    reason: str


@dataclass(frozen=True)
class SourceSelection:
    files: tuple[SourceFile, ...]
    excluded: tuple[ExcludedSource, ...]
    empty_languages: tuple[str, ...]


@dataclass(frozen=True)
class SourceSnapshot:
    revision: str
    files: tuple[SourceFile, ...]
    excluded: tuple[ExcludedSource, ...]
    identity: str


@dataclass(frozen=True)
class QualityReport:
    revision: str
    identity: str
    files: tuple[SourceFile, ...]
    measurements: tuple[Measurement, ...]
    outcome: RunOutcome
    results: tuple[AnalysisResult, ...] = ()
    config_identity: str = ""
    tools: tuple[tuple[str, str], ...] = ()
    roots: tuple[tuple[str, tuple[str, ...]], ...] = ()
    excluded: tuple[ExcludedSource, ...] = ()
    error: str = ""
    gate: GateVerdict | None = None


def snapshot_identity(
    files: tuple[SourceFile, ...], config: QualityConfig, tools: tuple[tuple[str, str], ...],
) -> str:
    """Hash only measured inputs, independent of inventory/tool order and revision labels."""
    payload = {
        "sources": [
            (item.path, item.language, item.population.value,
             hashlib.sha256(item.content).hexdigest())
            for item in sorted(files, key=lambda source: source.path)
        ],
        "configuration": asdict(config),
        "tools": sorted(tools),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class FileSize:
    path: str
    measure: str
    value: int
    analyzer: str = "scc"
    definition: str = "scc native per-file counters"


@dataclass(frozen=True)
class Clone:
    first_path: str
    first_start: int
    first_end: int
    second_path: str
    second_start: int
    second_end: int
    lines: int
    analyzer: str = "jscpd"
    definition: str = ("exact token clones; jscpd 5.4.3 defaults: mild mode, minimum 5 lines "
                       "and 50 tokens")


@dataclass(frozen=True)
class FunctionMetric:
    path: str
    name: str
    start: int
    end: int | None
    size: int
    cyclomatic: int
    analyzer: str
    size_definition: str
    complexity_definition: str


class LintSeverity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"
    STYLE = "style"


@dataclass(frozen=True)
class Diagnostic:
    path: str
    line: int
    column: int
    end_line: int
    end_column: int
    severity: LintSeverity
    code: int
    message: str


@dataclass(frozen=True)
class InvalidOutput:
    """One file's measure that an installed analyzer's output could not support.

    It carries no value: the measure is not measured. The level is data, so a later change can
    raise one tool's entries from info without a schema change.
    """
    tool: str
    version: str
    path: str
    measure: str
    defect: str
    level: str = "info"
    status: MeasurementStatus = field(default=MeasurementStatus.TOOL_OUTPUT_INVALID, init=False)

    def __post_init__(self) -> None:
        for name in ("tool", "version", "path", "measure", "defect", "level"):
            if not getattr(self, name).strip():
                raise ValueError(f"an invalid-output entry needs its {name}")


@dataclass(frozen=True)
class AnalysisResult:
    analyzer: str
    required: str
    language: str
    population: Population
    measure: str
    sources: tuple[str, ...]
    status: MeasurementStatus
    rows: tuple[FileSize | Clone | FunctionMetric | Diagnostic | InvalidOutput, ...]
    reason: str = ""


def run_outcome(results: tuple[AnalysisResult, ...]) -> RunOutcome:
    """Failures dominate gaps; invalid-output entries are information and change neither."""
    statuses = {result.status for result in results}
    if statuses & {MeasurementStatus.FAILED, MeasurementStatus.MISSING}:
        return RunOutcome.FAILED
    if MeasurementStatus.NOT_INSTALLED in statuses:
        return RunOutcome.INCOMPLETE
    return RunOutcome.COMPLETE


@dataclass(frozen=True)
class BaseSide:
    """A file as a change's base holds it, beside the measured code."""
    touched: bool
    """Whether the file's content differs between the base and the measured code."""
    lines: int
    """Counted lines at the base; 0 when the base does not hold the file."""
    held: bool = True
    """Whether the base holds the file at all."""


@dataclass(frozen=True)
class Breach:
    """A file whose physical lines exceed its language's budget for its population."""
    path: str
    language: str
    lines: int
    budget: int
    population: Population
    base_lines: int = 0
    """Counted lines at the base; 0 when the base does not hold the file."""
    fails: bool = True
    """Whether it fails the measurement, or is only listed."""
    held_at_base: bool = False


@dataclass(frozen=True)
class Unmeasured:
    """A production file whose size no analyzer measured, and why."""
    path: str
    language: str
    reason: str


class GateReason(str, Enum):
    MISSING_ANALYZER = "missing analyzer"
    BREACH = "over budget"
    UNMEASURED = "size not measured"


@dataclass(frozen=True)
class GateVerdict:
    """Whether a measurement fails the build, and each reason it does."""
    setting: SizeBudget
    budgets: tuple[tuple[str, int], ...]
    test_budgets: tuple[tuple[str, int], ...]
    breaches: tuple[Breach, ...]
    unmeasured: tuple[Unmeasured, ...]
    missing: tuple[str, ...]
    owners_mac: bool
    reasons: tuple[GateReason, ...]
    base_revision: str | None = None
    """The change's base the sizes were judged against; None for a measurement of no change."""

    @property
    def fails(self) -> bool:
        return bool(self.reasons)
