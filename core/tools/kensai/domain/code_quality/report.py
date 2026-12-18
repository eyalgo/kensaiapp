"""Deterministic views of the same native measurements, and the size-budget verdict beside them."""
from __future__ import annotations

from dataclasses import asdict
import json

from kensai.domain.code_quality.model import (
    Breach, Clone, Diagnostic, FileSize, FunctionMetric, GateReason, GateVerdict, InvalidOutput,
    MeasurementStatus, Population, QualityReport, RunOutcome, SizeBudget,
)


COMPLETE = (
    "Measurement complete. Function size, complexity, duplication and "
    "ShellCheck findings never fail this measurement."
)
INCOMPLETE = ("Measurement incomplete because tools are not installed. Review the unmeasured "
              "results below. Install the listed versions and run the "
                  "measurement again for full coverage.")
INVALID_OUTPUT = ("Measurement incomplete because some tool output is invalid. Review the "
                  "affected results below. These entries are information, not execution "
                  "failures.")
INCOMPLETE_AND_INVALID_OUTPUT = (
    "Measurement incomplete because tools are not installed and some tool output is invalid. "
    "Review the unmeasured results below. Install the listed versions for the tools that are "
    "not installed to improve coverage.")
FAILED = "Measurement incomplete. Do not use this run as a complete code-quality report."
MEASUREMENT_FAILS = "This measurement fails."
FAILS_BELOW = (MEASUREMENT_FAILS + " Each reason it fails for is listed under Size budget "
               "below.")
FAIL_AND_WITHIN = ("No measured production file or test file is over its size budget. The size "
                   "budget is set to fail.")
FAIL_AND_ONLY_LISTED = (
    "No file over its size budget fails this measurement. Each one listed under Size budget was "
    "not touched by the change, or the change left it with fewer counted lines than at the base. "
    "The size budget is set to fail.")
CHANGE_BASE = "Change base: {base}. Each file's counted lines at the base are read at this revision."
NO_CHANGE_BASE = (
    "Change base: none. This measurement was made for no change, so every file counts as one the "
    "base does not hold, with 0 counted lines there.")
REPORT_ONLY = ("The size budget is set to report. A production file or a test file over its "
               "budget is listed under Size budget and does not fail this measurement.")
NOT_JUDGED = ("The size budget was not judged, because this measurement was made without a "
              "size budget setting.")
SETTING = {
    SizeBudget.FAIL: (
        "Size budget setting: fail. A file the change touched is one whose content differs "
        "between the change's base and the measured revision, and a file the base does not hold "
        "counts 0 lines there. A file over its budget fails this measurement when the change "
        "touched it and left it with no fewer counted lines than at the base, and so does a "
        "production file whose size was not measured. A file over its budget that the change did "
        "not touch, or that the change left with fewer counted lines than at the base, is listed "
        "here and does not fail this measurement."),
    SizeBudget.REPORT: ("Size budget setting: report. A production file or a test file over its "
                        "budget is listed here and does not fail this measurement."),
}
COUNTING = ("A file's size is its physical lines, as scc counts them, for a production file and a "
            "test file alike. A file at its budget is within it, and one line more is over. No "
            "line of a test file counts toward a production file's size.")
OWNERS_MAC = ("This measurement ran under the owner's Mac ask (--gate-owners-mac). An analyzer "
              "that is not installed, or a production file whose size was not measured, is "
              "listed here and does not fail this measurement.")
WHY = {
    GateReason.MISSING_ANALYZER: (
        "An analyzer is not installed, and every analyzer is required. Install each one listed "
        "under Analyzers not installed at its pinned version, then measure again."),
    GateReason.BREACH: (
        "A file over its size budget has no fewer counted lines than at the change's base, and "
        "the size budget is set to fail. Each file marked fails under Files over budget ends "
        "within its budget, or with fewer counted lines than it has at the base. A production "
        "file shrinks as one piece of it moves out, or as it is split, until it is within its "
        "budget or smaller than at the base. A test file shrinks as a piece moves out of the "
        "production file it tests, the piece's tests moving with it into that piece's own test "
        "file, or as it is split by topic into test files of its own, among other ways. A file "
        "marked listed fails nothing."),
    GateReason.UNMEASURED: (
        "A production file's size was not measured, and the size budget is set to fail. Resolve "
        "the reason given for each file listed under Production files whose size was not "
        "measured, then measure again."),
}
NOTHING_FAILS = "Nothing in the size budget or the analyzers fails this measurement."
_BUDGET_NAME = {Population.PRODUCTION: "file budget", Population.TEST: "test file budget"}


