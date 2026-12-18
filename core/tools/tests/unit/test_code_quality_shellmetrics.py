"""ShellMetrics contract at its owning test layer."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shlex
from unittest.mock import create_autospec
import pytest
from kensai.adapters.code_quality.shellmetrics import ShellMetrics
from kensai.domain.code_quality.model import FunctionMetric, InvalidOutput, SourceFile, Population
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import Processes, ProcessResult, Stage, AnalysisError

from testing.shellmetrics_cases import PHANTOM_FIXTURE

IDENTITY = "GNU bash, version 3.2.57(1)-release (arm64-apple-darwin25)"


def fake_analyzer(results, tool_bytes=b"tool"):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.sh", "a.sh"),))
    files.read_tool.return_value = tool_bytes
    process.run.side_effect = [ProcessResult(0, IDENTITY, ""),
                              ProcessResult(0, "0.5.0", ""), *results]
    return ShellMetrics(process=process, files=files, parser=("bash",),
                        parser_identity=IDENTITY, tool="shellmetrics",
                        tool_hash=sha256(b"tool").hexdigest()), process


def test_invalid_shell_stops_before_shellmetrics():
    analyzer, process = fake_analyzer([ProcessResult(2, "", "unexpected end of file")])
    with pytest.raises(AnalysisError):
        analyzer.analyze((SourceFile("a.sh", "Shell", Population.PRODUCTION, b"if true; then\n"),))
    assert all("--csv" not in call.args[0] for call in process.run.call_args_list)


@pytest.mark.parametrize("output,error", [
    ("", "syntax error"), ("bad csv", ""),
    ((
        "file,func,lineno,lloc,ccn,lines,comment,blank\n"
        "\"source000000.sh\",\"<begin>\",0,0,0,1,0,0\n"
    ), ""),
])
def test_shellmetrics_partial_success_is_failure(output, error):
    analyzer, process = fake_analyzer([ProcessResult(0, "", ""), ProcessResult(0, output, error),
        ProcessResult(0, "shellmetrics_wrapper ()\n{\n    echo okay\n}\n", "")])
    with pytest.raises(AnalysisError):
        analyzer.analyze((SourceFile("a.sh", "Shell", Population.PRODUCTION, b"echo okay\n"),))


@pytest.mark.parametrize("mutation", ["missing-function", "duplicate-boundary", "foreign-file"])
def test_successful_csv_still_requires_each_known_function_and_exact_boundaries(mutation):
    header = "file,func,lineno,lloc,ccn,lines,comment,blank\n"
    begin = '"source000000.sh","<begin>",0,0,0,3,0,0\n'
    function = '"source000000.sh","f",1,1,1,0,0,0\n'
    main = '"source000000.sh","<main>",0,0,1,0,0,0\n'
    end = '"source000000.sh","<end>",0,0,0,3,0,0\n'
    if mutation == "missing-function":
        function = ""
    if mutation == "duplicate-boundary":
        begin += begin
    if mutation == "foreign-file":
        function = function.replace("source000000.sh", "source000099.sh")
    analyzer, process = fake_analyzer([ProcessResult(0, "", ""),
        ProcessResult(0, header + begin + function + main + end, ""),
        ProcessResult(0, "shellmetrics_wrapper ()\n{\n    function f_L1 ()\n    { :; }\n}\n", "")])
    with pytest.raises(AnalysisError):
        analyzer.analyze((SourceFile("a.sh", "Shell", Population.PRODUCTION, b"f() {\n  :\n}\n"),))


def test_source_checksum_mismatch_prevents_shellmetrics_execution():
    analyzer, process = fake_analyzer([], tool_bytes=b"different tool")
    with pytest.raises(AnalysisError, match="checksum"):
        analyzer.analyze((SourceFile("a.sh", "Shell", Population.PRODUCTION, b"echo okay\n"),))
    assert len(process.run.call_args_list) == 1


@pytest.mark.parametrize("missing_parser", [False, True])
def test_shell_tools_not_installed_are_not_measured(missing_parser):
    from kensai.ports.code_quality import ToolNotInstalled
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.sh", "a.sh"),))
    process.run.return_value = (ProcessResult(None, "", "absent", not_installed=True)
                                if missing_parser else ProcessResult(0, IDENTITY, ""))
    files.read_tool.side_effect = FileNotFoundError("shellmetrics")
    with pytest.raises(ToolNotInstalled):
        ShellMetrics(process=process, files=files, parser=("bash",), parser_identity=IDENTITY,
                     tool="shellmetrics", tool_hash=sha256(b"tool").hexdigest()).analyze((SourceFile(
                         "a.sh", "Shell", Population.PRODUCTION, b"f() { :; }\n"),))


_HEADER = "file,func,lineno,lloc,ccn,lines,comment,blank\n"


_PRETTY = "shellmetrics_wrapper ()\n{\n    function f_L1 ()\n    { :; }\n}\n"


def _csv(name, *functions, lines=3):
    rows = [f'"{name}","<begin>",0,0,0,{lines},0,0\n']
    rows += [f'"{name}","{func}",{lineno},{lloc},{ccn},0,0,0\n'
             for func, lineno, lloc, ccn in functions]
    rows += [f'"{name}","<main>",0,0,1,0,0,0\n', f'"{name}","<end>",0,0,0,{lines},0,0\n']
    return _HEADER + "".join(rows)


def two_file_analyzer(first_csv, second_csv):
    """Two staged files: the first one's CSV is the case under test, the second one is clean."""
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (
        ("source000000.sh", "a.sh"), ("source000001.sh", "b.sh")))
    files.read_tool.return_value = b"tool"
    process.run.side_effect = [
        ProcessResult(0, IDENTITY, ""), ProcessResult(0, "0.5.0", ""),
        ProcessResult(0, "", ""), ProcessResult(0, first_csv, ""), ProcessResult(0, _PRETTY, ""),
        ProcessResult(0, "", ""), ProcessResult(0, second_csv, ""), ProcessResult(0, _PRETTY, ""),
    ]
    analyzer = ShellMetrics(process=process, files=files, parser=("bash",),
                            parser_identity=IDENTITY, tool="shellmetrics",
                            tool_hash=sha256(b"tool").hexdigest())
    return analyzer


