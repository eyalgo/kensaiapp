"""Shell lint diagnostics are findings; parse, usage and tool failures are not findings."""
import json
import os
from unittest.mock import create_autospec

import pytest

from kensai.adapters.code_quality.shellcheck import ShellCheck
from kensai.domain.code_quality.model import Diagnostic, InvalidOutput, SourceFile, Population
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import Processes, ProcessResult, Stage, AnalysisError


def fake_analyzer(result):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.sh", "src/a.sh"),))
    process.run.side_effect = [ProcessResult(0, "ShellCheck\nversion: 0.12.0\n", ""), result]
    return ShellCheck(process=process, files=files, command=("shellcheck",), version="0.12.0")


def diagnostic(code=2086, level="info"):
    return {"file": "source000000.sh", "line": 1, "endLine": 1, "column": 6,
            "endColumn": 12, "level": level, "code": code, "message": "Double quote"}


def test_shellcheck_findings_and_execution_failure_differ():
    source = (SourceFile("src/a.sh", "Shell", Population.PRODUCTION, b"echo $value\n"),)
    output = json.dumps({"comments": [diagnostic(level="error")]})
    findings = fake_analyzer(ProcessResult(1, output, "")).analyze(source)
    assert [(row.path, row.line, row.code, row.severity, row.message) for row in findings] == [
        ("src/a.sh", 1, 2086, "error", "Double quote")]
    for result in (ProcessResult(2, output, ""), ProcessResult(0, output, "failure"),
                   ProcessResult(2, "", "usage"), ProcessResult(None, "", "timeout"),
                   ProcessResult(1, "bad", ""), ProcessResult(0, "{}", ""),
                   ProcessResult(1, json.dumps({"comments": [diagnostic(1072, "error")]}), "")):
        with pytest.raises(AnalysisError):
            fake_analyzer(result).analyze(source)


def test_real_shellcheck_findings_and_parse_failure(tmp_path):
    from kensai.adapters.code_quality.filesystem import LocalFiles
    from kensai.adapters.code_quality.process import LocalProcesses
    from shutil import which
    from kensai.adapters.code_quality.test_support import require_tool

    analyzer = ShellCheck(
        process=LocalProcesses(environment={"PATH": os.environ["PATH"]}, timeout=60),
        files=LocalFiles(base=tmp_path),
        command=(require_tool("ShellCheck", "CODE_QUALITY_SHELLCHECK", os.environ, which),),
        version="0.12.0",
    )
    source = SourceFile("src/a.sh", "Shell", Population.PRODUCTION, b"#!/bin/bash\necho $value\n")
    assert any(row.code == 2086 and row.path == source.path for row in analyzer.analyze((source,)))
    with pytest.raises(AnalysisError):
        analyzer.analyze((SourceFile("bad.sh", "Shell", Population.PRODUCTION,
                                    b"if true; then\n"),))


def test_shell_tools_not_installed_are_not_measured():
    from kensai.ports.code_quality import ToolNotInstalled
    with pytest.raises(ToolNotInstalled):
        fake_analyzer(ProcessResult(None, "", "absent", not_installed=True)).analyze((
            SourceFile("src/a.sh", "Shell", Population.PRODUCTION, b"echo okay\n"),))


def two_file_analyzer(comments):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (
        ("source000000.sh", "src/a.sh"), ("source000001.sh", "src/b.sh")))
    process.run.side_effect = [ProcessResult(0, "ShellCheck\nversion: 0.12.0\n", ""),
                               ProcessResult(1, json.dumps({"comments": comments}), "")]
    return ShellCheck(process=process, files=files, command=("shellcheck",), version="0.12.0")


TWO = (SourceFile("src/a.sh", "Shell", Population.PRODUCTION, b"echo $value\n"),
       SourceFile("src/b.sh", "Shell", Population.PRODUCTION, b"echo $value\n"))


@pytest.mark.parametrize("coordinate,value", [("line", 0), ("column", 0), ("endLine", -1)])
def test_rejected_coordinates_mark_that_files_lint_not_run_failure(coordinate, value):
    bad = {**diagnostic(), coordinate: value}
    good_a = diagnostic(code=2005)
    good_b = {**diagnostic(), "file": "source000001.sh"}
    rows = two_file_analyzer([{**bad}, good_a, good_b]).analyze(TWO)
    invalid = [row for row in rows if isinstance(row, InvalidOutput)]
    assert [(row.tool, row.version, row.path, row.measure, row.level) for row in invalid] == [
        ("ShellCheck", "0.12.0", "src/a.sh", "lint", "info")]
    assert f"{coordinate} {value} is below 1" in invalid[0].defect
    assert [row.path for row in rows if isinstance(row, Diagnostic)] == ["src/b.sh"]


def test_a_wrongly_typed_coordinate_still_fails():
    with pytest.raises(AnalysisError):
        two_file_analyzer([{**diagnostic(), "line": "1"}]).analyze(TWO)
