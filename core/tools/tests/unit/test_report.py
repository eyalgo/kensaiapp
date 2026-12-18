"""Reports preserve the same statuses, definitions and populations in both formats."""
import json
from dataclasses import replace

import pytest

from kensai.domain.code_quality.model import (
    AnalysisResult, Breach, FunctionMetric, GateReason, GateVerdict, InvalidOutput,
    MeasurementStatus, Population, RunOutcome, SizeBudget, Unmeasured,
)
from kensai.domain.code_quality.report import (
    failing_sentences, headline, render_json, render_summary,
)
from kensai.ports.code_quality import ToolNotInstalled
from test_collect import setup_collection


def test_report_order_and_summary_match_json():
    collector, _, _, _ = setup_collection()
    report = collector.run()
    document = json.loads(render_json(report))
    summary = render_summary(report)
    assert document["outcome"] == "complete"
    assert document["identity"] == "identity"
    assert [row["population"] for row in document["results"]] == ["production", "test"]
    assert "Production source" in summary and "Test source" in summary
    assert "9000" in summary and "physical lines" in summary
    assert summary == render_summary(report)


def test_missing_tools_never_look_clean():
    collector, _, analyzer, _ = setup_collection()
    analyzer.analyze.side_effect = ToolNotInstalled("scc is not installed")
    summary = render_summary(collector.run())
    assert "Measurement incomplete because tools are not installed." in summary
    assert "scc" in summary and "Not measured:" in summary
    assert "Measurement complete." not in summary


def test_each_empty_function_file_is_explicit_in_a_mixed_batch():
    collector, _, _, _ = setup_collection()
    result = AnalysisResult(
        "rust-code-analysis", "0.0.25", "Python", Population.PRODUCTION, "functions",
        ("src/functions.py", "src/constants.py"), MeasurementStatus.MEASURED,
        (FunctionMetric("src/functions.py", "f", 1, 2, 2, 1,
                        "rust-code-analysis", "native SLOC", "native CCN"),),
    )
    summary = render_summary(replace(collector.run(), results=(result,)))
    assert ("No functions were found in src/constants.py. Function size and cyclomatic "
            "complexity are inapplicable.") in summary
    assert "No functions were found in src/functions.py" not in summary
    assert "src/functions.py:1" in summary


@pytest.mark.parametrize(("analyzer", "missing"), [
    ("Lizard", "swiftc"), ("ShellMetrics", "/missing/bash"),
])
def test_unavailable_summary_names_the_actual_missing_prerequisite(analyzer, missing):
    collector, _, _, _ = setup_collection()
    result = AnalysisResult(
        analyzer, "1.0.0", "Swift", Population.PRODUCTION, "functions",
        ("src/a.swift",), MeasurementStatus.NOT_INSTALLED, (), f"{missing} is not installed",
    )
    summary = render_summary(replace(
        collector.run(), outcome=RunOutcome.INCOMPLETE, results=(result,),
    ))
    assert f"{missing} is not installed" in summary
    assert f"{analyzer} is not installed" not in summary
    assert "Not measured: functions" in summary


def test_missing_result_remains_distinct_from_failed_in_both_formats():
    collector, _, _, _ = setup_collection()
    result = AnalysisResult(
        "scc", "4.1.0", "Python", Population.PRODUCTION, "file size",
        ("src/a.py",), MeasurementStatus.MISSING, (), "no counter returned",
    )
    report = replace(collector.run(), outcome=RunOutcome.FAILED, results=(result,))
    assert json.loads(render_json(report))["results"][0]["status"] == "missing"
    assert "Missing: no counter returned" in render_summary(report)
    assert "Failed: no counter returned" not in render_summary(report)


DEFECT = "function paths= at line 0 is not declared in the file"


def invalid_shell_result(*, with_good_file=True):
    rows = (FunctionMetric("src/b.sh", "f", 1, 2, 2, 1, "ShellMetrics", "LLOC", "CCN"),
            InvalidOutput("ShellMetrics", "0.5.0", "src/a.sh", "functions", DEFECT))
    return AnalysisResult("ShellMetrics", "0.5.0", "Shell", Population.PRODUCTION, "functions",
                          ("src/a.sh", "src/b.sh"), MeasurementStatus.MEASURED, rows)


