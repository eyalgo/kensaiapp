"""Unit contracts for immutable measurement values and snapshot identity."""
from dataclasses import FrozenInstanceError, asdict, replace

import pytest

from kensai.domain.code_quality.model import (
    AnalysisResult, Breach, FileSize, GateReason, GateVerdict, InvalidOutput, Measurement,
    MeasurementStatus, Population, QualityConfig, QualityReport, RunOutcome, SizeBudget,
    SourceFile, SourceSnapshot, Unmeasured, run_outcome, snapshot_identity,
)


def test_unknown_is_not_zero_and_empty_is_explicit():
    measured = Measurement(MeasurementStatus.MEASURED, "scc", "physical lines", 0)
    empty = Measurement(MeasurementStatus.MEASURED, "functions", "native functions", ())
    assert measured.value == 0
    assert empty.value == ()
    for status in (MeasurementStatus.MISSING, MeasurementStatus.FAILED,
                   MeasurementStatus.INAPPLICABLE):
        value = Measurement(status, "scc", "physical lines", reason="not available")
        assert value.value is None
        assert value.reason == "not available"
        with pytest.raises(ValueError):
            Measurement(status, "scc", "physical lines", 0, "not available")
        with pytest.raises(ValueError):
            Measurement(status, "scc", "physical lines")
    with pytest.raises(ValueError):
        Measurement(MeasurementStatus.MEASURED, "scc", "physical lines")
    with pytest.raises(FrozenInstanceError):
        measured.value = 2
    report = QualityReport("revision", "identity", (), (), RunOutcome.COMPLETE)
    assert report.files == ()
    assert report.outcome is RunOutcome.COMPLETE


def test_snapshot_changes_only_with_measured_inputs():
    config = QualityConfig((("Python", ("src",)),), (), ("src/**",), (), "tools.json")
    source = SourceFile("src/a.py", "Python", Population.PRODUCTION, b"pass\n")
    sources = (source,)
    tools = (("scc", "3.5.0"), ("runner", "digest"))
    identity = snapshot_identity(sources, config, tools)
    assert identity == snapshot_identity(sources, config, tuple(reversed(tools)))
    assert identity != snapshot_identity((replace(source, content=b"x = 1\n"),), config, tools)
    assert identity != snapshot_identity((replace(source, path="src/b.py"),), config, tools)
    assert identity != snapshot_identity(sources, replace(config, exclusions=("src/b.py",)), tools)
    assert identity != snapshot_identity(sources, config, (("scc", "other"),))
    assert SourceSnapshot("one", sources, (), identity).identity == identity
    assert SourceSnapshot("two", sources, (), identity).identity == identity


def test_configuration_rejects_empty_roots_and_mutable_collections():
    with pytest.raises(ValueError):
        QualityConfig((("Python", ()),), (), ("**",), (), "tools.json")
    with pytest.raises(TypeError):
        QualityConfig([("Python", (".",))], (), ("**",), (), "tools.json")


@pytest.mark.parametrize("value", [[], {}, {1}, ([],)])
def test_measurement_rejects_mutable_values(value):
    with pytest.raises(TypeError):
        Measurement(MeasurementStatus.MEASURED, "functions", "native functions", value)


def test_snapshot_is_order_independent_but_not_population_or_language_independent():
    config = QualityConfig((("Python", ("src",)),), (), ("src/**",), (), "tools.json")
    first = SourceFile("src/a.py", "Python", Population.PRODUCTION, b"pass\n")
    second = replace(first, path="src/b.py")
    identity = snapshot_identity((first, second), config, ())
    assert snapshot_identity((second, first), config, ()) == identity
    assert snapshot_identity(
        (replace(first, population=Population.TEST), second), config, (),
    ) != identity
    assert snapshot_identity((replace(first, language="Shell"), second), config, ()) != identity


def test_not_installed_is_its_own_outcome():
    status = MeasurementStatus.NOT_INSTALLED
    assert status not in (MeasurementStatus.MISSING, MeasurementStatus.FAILED)
    result = Measurement(status, "scc", "physical lines", reason="scc is not installed")
    assert result.value is None
    assert "scc" in result.reason
    with pytest.raises(ValueError):
        Measurement(status, "scc", "physical lines", 0, "scc is not installed")
    with pytest.raises(ValueError):
        Measurement(status, "scc", "physical lines")
    assert RunOutcome.INCOMPLETE not in (RunOutcome.COMPLETE, RunOutcome.FAILED)



@pytest.mark.parametrize("name", ["scc", "runner", "Python", "parser shell"])
def test_each_tool_and_runtime_identity_changes_snapshot(name):
    config = QualityConfig((("Python", ("src",)),), (), ("src/**",), (), "tools.json")
    sources = (SourceFile("src/a.py", "Python", Population.PRODUCTION, b"pass\n"),)
    tools = tuple((item, "original") for item in ("scc", "runner", "Python", "parser shell"))
    changed = tuple((item, "changed" if item == name else value) for item, value in tools)
    assert snapshot_identity(sources, config, changed) != snapshot_identity(sources, config, tools)


