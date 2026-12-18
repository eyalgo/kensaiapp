"""Judge a measurement against each language's file budgets and say whether it fails the build."""
from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

from kensai.domain.code_quality.model import (
    AnalysisResult, BaseSide, Breach, FileSize, GateReason, GateVerdict, InvalidOutput, MeasurementStatus,
    Population, SizeBudget, Unmeasured,
)


FILE_BUDGET = MappingProxyType({
    "JavaScript": 400,
    "Python": 400,
    "Rust": 400,
    "Shell": 400,
    "Swift": 400,
    "TypeScript": 400,
})
TEST_FILE_BUDGET = MappingProxyType(dict.fromkeys(FILE_BUDGET, 800))
BUDGETS = MappingProxyType({
    Population.PRODUCTION: FILE_BUDGET,
    Population.TEST: TEST_FILE_BUDGET,
})

_COUNTED_MEASURE = "physical lines"
_SIZE_MEASURE = "file size"
# A file in a measurement made for no change: one the base does not hold.
_NOT_AT_BASE = BaseSide(touched=True, lines=0, held=False)


def fails_its_budget(lines: int, base_lines: int, budget: int) -> bool:
    """Whether a file a change touched fails: over its budget, no smaller than at the base.

    The one statement of the rule. The size guard and the `code-quality` judgment both call it.
    """
    return lines > budget and lines >= base_lines


def _sizes(results: tuple[AnalysisResult, ...]) -> list[AnalysisResult]:
    return [result for result in results if result.measure == _SIZE_MEASURE]


def _over_budget(sizes: list[AnalysisResult]) -> list[tuple[AnalysisResult, FileSize, int]]:
    """Each measured file over its budget: its result, its counted lines and that budget."""
    found = []
    for result in sizes:
        if result.status is not MeasurementStatus.MEASURED:
            continue
        for row in result.rows:
            if isinstance(row, FileSize) and row.measure == _COUNTED_MEASURE:
                budget = BUDGETS[result.population][result.language]
                if row.value > budget:
                    found.append((result, row, budget))
    return found


def over_budget_paths(results: tuple[AnalysisResult, ...]) -> tuple[str, ...]:
    """The files whose base side `judge` needs."""
    return tuple(row.path for _, row, _ in _over_budget(_sizes(results)))


def _breaches(
    sizes: list[AnalysisResult], setting: SizeBudget, base: Mapping[str, BaseSide] | None,
) -> tuple[Breach, ...]:
    breaches = []
    for result, row, budget in _over_budget(sizes):
        side = _NOT_AT_BASE if base is None else base[row.path]
        fails = (setting is SizeBudget.FAIL and side.touched
                 and fails_its_budget(row.value, side.lines, budget))
        breaches.append(Breach(row.path, result.language, row.value, budget, result.population,
                               side.lines, fails, side.held))
    return tuple(breaches)


def _unmeasured(sizes: list[AnalysisResult]) -> tuple[Unmeasured, ...]:
    found: dict[str, Unmeasured] = {}
    for result in sizes:
        if result.status is MeasurementStatus.NOT_INSTALLED:
            for path in result.sources:
                found.setdefault(path, Unmeasured(
                    path, result.language, f"{result.analyzer} is not installed."))
        for row in result.rows:
            if isinstance(row, InvalidOutput):
                found.setdefault(row.path, Unmeasured(
                    row.path, result.language,
                    f"The output from {row.tool} {row.version} for this file is invalid: "
                    f"{row.defect}"))
    return tuple(found.values())


def _missing(results: tuple[AnalysisResult, ...]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(result.analyzer for result in results
                               if result.status is MeasurementStatus.NOT_INSTALLED))


def judge(results: tuple[AnalysisResult, ...], setting: SizeBudget, *,
          owners_mac: bool, base: Mapping[str, BaseSide] | None = None,
          base_revision: str | None = None) -> GateVerdict:
    """Which files are over budget, which production files are unmeasured, and why it fails.

    `base` gives the base side of every path `over_budget_paths` names, and `base_revision`
    names that base. With neither, the measurement is made for no change, and every file counts
    as one the base does not hold.
    """
    sizes = _sizes(results)
    production = [result for result in sizes if result.population is Population.PRODUCTION]
    breaches = _breaches(sizes, setting, base)
    unmeasured, missing = _unmeasured(production), _missing(results)
    failing = setting is SizeBudget.FAIL
    reasons = tuple(reason for reason, holds in (
        (GateReason.MISSING_ANALYZER, bool(missing) and not owners_mac),
        (GateReason.BREACH, any(breach.fails for breach in breaches)),
        (GateReason.UNMEASURED, failing and bool(unmeasured) and not owners_mac),
    ) if holds)
    return GateVerdict(setting, tuple(sorted(FILE_BUDGET.items())),
                       tuple(sorted(TEST_FILE_BUDGET.items())), breaches, unmeasured,
                       missing, owners_mac, reasons, base_revision)