def test_invalid_tool_output_is_listed_in_json_and_shown_at_info_level():
    collector, _, _, _ = setup_collection()
    report = replace(collector.run(), results=(invalid_shell_result(),))
    assert report.outcome is RunOutcome.COMPLETE
    entry = json.loads(render_json(report))["results"][0]["rows"][1]
    assert entry == {"tool": "ShellMetrics", "version": "0.5.0", "path": "src/a.sh",
                     "measure": "functions", "defect": DEFECT, "level": "info",
                     "status": "tool-output-invalid"}
    summary = render_summary(report)
    assert ("Measurement incomplete because some tool output is invalid. Review the affected "
            "results below. These entries are information, not execution failures.") in summary
    assert ("Info: functions was not measured for src/a.sh, production source. The output from "
            f"ShellMetrics 0.5.0 is invalid: {DEFECT}") in summary
    assert "Measurement complete." not in summary
    assert "No functions were found in src/a.sh" not in summary
    assert "Not measured:" not in summary and "Failed:" not in summary


def test_invalid_output_and_missing_tools_are_stated_apart():
    collector, _, _, _ = setup_collection()
    missing = AnalysisResult("scc", "4.1.0", "Python", Population.PRODUCTION, "file size",
                             ("src/a.py",), MeasurementStatus.NOT_INSTALLED, (),
                             "scc is not installed")
    report = replace(collector.run(), outcome=RunOutcome.INCOMPLETE,
                     results=(invalid_shell_result(), missing))
    summary = render_summary(report)
    assert ("Measurement incomplete because tools are not installed and some tool output is "
            "invalid. Review the unmeasured results below. Install the listed versions for the "
            "tools that are not installed to improve coverage.") in summary
    info = [line for line in summary.splitlines() if line.startswith("Info: ")]
    not_measured = [line for line in summary.splitlines() if line.startswith("Not measured: ")]
    assert len(info) == 1 and len(not_measured) == 1


def test_a_failed_run_keeps_the_failure_headline_beside_info_entries():
    collector, _, _, _ = setup_collection()
    report = replace(collector.run(), outcome=RunOutcome.FAILED, results=(invalid_shell_result(),))
    summary = render_summary(report)
    assert "Measurement incomplete. Do not use this run as a complete code-quality report." in summary
    assert "Info: functions was not measured for src/a.sh" in summary


def failing_report(setting=SizeBudget.FAIL):
    collector, _, _, _ = setup_collection(setting)
    return collector.run()


def test_json_carries_the_gate():
    document = json.loads(render_json(failing_report()))
    assert document["gate"] == {
        "setting": "fail", "budgets": {name: 400 for name in (
            "JavaScript", "Python", "Rust", "Shell", "Swift", "TypeScript")},
        "breaches": [
            {"path": "src/a.py", "language": "Python", "lines": 9000, "budget": 400,
             "population": "production", "base_lines": 0, "fails": True,
             "held_at_base": False},
            {"path": "tests/a.py", "language": "Python", "lines": 9000, "budget": 800,
             "population": "test", "base_lines": 0, "fails": True, "held_at_base": False}],
        "base": None,
        "test_budgets": {name: 800 for name in (
            "JavaScript", "Python", "Rust", "Shell", "Swift", "TypeScript")},
        "unmeasured": [], "missing": [], "owners_mac": False, "reasons": ["over budget"],
        "fails": True}


def test_json_gate_is_null_without_a_verdict():
    document = json.loads(render_json(replace(failing_report(), gate=None)))
    assert document["gate"] is None


SETTING_FAIL = (
    "Size budget setting: fail. A file the change touched is one whose content differs between "
    "the change's base and the measured revision, and a file the base does not hold counts 0 "
    "lines there. A file over its budget fails this measurement when the change touched it and "
    "left it with no fewer counted lines than at the base, and so does a production file whose "
    "size was not measured. A file over its budget that the change did not touch, or that the "
    "change left with fewer counted lines than at the base, is listed here and does not fail "
    "this measurement.")
WHY_BREACH = (
    "A file over its size budget has no fewer counted lines than at the change's base, and the "
    "size budget is set to fail. Each file marked fails under Files over budget ends within its "
    "budget, or with fewer counted lines than it has at the base. A production file shrinks as "
    "one piece of it moves out, or as it is split, until it is within its budget or smaller than "
    "at the base. A test file shrinks as a piece moves out of the production file it tests, the "
    "piece's tests moving with it into that piece's own test file, or as it is split by topic "
    "into test files of its own, among other ways. A file marked listed fails nothing.")
TABLE_HEADER = "| Source location | Language | Kind | Lines at the base | Lines | Budget | Verdict |"


def test_summary_names_the_setting_and_each_breach():
    summary = render_summary(failing_report())
    assert "## Size budget" in summary
    assert SETTING_FAIL in summary
    assert TABLE_HEADER in summary
    assert "| src/a.py | Python | production | 0 | 9000 | 400 | fails |" in summary


def size_budget_section(report):
    return render_summary(report).split("## Size budget")[1].split("## Production source")[0]