def has_invalid_output(report: QualityReport) -> bool:
    return any(isinstance(row, InvalidOutput)
               for result in report.results for row in result.rows)


def measurement_line(report: QualityReport) -> str:
    invalid = has_invalid_output(report)
    if report.outcome is RunOutcome.FAILED:
        return FAILED
    if report.outcome is RunOutcome.INCOMPLETE:
        return INCOMPLETE_AND_INVALID_OUTPUT if invalid else INCOMPLETE
    return INVALID_OUTPUT if invalid else COMPLETE


def size_budget_line(report: QualityReport) -> str:
    """What the verdict says about the build, in the words the summary and the command share."""
    gate = report.gate
    if gate is None:
        return NOT_JUDGED
    if gate.fails:
        return FAILS_BELOW
    if gate.setting is SizeBudget.REPORT:
        return REPORT_ONLY
    return FAIL_AND_ONLY_LISTED if gate.breaches else FAIL_AND_WITHIN


def headline(report: QualityReport) -> str:
    return measurement_line(report) + "\n" + size_budget_line(report)


def failing_sentences(gate: GateVerdict) -> tuple[str, ...]:
    """One whole sentence per analyzer, file over budget or unmeasured file that fails the
    measurement, in the order of the reasons. The command and the walk both quote them."""
    sentences = []
    if GateReason.MISSING_ANALYZER in gate.reasons:
        sentences.extend(f"{name} is not installed, and every analyzer is required."
                         for name in gate.missing)
    if GateReason.BREACH in gate.reasons:
        sentences.extend(_breach_sentence(item, gate.base_revision)
                         for item in gate.breaches if item.fails)
    if GateReason.UNMEASURED in gate.reasons:
        sentences.extend(f"The size of {item.path} was not measured. {item.reason}"
                         for item in gate.unmeasured)
    return tuple(sentences)


def _breach_sentence(item: Breach, base_revision: str | None) -> str:
    owed = f"over the {item.language} {_BUDGET_NAME[item.population]} of {item.budget} lines"
    if base_revision is None:
        return f"{item.path} has {item.lines} lines, {owed}."
    if item.held_at_base:
        return (f"{item.path} has {item.base_lines} lines at the base and {item.lines} now, "
                f"{owed}.")
    return f"{item.path} has {item.lines} lines, {owed}, and the change's base does not hold it."


def _gate_json(gate: GateVerdict | None) -> dict | None:
    if gate is None:
        return None
    return {"setting": gate.setting.value, "base": gate.base_revision,
            "budgets": dict(gate.budgets),
            "test_budgets": dict(gate.test_budgets),
            "breaches": [asdict(item) for item in gate.breaches],
            "unmeasured": [asdict(item) for item in gate.unmeasured],
            "missing": list(gate.missing), "owners_mac": gate.owners_mac,
            "reasons": [reason.value for reason in gate.reasons], "fails": gate.fails}


def render_json(report: QualityReport) -> str:
    document = {"schema": 1, "revision": report.revision, "identity": report.identity,
        "config_identity": report.config_identity, "tools": dict(report.tools),
        "roots": dict(report.roots), "outcome": report.outcome.value, "error": report.error,
        "files": [{"path": source.path, "language": source.language,
                   "population": source.population.value} for source in report.files],
        "excluded": [asdict(source) for source in report.excluded],
        "results": [asdict(result) for result in report.results],
        "gate": _gate_json(report.gate)}
    return json.dumps(document, sort_keys=True, indent=2) + "\n"