SOURCES = (SourceFile("a.sh", "Shell", Population.PRODUCTION, b"f() {\n  :\n}\n"),
           SourceFile("b.sh", "Shell", Population.PRODUCTION, b"f() {\n  :\n}\n"))


def test_phantom_function_row_marks_only_its_file():
    phantom = _csv("source000000.sh", ("f", 1, 1, 1), ("paths=", 0, 0, 1))
    rows = two_file_analyzer(phantom, _csv("source000001.sh", ("f", 1, 1, 1))).analyze(SOURCES)
    invalid = [row for row in rows if isinstance(row, InvalidOutput)]
    assert len(invalid) == 1
    assert (invalid[0].tool, invalid[0].version, invalid[0].path, invalid[0].measure,
            invalid[0].level) == ("ShellMetrics", "0.5.0", "a.sh", "functions", "info")
    assert "paths=" in invalid[0].defect and "line 0" in invalid[0].defect
    measured = [row for row in rows if isinstance(row, FunctionMetric)]
    assert [(row.path, row.name) for row in measured] == [("b.sh", "f")]


@pytest.mark.parametrize("function,defect", [
    (("f", 1, 1, 1), "function f at line 1 is returned twice"),
    (("g", 9, 1, 1), "function g at line 9 is not declared in the file"),
    (("f", 1, -1, 1), "negative metric"),
    (("f", 1, 1, 0), "cyclomatic complexity 0 is below 1"),
])
def test_rejected_shell_rows_mark_their_file_not_run_failure(function, defect):
    rows_of_a = _csv("source000000.sh", ("f", 1, 1, 1), function)
    rows = two_file_analyzer(rows_of_a, _csv("source000001.sh", ("f", 1, 1, 1))).analyze(SOURCES)
    invalid = [row for row in rows if isinstance(row, InvalidOutput)]
    assert [(row.path, row.measure) for row in invalid] == [("a.sh", "functions")]
    assert defect in invalid[0].defect
    assert [row.path for row in rows if isinstance(row, FunctionMetric)] == ["b.sh"]