def _entry(path="src/a.py"):
    return InvalidOutput("jscpd", "5.4.3", path, "duplication", "clone range 9-3 ends first")


def _result(status=MeasurementStatus.MEASURED, rows=(), reason=""):
    return AnalysisResult("scc", "3.5.0", "Python", Population.PRODUCTION, "file size",
                          ("src/a.py",), status, rows, reason)


def test_tool_output_invalid_is_its_own_info_outcome():
    entry = _entry()
    assert (entry.tool, entry.version, entry.path, entry.measure) == (
        "jscpd", "5.4.3", "src/a.py", "duplication")
    assert entry.defect == "clone range 9-3 ends first"
    assert entry.level == "info"
    assert entry.status is MeasurementStatus.TOOL_OUTPUT_INVALID
    assert "value" not in asdict(entry)
    others = set(MeasurementStatus) - {MeasurementStatus.TOOL_OUTPUT_INVALID}
    assert MeasurementStatus.TOOL_OUTPUT_INVALID.value == "tool-output-invalid"
    assert entry.status not in others
    with pytest.raises(FrozenInstanceError):
        entry.level = "warning"
    # the level is data: a later change can raise one tool's entries without a new schema
    assert replace(entry, level="warning").level == "warning"
    for field in ("tool", "version", "path", "measure", "defect", "level"):
        with pytest.raises(ValueError):
            replace(entry, **{field: " "})
    status = MeasurementStatus.TOOL_OUTPUT_INVALID
    assert Measurement(status, "jscpd", "clones", reason="invalid").value is None
    with pytest.raises(ValueError):
        Measurement(status, "jscpd", "clones", 0, "invalid")
    with pytest.raises(ValueError):
        Measurement(status, "jscpd", "clones")


def test_only_invalid_entries_leave_the_outcome_complete():
    entries = _result(rows=(FileSize("src/a.py", "physical lines", 3), _entry()))
    assert run_outcome((entries,)) is RunOutcome.COMPLETE
    absent = _result(MeasurementStatus.NOT_INSTALLED, reason="scc is not installed")
    assert run_outcome((entries, absent)) is RunOutcome.INCOMPLETE
    failed = _result(MeasurementStatus.FAILED, reason="timed out")
    assert run_outcome((entries, absent, failed)) is RunOutcome.FAILED
    assert run_outcome((_result(MeasurementStatus.MISSING, reason="none"),)) is RunOutcome.FAILED
    assert run_outcome(()) is RunOutcome.COMPLETE


def _verdict(reasons=()):
    return GateVerdict(SizeBudget.FAIL, (("Python", 400),), (("Python", 800),), (), (), (), False,
                       tuple(reasons))


def test_size_budget_has_fail_and_report():
    assert {item.name: item.value for item in SizeBudget} == {"FAIL": "fail", "REPORT": "report"}
    assert SizeBudget("fail") is SizeBudget.FAIL


def test_a_config_without_a_setting_holds_none():
    config = QualityConfig((("Python", (".",)),), (), ("**",), (), "tools.json")
    assert config.size_budget is None


def test_a_config_refuses_a_setting_that_is_not_a_size_budget():
    with pytest.raises(TypeError):
        QualityConfig((("Python", (".",)),), (), ("**",), (), "tools.json", "fail")
    config = QualityConfig((("Python", (".",)),), (), ("**",), (), "tools.json", SizeBudget.REPORT)
    assert config.size_budget is SizeBudget.REPORT


def test_a_verdict_fails_exactly_when_it_has_a_reason():
    assert not _verdict().fails
    assert _verdict([GateReason.BREACH]).fails
    assert GateReason.MISSING_ANALYZER.value == "missing analyzer"
    assert GateReason.BREACH.value == "over budget"
    assert GateReason.UNMEASURED.value == "size not measured"
    assert Breach("a.py", "Python", 401, 400, Population.PRODUCTION).lines == 401
    assert Unmeasured("a.py", "Python", "scc is not installed.").path == "a.py"


def test_a_breach_carries_its_base_lines_and_whether_it_fails():
    shrunk = Breach("a.py", "Python", 844, 400, Population.PRODUCTION, base_lines=1411,
                    fails=False)
    assert (shrunk.base_lines, shrunk.fails) == (1411, False)
    unbased = Breach("a.py", "Python", 401, 400, Population.PRODUCTION)
    assert (unbased.base_lines, unbased.fails) == (0, True)


def test_the_setting_changes_the_snapshot_identity():
    source = SourceFile("src/a.py", "Python", Population.PRODUCTION, b"pass\n")
    base = QualityConfig((("Python", ("src",)),), (), ("src/**",), (), "tools.json")
    failing = replace(base, size_budget=SizeBudget.FAIL)
    reporting = replace(base, size_budget=SizeBudget.REPORT)
    identities = {snapshot_identity((source,), config, ()) for config in (base, failing, reporting)}
    assert len(identities) == 3


def test_a_report_carries_no_verdict_until_one_is_attached():
    report = QualityReport("revision", "identity", (), (), RunOutcome.COMPLETE)
    assert report.gate is None
    assert replace(report, gate=_verdict()).gate == _verdict()