def _cell(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _table(lines: list[str], columns: str, rows: list[tuple]) -> None:
    lines.extend([columns, "|" + "---|" * (columns.count("|") - 1)])
    lines.extend("| " + " | ".join(_cell(value) for value in row) + " |" for row in rows)
    lines.append("")


def _size_budget_section(gate: GateVerdict) -> list[str]:
    lines = ["## Size budget", "", SETTING[gate.setting], "", COUNTING, ""]
    if gate.owners_mac:
        lines.extend([OWNERS_MAC, ""])
    lines.extend(["### File budgets per language", ""])
    test_budgets = dict(gate.test_budgets)
    _table(lines, "| Language | Production file budget (lines) | Test file budget (lines) |",
           [(language, budget, test_budgets[language]) for language, budget in gate.budgets])
    lines.extend(["### Files over budget", ""])
    if gate.breaches:
        _table(lines, "| Source location | Language | Kind | Lines at the base | Lines | Budget "
               "| Verdict |",
               [(item.path, item.language, item.population.value, item.base_lines, item.lines,
                 item.budget, "fails" if item.fails else "listed")
                for item in gate.breaches])
    else:
        lines.extend(["No measured production file or test file is over its budget.", ""])
    lines.extend(["### Production files whose size was not measured", ""])
    if gate.unmeasured:
        _table(lines, "| Source location | Language | Reason |",
               [(item.path, item.language, item.reason) for item in gate.unmeasured])
    else:
        lines.extend(["Every production file's size was measured.", ""])
    lines.extend(["### Analyzers not installed", ""])
    if gate.missing:
        _table(lines, "| Analyzer |", [(name,) for name in gate.missing])
    else:
        lines.extend(["Every analyzer is installed.", ""])
    lines.extend(["### Why this measurement fails", ""])
    lines.extend(line for reason in gate.reasons for line in (WHY[reason], ""))
    if not gate.fails:
        lines.extend([NOTHING_FAILS, ""])
    return lines


def _change_base_lines(gate: GateVerdict | None) -> tuple[str, ...]:
    """The base the verdict's sizes were read at; a report with no verdict names none."""
    if gate is None:
        return ()
    if gate.base_revision is None:
        return (NO_CHANGE_BASE,)
    return (CHANGE_BASE.format(base=gate.base_revision),)


def render_summary(report: QualityReport) -> str:
    lines = ["# Code-quality measurements", "", headline(report), "",
        f"Measured revision: {report.revision}", *_change_base_lines(report.gate),
        f"Source content identity: {report.identity}",
        f"Scope configuration identity: {report.config_identity}", ""]
    if report.error:
        lines.extend([report.error, ""])
    if report.gate is not None:
        lines.extend(_size_budget_section(report.gate))
    lines.extend(f"{name}: {identity}." for name, identity in report.tools)
    lines.extend(f"Configured root: {root}. Language: {language}."
                 for language, roots in report.roots for root in roots)
    lines.extend(["", "Function measurements follow each analyzer's own function boundaries. "
                  "Python lambdas count as part of their enclosing function. "
                  "Swift closures follow Lizard's definition.", "",
                  "ShellMetrics reports structural cyclomatic complexity. "
                  "Short-circuit boolean operators are not counted by this definition.", ""])
    for population in Population:
        lines.extend(["## " + ("Production source" if population is Population.PRODUCTION
                               else "Test source"), ""])
        results = [row for row in report.results if row.population is population]
        if not any(row.sources for row in results):
            lines.extend([f"No source selected for {population.value} source. "
                          "No measurements were made for this population.", ""])
        sizes, functions, clones, diagnostics, entries = [], [], [], [], []
        totals = {}
        for result in results:
            if result.status is MeasurementStatus.NOT_INSTALLED:
                scope = f"{result.language}, {population.value} source: {', '.join(result.sources)}"
                lines.append(
                    f"Not measured: {result.measure} for {scope}. "
                    f"{result.reason.rstrip('.')}. "
                    f"Required {result.analyzer} version: {result.required}."
                )
            elif result.status in (MeasurementStatus.FAILED, MeasurementStatus.MISSING):
                lines.append(f"{result.status.value.capitalize()}: {result.reason}")
            elif result.status is MeasurementStatus.INAPPLICABLE:
                lines.append(f"No source candidates for {result.language} under the configured "
                             "roots. No measurements were made for this language.")
            elif result.measure == "functions":
                populated = {row.path for row in result.rows
                             if isinstance(row, (FunctionMetric, InvalidOutput))}
                lines.extend(f"No functions were found in {path}. Function size and cyclomatic "
                             "complexity are inapplicable." for path in result.sources
                             if path not in populated)
            elif not result.rows and result.measure == "duplication":
                lines.append("No duplicated blocks were found in this population.")
            elif not result.rows and result.measure == "lint":
                lines.append("ShellCheck reported no findings for the selected Shell source.")
            for row in result.rows:
                if isinstance(row, FileSize):
                    sizes.append((row.path, result.language, row.measure, row.value,
                                  row.analyzer, row.definition, "Measured", ""))
                    key = (result.language, row.measure, row.analyzer, row.definition)
                    totals[key] = totals.get(key, 0) + row.value
                elif isinstance(row, FunctionMetric):
                    for measure, value, definition in (
                        ("function size", row.size, row.size_definition),
                        ("cyclomatic complexity", row.cyclomatic, row.complexity_definition),
                    ):
                        functions.append((f"{row.path}:{row.start}", row.name, measure, value,
                                          row.analyzer, definition, "Measured", ""))
                elif isinstance(row, Clone):
                    clones.append(
                        (
                            f"{row.first_path}:{row.first_start}-{row.first_end}",
                            f"{row.second_path}:{row.second_start}-{row.second_end}",
                            "duplicated lines",
                            row.lines,
                            row.analyzer,
                            row.definition,
                            "Measured",
                            "",
                        )
                    )
                elif isinstance(row, Diagnostic):
                    diagnostics.append((f"{row.path}:{row.line}:{row.column}", row.severity.value,
                                        f"SC{row.code}", row.message))
                elif isinstance(row, InvalidOutput):
                    entries.append(
                        f"{row.level.capitalize()}: {row.measure} was not measured for "
                        f"{row.path}, {population.value} source. The output from {row.tool} "
                        f"{row.version} is invalid: {row.defect}")
        if entries:
            lines.extend(["", *entries])
        lines.extend(["", "### File size", ""])
        _table(lines, "| Source location | Language | Measure | Value | Analyzer | "
            "Counting definition | Status | Reason |", sizes)
        lines.extend(["### Function size and cyclomatic complexity", ""])
        _table(lines, "| Source location | Function | Measure | Value | Analyzer | "
            "Counting definition | Status | Reason |", functions)
        lines.extend(["### Totals by counting definition", ""])
        _table(lines, "| Language | Measure | Value | Analyzer | Counting definition | "
            "Status | Reason |",
               [(lang, measure, value, analyzer, definition, "Measured", "")
                for (lang, measure, analyzer, definition), value in sorted(totals.items())])
        lines.extend(["### Duplicated blocks", ""])
        _table(lines, "| First source location | Second source location | Measure | "
            "Value | Analyzer | Counting definition | Status | Reason |", clones)
        lines.extend(["### ShellCheck findings", ""])
        _table(lines, "| Source location | Severity | Diagnostic | Message |", diagnostics)
    lines.extend(["Production source and test source are checked separately for duplication. "
                  "Matches between production source and test source are not measured.", ""])
    lines.extend(_excluded_section(report))
    return "\n".join(lines) + "\n"


def _excluded_section(report: QualityReport) -> list[str]:
    """The summary's last section: each source candidate the scope excluded, and why."""
    lines = ["## Excluded source candidates", ""]
    if report.excluded:
        _table(lines, "| Source location | Exclusion reason |",
               [(row.path, row.reason) for row in report.excluded])
    else:
        lines.append("No source candidates were excluded.")
    return lines