def test_a_marked_file_skips_its_completeness_checks():
    """The function the file's own parse declares is absent from the rows, and the file is
    marked rather than failed, because the marked file's rows are not used."""
    phantom = _csv("source000000.sh", ("paths=", 0, 0, 1))
    rows = two_file_analyzer(phantom, _csv("source000001.sh", ("f", 1, 1, 1))).analyze(SOURCES)
    assert [row.path for row in rows if isinstance(row, InvalidOutput)] == ["a.sh"]


@pytest.mark.parametrize("omitted", ["<begin>", "<end>", "<main>"])
def test_invalid_file_skips_omitted_control_rows_but_clean_file_does_not(omitted):
    """The revised Task 4 waives completeness only after a typed invalid row exists."""
    good = _csv("source000001.sh", ("f", 1, 1, 1))
    phantom = _csv("source000000.sh", ("paths=", 0, 0, 1))
    incomplete = "\n".join(line for line in phantom.splitlines() if omitted not in line) + "\n"
    result = two_file_analyzer(incomplete, good).analyze(SOURCES)
    assert [row.path for row in result if isinstance(row, InvalidOutput)] == ["a.sh"]
    assert [row.path for row in result if isinstance(row, FunctionMetric)] == ["b.sh"]
    clean = _csv("source000000.sh", ("f", 1, 1, 1))
    incomplete_clean = "\n".join(line for line in clean.splitlines()
                                  if omitted not in line) + "\n"
    with pytest.raises(AnalysisError):
        two_file_analyzer(incomplete_clean, good).analyze(SOURCES)


@pytest.mark.parametrize("csv_text", [
    _csv("source000000.sh", ("f", 1, 1, 1)).replace(",1,1,1,0,0,0", ",x,1,1,0,0,0"),
    _csv("source000000.sh", ("f", 1, 1, 1)).replace("<main>\",0,0,1,0,0,0\n", "<main>\",0,0,1\n"),
    _csv("source000099.sh", ("f", 1, 1, 1)),
])
def test_malformed_or_foreign_rows_still_fail_the_run(csv_text):
    with pytest.raises(AnalysisError):
        two_file_analyzer(csv_text, _csv("source000001.sh", ("f", 1, 1, 1))).analyze(SOURCES)




def test_empty_input_starts_no_process():
    analyzer, process = fake_analyzer([])
    assert analyzer.analyze(()) == ()
    process.run.assert_not_called()


@pytest.mark.parametrize("content,pretty,expected", [
    (b"", "", set()),
    (b"# comment\n", "", set()),
    (b"echo okay\n", "shellmetrics_wrapper ()\n{\n    echo okay\n}\n", set()),
    (b"f() {\n  :\n}\n", _PRETTY, {("f", 1)}),
])
def test_source_shapes_keep_independent_completeness(content, pretty, expected):
    csv_text = _csv("source000000.sh", *((name, line, 1, 1) for name, line in expected),
                    lines=len(content.splitlines()))
    analyzer, _ = fake_analyzer([ProcessResult(0, "", ""), ProcessResult(0, csv_text, ""),
                                ProcessResult(0, pretty, "")])
    rows = analyzer.analyze((SourceFile("a.sh", "Shell", Population.PRODUCTION, content),))
    assert {(row.name, row.start) for row in rows} == expected


def test_malformed_pretty_cannot_be_accepted_from_complete_csv():
    analyzer, _ = fake_analyzer([ProcessResult(0, "", ""),
        ProcessResult(0, _csv("source000000.sh", ("f", 1, 1, 1)), ""),
        ProcessResult(0, "shellmetrics_wrapper ()\n{\n    function f_L0 ()\n}\n", "")])
    with pytest.raises(AnalysisError, match="headers"):
        analyzer.analyze((SOURCES[0],))
