"""Answer whether runs that touched over-budget files spent more and went over the cap more often.

Runs are compared per provider, because providers report different token classes, and apart for
the files a run read and the files it changed. A figure that is missing is `None`, never `0`.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import json
from statistics import median

from kensai.domain.code_quality.model import Population
from kensai.domain.run_sizes.model import BUDGET_LINES, CAP_TOKENS, Access, RunRecord

CLASSES = {
    "claude": ("input", "output", "thinking", "cache_read", "cache_write_1h", "cache_write_5m"),
    "codex": ("input", "cached_input", "cache_write_input", "output", "reasoning_output"),
}
CODEX_NOTE = "  Codex counts its cached input inside input as well as in cached_input."
Number = int | float


@dataclass(frozen=True)
class Group:
    runs: int
    no_cost: int
    medians: tuple[tuple[str, Number | None], ...]
    median_peak: Number | None
    over_cap: int
    measured: int

    @property
    def share(self) -> int | None:
        return None if not self.measured else int(100 * self.over_cap / self.measured + 0.5)


@dataclass(frozen=True)
class Half:
    over: Group
    within: Group
    none: int
    unsized: int


@dataclass(frozen=True)
class ProviderResult:
    provider: str
    read: Half
    changed: Half


@dataclass(frozen=True)
class Comparison:
    records: int
    providers: tuple[ProviderResult, ...]


def _median(values: list[int]) -> Number | None:
    if not values:
        return None
    value = median(values)
    return int(value) if value == int(value) else value


def _class_figure(record: RunRecord, name: str) -> int | None:
    figures = [tokens for _, class_name, tokens in record.cost.classes if class_name == name]
    return sum(figures) if figures else None


def _group(runs: list[RunRecord], classes: tuple[str, ...]) -> Group:
    peaks = [run.cost.peak_context for run in runs if run.cost.peak_context is not None]
    medians = tuple((name, _median([figure for run in runs
                                    if (figure := _class_figure(run, name)) is not None]))
                    for name in classes)
    return Group(len(runs), sum(1 for run in runs if run.cost.gap is not None), medians,
                 _median(peaks), sum(1 for peak in peaks if peak > CAP_TOKENS), len(peaks))


def _half(runs: list[RunRecord], access: Access, classes: tuple[str, ...]) -> Half:
    over, within, none, unsized = [], [], 0, 0
    for run in runs:
        files = [item for item in run.files
                 if item.access is access and item.population is not Population.TEST]
        if not files:
            none += 1
        elif any(item.lines is None for item in files):
            unsized += 1
        elif max(item.lines for item in files) > BUDGET_LINES:
            over.append(run)
        else:
            within.append(run)
    return Half(_group(over, classes), _group(within, classes), none, unsized)


def compare(records: Iterable[RunRecord]) -> Comparison:
    records = list(records)
    results = []
    for provider in sorted({record.provider for record in records}):
        runs = [record for record in records if record.provider == provider]
        classes = CLASSES.get(provider) or tuple(dict.fromkeys(
            name for run in runs for _, name, _ in run.cost.classes))
        results.append(ProviderResult(provider, _half(runs, Access.READ, classes),
                                      _half(runs, Access.CHANGED, classes)))
    return Comparison(len(records), tuple(results))


def _number(value: Number | None) -> str:
    return "not reported" if value is None else str(value)


def _group_lines(group: Group) -> list[str]:
    if not group.runs:
        return ["      No runs in this group."]
    pairs = " ".join(f"{name}={_number(value)}" for name, value in group.medians)
    lines = [f"      Median tokens: {pairs}"]
    if group.median_peak is None:
        lines.append("      Median peak context: not reported")
        lines.append("      Peak context over 250,000 tokens: "
                     "no run in this group has a peak context figure")
    else:
        lines.append(f"      Median peak context: {group.median_peak} tokens")
        lines.append(f"      Peak context over 250,000 tokens: {group.over_cap} of "
                     f"{group.measured} runs ({group.share}%)")
    if group.no_cost:
        lines.append(f"      Runs with no cost figure, left out of the medians: {group.no_cost}")
    return lines


def _half_lines(half: Half, heading: str, verb: str, noun: str) -> list[str]:
    return [f"  {heading}",
             f"    Runs whose largest production file {verb} is over budget: {half.over.runs}",
             *_group_lines(half.over),
             f"    Runs whose production files {verb} are all within budget: {half.within.runs}",
             *_group_lines(half.within),
             f"    Runs that {noun} no production file, left out of both groups: {half.none}",
             f"    Runs that {noun} a production file with no size, left out of both groups: "
             f"{half.unsized}"]


def render_text(comparison: Comparison, records_dir: str) -> str:
    if not comparison.records:
        return f"No run-size records in {records_dir}."
    lines = [f"Run size against cost: {comparison.records} run-size records from {records_dir}.",
             f"A production file is over budget when it has more than {BUDGET_LINES} "
             "counted lines."]
    for result in comparison.providers:
        lines += ["", f"Provider {result.provider}"]
        if result.provider == "codex":
            lines.append(CODEX_NOTE)
        lines += _half_lines(result.read, "Files read", "read", "read")
        lines += _half_lines(result.changed, "Files changed", "changed", "changed")
    return "\n".join(lines)


def _group_json(group: Group) -> dict:
    return {"runs": group.runs, "no_cost_figure": group.no_cost,
            "median_tokens": dict(group.medians), "median_peak_context": group.median_peak,
            "over_cap": group.over_cap, "over_cap_of": group.measured,
            "over_cap_percent": group.share}


def _half_json(half: Half) -> dict:
    return {"over_budget": _group_json(half.over), "within_budget": _group_json(half.within),
            "no_production_file": half.none, "production_file_not_sized": half.unsized}


def render_json(comparison: Comparison, records_dir: str) -> str:
    document = {
        "records": comparison.records, "records_dir": records_dir, "budget_lines": BUDGET_LINES,
        "cap_tokens": CAP_TOKENS,
        "providers": {result.provider: {"read": _half_json(result.read),
                                        "changed": _half_json(result.changed)}
                      for result in comparison.providers}}
    return json.dumps(document, indent=2) + "\n"
