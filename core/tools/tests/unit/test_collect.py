"""Application contracts: honest incomplete coverage, failures and stable snapshots."""
from dataclasses import replace
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.code_quality.collect import Collector, AnalyzerJob
from kensai.domain.code_quality.model import (
    BaseSide, FileSize, GateReason, InvalidOutput, MeasurementStatus, Population, RunOutcome, SizeBudget,
    SourceFile, SourceSnapshot,
)
from kensai.domain.code_quality.effects import Analyzer, BaseReader, SnapshotReader, ReportStore
from kensai.ports.code_quality import AnalysisError, ToolNotInstalled


def setup_collection(setting=SizeBudget.REPORT, owners_mac=False, base_reader=None):
    snapshot = SourceSnapshot("revision", (
        SourceFile("src/a.py", "Python", Population.PRODUCTION, b"pass\n"),
        SourceFile("tests/a.py", "Python", Population.TEST, b"pass\n")), (), "identity")
    reader = create_autospec(SnapshotReader, spec_set=True, instance=True)
    reader.take.return_value = snapshot
    analyzer = create_autospec(Analyzer, spec_set=True, instance=True)
    analyzer.analyze.side_effect = lambda sources: tuple(
        FileSize(source.path, "physical lines", 9000) for source in sources)
    store = create_autospec(ReportStore, spec_set=True, instance=True)
    job = AnalyzerJob("scc", "4.1.0", ("Python",), "file size", analyzer)
    return (
        Collector(
            reader=reader,
            store=store,
            jobs=(job,),
            config_identity="config",
            tools=(("scc", "4.1.0"),),
            roots=(("Python", (".",)),),
            setting=setting,
            owners_mac=owners_mac,
            base_reader=base_reader,
        ),
        reader,
        analyzer,
        store,
    )


def test_complete_findings_return_success():
    collector, reader, analyzer, store = setup_collection()
    report = collector.run()
    assert report.outcome is RunOutcome.COMPLETE
    assert len(report.results) == 2
    assert all(result.status is MeasurementStatus.MEASURED for result in report.results)
    assert [call.args[0][0].population for call in analyzer.analyze.call_args_list] == [
        Population.PRODUCTION, Population.TEST]
    store.publish.assert_called_once_with(report)


def test_required_failure_returns_partial_report_and_failure():
    collector, _, analyzer, _ = setup_collection()
    analyzer.analyze.side_effect = [AnalysisError("malformed"), ()]
    report = collector.run()
    assert report.outcome is RunOutcome.FAILED
    assert report.results[0].reason == "malformed"
    assert report.results[0].rows == ()
    assert report.results[1].status is MeasurementStatus.MEASURED


def test_absent_tool_is_reported_not_measured_and_is_a_reason_to_fail():
    collector, _, analyzer, _ = setup_collection()
    analyzer.analyze.side_effect = ToolNotInstalled("scc is not installed")
    report = collector.run()
    assert report.outcome is RunOutcome.INCOMPLETE
    assert all(result.status is MeasurementStatus.NOT_INSTALLED for result in report.results)
    assert all(result.rows == () and "scc" in result.reason for result in report.results)
    assert report.gate.reasons == (GateReason.MISSING_ANALYZER,)
    analyzer.analyze.side_effect = [ToolNotInstalled("scc is not installed"), AnalysisError("bad")]
    assert collector.run().outcome is RunOutcome.FAILED


def test_failed_rerun_cannot_leave_current_success():
    collector, _, analyzer, store = setup_collection()
    analyzer.analyze.side_effect = AnalysisError("failure")
    assert collector.run().outcome is RunOutcome.FAILED
    assert [call[0] for call in store.mock_calls] == ["invalidate", "publish"]


def test_source_change_during_analysis_invalidates_result():
    collector, reader, _, _ = setup_collection()
    snapshot = reader.take.return_value
    reader.take.side_effect = [snapshot, replace(snapshot, identity="changed")]
    report = collector.run()
    assert report.outcome is RunOutcome.FAILED
    assert report.error == (
        "Source changed during measurement. Run the measurement again "
        "against a stable source snapshot."
    )