def test_the_budget_table_gives_each_languages_production_and_test_budget():
    lines = size_budget_section(failing_report()).splitlines()
    assert "### File budgets per language" in lines
    assert "| Language | Production file budget (lines) | Test file budget (lines) |" in lines
    for name in ("JavaScript", "Python", "Rust", "Shell", "Swift", "TypeScript"):
        assert f"| {name} | 400 | 800 |" in lines


def test_a_test_file_over_budget_is_listed_with_its_population():
    section = size_budget_section(failing_report())
    over = section.split("### Files over budget")[1].split("###")[0].splitlines()
    assert "| src/a.py | Python | production | 0 | 9000 | 400 | fails |" in over
    assert "| tests/a.py | Python | test | 0 | 9000 | 800 | fails |" in over


def test_the_failing_sentence_for_a_test_file_names_its_budget():
    gate = verdict(breaches=(
        Breach("src/a.py", "Python", 401, 400, Population.PRODUCTION),
        Breach("tests/a.py", "Python", 801, 800, Population.TEST)),
        reasons=(GateReason.BREACH,))
    assert failing_sentences(gate) == (
        "src/a.py has 401 lines, over the Python file budget of 400 lines.",
        "tests/a.py has 801 lines, over the Python test file budget of 800 lines.")


def test_the_json_gate_carries_test_budgets_and_each_breachs_population():
    gate = json.loads(render_json(failing_report()))["gate"]
    assert gate["test_budgets"]["Python"] == 800
    assert [(item["path"], item["population"]) for item in gate["breaches"]] == [
        ("src/a.py", "production"), ("tests/a.py", "test")]


def verdict(**fields):
    return GateVerdict(**{"setting": SizeBudget.FAIL, "budgets": (("Python", 400),),
                          "test_budgets": (("Python", 800),),
                          "breaches": (), "unmeasured": (), "missing": (), "owners_mac": False,
                          "reasons": (), **fields})


def test_summary_names_each_failing_reason_apart():
    breach = Breach("src/a.py", "Python", 401, 400, Population.PRODUCTION)
    gate = verdict(missing=("scc",), breaches=(breach,),
                   unmeasured=(Unmeasured("src/b.py", "Python", "scc is not installed."),),
                   reasons=(GateReason.MISSING_ANALYZER, GateReason.BREACH,
                            GateReason.UNMEASURED))
    lines = render_summary(replace(failing_report(), gate=gate)).splitlines()
    assert ("An analyzer is not installed, and every analyzer is required. Install each one "
            "listed under Analyzers not installed at its pinned version, then measure again."
            ) in lines
    assert WHY_BREACH in lines
    assert ("A production file's size was not measured, and the size budget is set to fail. "
            "Resolve the reason given for each file listed under Production files whose size "
            "was not measured, then measure again.") in lines
    assert "| scc |" in lines
    assert "| src/b.py | Python | scc is not installed. |" in lines
    assert "Nothing in the size budget or the analyzers fails this measurement." not in lines


def test_summary_lists_breaches_without_failing_under_report():
    report = failing_report(SizeBudget.REPORT)
    summary = render_summary(report)
    assert ("Size budget setting: report. A production file or a test file over its budget is "
            "listed here and does not fail this measurement.") in summary
    assert "| src/a.py | Python | production | 0 | 9000 | 400 | listed |" in summary
    assert "Nothing in the size budget or the analyzers fails this measurement." in summary
    assert "This measurement fails." not in summary
    assert not report.gate.fails


def test_summary_states_what_none_looks_like():
    collector, _, analyzer, _ = setup_collection(SizeBudget.FAIL)
    analyzer.analyze.side_effect = lambda sources: ()
    summary = render_summary(collector.run())
    for line in ("No measured production file or test file is over its budget.",
                 "Every production file's size was measured.", "Every analyzer is installed."):
        assert line in summary.splitlines()


def test_summary_states_the_owners_mac_ask_only_when_given():
    ask = ("This measurement ran under the owner's Mac ask (--gate-owners-mac). An analyzer that "
           "is not installed, or a production file whose size was not measured, is listed here "
           "and does not fail this measurement.")
    assert ask in render_summary(replace(failing_report(), gate=verdict(owners_mac=True)))
    assert ask not in render_summary(failing_report())


def test_the_counting_words_give_the_test_budget():
    summary = render_summary(failing_report())
    assert ("A file's size is its physical lines, as scc counts them, for a production file and "
            "a test file alike. A file at its budget is within it, and one line more is over. No "
            "line of a test file counts toward a production file's size.") in summary
    assert "Test files have no budget." not in summary


def test_headline_never_says_size_does_not_block_under_fail():
    failing = headline(failing_report())
    assert failing.splitlines()[1] == ("This measurement fails. Each reason it fails for is "
                                       "listed under Size budget below.")
    collector, _, analyzer, _ = setup_collection(SizeBudget.FAIL)
    analyzer.analyze.side_effect = lambda sources: ()
    passing = headline(collector.run())
    assert passing.splitlines() == [
        "Measurement complete. Function size, complexity, duplication and ShellCheck findings "
        "never fail this measurement.",
        "No measured production file or test file is over its size budget. The size budget is set "
        "to fail."]
    for text in (failing, passing):
        assert "do not block" not in text and "Size, complexity" not in text


def test_headline_under_report_and_with_no_judgement():
    assert headline(failing_report(SizeBudget.REPORT)).splitlines()[1] == (
        "The size budget is set to report. A production file or a test file over its budget is "
        "listed under Size budget and does not fail this measurement.")
    unjudged = replace(failing_report(), gate=None)
    assert headline(unjudged).splitlines()[1] == (
        "The size budget was not judged, because this measurement was made without a size "
        "budget setting.")
    assert "## Size budget" not in render_summary(unjudged)


def shrunk_and_grown():
    return (
        Breach("src/a.py", "Python", 500, 400, Population.PRODUCTION, base_lines=450,
               held_at_base=True, fails=True),
        Breach("tests/a.py", "Python", 844, 800, Population.TEST, base_lines=1411,
               held_at_base=True, fails=False),
    )


def test_the_summary_lists_a_listed_file_apart_from_a_failing_one():
    gate = verdict(breaches=shrunk_and_grown(), reasons=(GateReason.BREACH,),
                   base_revision="b" * 40)
    lines = size_budget_section(replace(failing_report(), gate=gate)).splitlines()
    assert TABLE_HEADER in lines
    assert "| src/a.py | Python | production | 450 | 500 | 400 | fails |" in lines
    assert "| tests/a.py | Python | test | 1411 | 844 | 800 | listed |" in lines
    assert failing_sentences(gate) == (
        "src/a.py has 450 lines at the base and 500 now, over the Python file budget of 400 "
        "lines.",)


def test_the_failing_sentence_names_both_sizes_and_the_budget():
    gate = verdict(breaches=(
        Breach("tests/a.py", "Python", 900, 800, Population.TEST, base_lines=850,
               held_at_base=True),
        Breach("src/new.py", "Python", 401, 400, Population.PRODUCTION)),
        reasons=(GateReason.BREACH,), base_revision="b" * 40)
    assert failing_sentences(gate) == (
        "tests/a.py has 850 lines at the base and 900 now, over the Python test file budget of "
        "800 lines.",
        "src/new.py has 401 lines, over the Python file budget of 400 lines, and the change's "
        "base does not hold it.")


def test_the_failing_reason_says_what_a_test_file_owes_among_ways_to_shrink_it():
    summary = render_summary(failing_report())
    assert WHY_BREACH in summary.splitlines()


def test_the_setting_words_say_fail_judges_by_the_guards_rule():
    assert SETTING_FAIL in render_summary(failing_report()).splitlines()


def test_the_json_report_carries_each_breachs_base_lines_and_whether_it_fails():
    gate = verdict(breaches=shrunk_and_grown(), reasons=(GateReason.BREACH,),
                   base_revision="b" * 40)
    document = json.loads(render_json(replace(failing_report(), gate=gate)))["gate"]
    assert document["base"] == "b" * 40
    assert [(item["path"], item["base_lines"], item["lines"], item["fails"])
            for item in document["breaches"]] == [
        ("src/a.py", 450, 500, True), ("tests/a.py", 1411, 844, False)]


@pytest.mark.parametrize(("revision", "line"), [
    ("b" * 40, "Change base: " + "b" * 40 + ". Each file's counted lines at the base are read "
               "at this revision."),
    (None, "Change base: none. This measurement was made for no change, so every file counts as "
           "one the base does not hold, with 0 counted lines there."),
], ids=["a-change", "no-change"])
def test_the_summary_names_the_change_base_under_the_measured_revision(revision, line):
    report = replace(failing_report(), gate=verdict(base_revision=revision))
    lines = render_summary(report).splitlines()
    assert lines[lines.index("Measured revision: revision") + 1] == line


def test_the_headline_says_no_file_over_budget_fails_when_each_is_only_listed():
    gate = verdict(breaches=shrunk_and_grown()[1:], base_revision="b" * 40)
    assert headline(replace(failing_report(), gate=gate)).splitlines()[1] == (
        "No file over its size budget fails this measurement. Each one listed under Size budget "
        "was not touched by the change, or the change left it with fewer counted lines than at "
        "the base. The size budget is set to fail.")