def test_invalid_tool_output_is_info_not_failure():
    """Entries carried in an analyzer's rows change neither the outcome nor the exit code; a tool
    not installed makes the run incomplete, and a failure makes it failed."""
    collector, reader, analyzer, store = setup_collection()
    entry = InvalidOutput("scc", "4.1.0", "src/a.py", "file size", "line 0 is below 1")
    analyzer.analyze.side_effect = lambda sources: (
        *(FileSize(source.path, "physical lines", 1) for source in sources), entry)
    report = collector.run()
    assert report.outcome is RunOutcome.COMPLETE
    assert all(entry in result.rows for result in report.results)
    assert all(result.status is MeasurementStatus.MEASURED for result in report.results)

    other = create_autospec(Analyzer, spec_set=True, instance=True)
    other.analyze.side_effect = ToolNotInstalled("jscpd is not installed")
    jobs = (AnalyzerJob("scc", "4.1.0", ("Python",), "file size", analyzer),
            AnalyzerJob("jscpd", "5.4.3", ("Python",), "duplication", other))
    both = Collector(reader=reader, store=store, jobs=jobs, config_identity="config",
                     tools=(), roots=(("Python", (".",)),), setting=SizeBudget.REPORT,
                     base_reader=None)
    assert both.run().outcome is RunOutcome.INCOMPLETE
    other.analyze.side_effect = AnalysisError("malformed")
    assert both.run().outcome is RunOutcome.FAILED


def test_the_report_carries_the_verdict():
    collector, _, _, store = setup_collection(SizeBudget.FAIL)
    report = collector.run()
    assert report.gate.fails
    assert report.gate.reasons == (GateReason.BREACH,)
    assert [(item.path, item.lines, item.budget) for item in report.gate.breaches] == [
        ("src/a.py", 9000, 400), ("tests/a.py", 9000, 800)]
    store.publish.assert_called_once_with(report)


def test_no_setting_gives_no_verdict():
    collector, _, _, _ = setup_collection(None)
    assert collector.run().gate is None


def test_the_owners_mac_ask_reaches_the_verdict():
    collector, _, analyzer, _ = setup_collection(owners_mac=True)
    analyzer.analyze.side_effect = ToolNotInstalled("scc is not installed")
    gate = collector.run().gate
    assert gate.missing == ("scc",)
    assert gate.owners_mac is True
    assert GateReason.MISSING_ANALYZER not in gate.reasons


def test_a_run_that_fails_for_a_changed_source_still_carries_its_verdict():
    collector, reader, _, _ = setup_collection(SizeBudget.FAIL)
    snapshot = reader.take.return_value
    reader.take.side_effect = [snapshot, replace(snapshot, identity="changed")]
    report = collector.run()
    assert report.outcome is RunOutcome.FAILED
    assert report.gate.reasons == (GateReason.BREACH,)


def base_holding(side):
    reader = create_autospec(BaseReader, spec_set=True, instance=True)
    reader.revision.return_value = "b" * 40
    reader.side.return_value = side
    return reader


def test_the_collector_reads_the_base_only_for_files_over_budget():
    base = base_holding(BaseSide(touched=True, lines=9500))
    collector, reader, analyzer, _ = setup_collection(SizeBudget.FAIL, base_reader=base)
    analyzer.analyze.side_effect = lambda sources: tuple(
        FileSize(source.path, "physical lines", 9000 if source.path == "src/a.py" else 10)
        for source in sources)
    gate = collector.run().gate
    assert base.side.mock_calls == [call(reader.take.return_value.files[0])]
    assert gate.base_revision == "b" * 40
    assert [(item.path, item.base_lines, item.fails) for item in gate.breaches] == [
        ("src/a.py", 9500, False)]
    assert not gate.fails


def test_without_a_base_reader_the_collector_judges_as_before():
    collector, _, _, _ = setup_collection(SizeBudget.FAIL)
    gate = collector.run().gate
    assert gate.base_revision is None
    assert [(item.path, item.base_lines, item.held_at_base, item.fails)
            for item in gate.breaches] == [
        ("src/a.py", 0, False, True), ("tests/a.py", 0, False, True)]


def test_a_base_that_cannot_be_read_raises_and_publishes_nothing():
    base = base_holding(BaseSide(touched=True, lines=0))
    base.side.side_effect = AnalysisError("git could not read the base")
    collector, _, _, store = setup_collection(SizeBudget.FAIL, base_reader=base)
    with pytest.raises(AnalysisError, match="git could not read the base"):
        collector.run()
    store.publish.assert_not_called()
