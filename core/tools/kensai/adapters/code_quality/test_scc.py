"""Normalize exact scc output and reject successful-but-incomplete scans."""
import json
from unittest.mock import create_autospec

import pytest

from kensai.adapters.code_quality.scc import Scc
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import Processes, ProcessResult, Stage, AnalysisError
from kensai.domain.code_quality.model import SourceFile, Population


def test_size_and_clones_normalize_locations():
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.py", "src/a.py"),))
    process.run.side_effect = [ProcessResult(0, "scc version 4.1.0\n", ""), ProcessResult(0,
        json.dumps([{"Files": [{"Location": "/stage/source000000.py", "Lines": 7,
                               "Code": 6, "Comment": 1, "Blank": 0, "Bytes": 45}]}]), "")]
    result = Scc(process=process, files=files, command=("scc",), version="4.1.0").analyze((
        SourceFile("src/a.py", "Python", Population.PRODUCTION, b"source"),))
    assert [(row.path, row.measure, row.value) for row in result] == [
        ("src/a.py", "physical lines", 7), ("src/a.py", "code lines", 6),
        ("src/a.py", "comment lines", 1), ("src/a.py", "blank lines", 0),
        ("src/a.py", "bytes", 45)]
    assert all(row.analyzer == "scc" for row in result)
    files.release.assert_called_once_with(files.stage.return_value)


@pytest.mark.parametrize("output", ["not-json", "[]", '[{"Files": []}]',
                                    '[{"Files": [{"Location": "wrong"}]}]'])
def test_failed_or_incomplete_tool_output_is_not_clean(output):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.py", "src/a.py"),))
    process.run.side_effect = [ProcessResult(0, "scc version 4.1.0", ""),
                               ProcessResult(0, output, "")]
    with pytest.raises(AnalysisError):
        Scc(process=process, files=files, command=("scc",), version="4.1.0").analyze((
            SourceFile("src/a.py", "Python", Population.PRODUCTION, b"pass\n"),))
    files.release.assert_called_once()


@pytest.mark.parametrize("counter", ["Lines", "Code", "Comment", "Blank", "Bytes"])
def test_negative_size_marks_only_its_file_unmeasured(counter):
    """CP-2273: a typed negative metric is per-file invalid output, not run failure."""
    from kensai.domain.code_quality.model import FileSize, InvalidOutput

    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (
        ("source000000.py", "a.py"), ("source000001.py", "b.py")))
    rows = [{"Location": f"/stage/source{index:06d}.py", "Lines": 1,
             "Code": 1, "Comment": 0, "Blank": 0, "Bytes": 5} for index in range(2)]
    rows[0][counter] = -1
    process.run.side_effect = [ProcessResult(0, "scc 4.1.0", ""),
        ProcessResult(0, json.dumps([{"Files": rows}]), "")]
    result = Scc(process=process, files=files, command=("scc",), version="4.1.0").analyze(
        tuple(SourceFile(path, "Python", Population.PRODUCTION, b"pass\n")
              for path in ("a.py", "b.py")))
    invalid = [row for row in result if isinstance(row, InvalidOutput)]
    assert [(row.tool, row.version, row.path, row.measure, row.level) for row in invalid] == [
        ("scc", "4.1.0", "a.py", "file size", "info")]
    assert counter in invalid[0].defect and "-1" in invalid[0].defect
    assert {row.path for row in result if isinstance(row, FileSize)} == {"b.py"}


@pytest.mark.parametrize("value", ["-1", True, None])
def test_wrongly_typed_size_remains_a_run_failure(value):
    process = create_autospec(Processes, instance=True, spec_set=True)
    files = create_autospec(Files, instance=True, spec_set=True)
    files.stage.return_value = Stage("/stage", (("source000000.py", "a.py"),))
    row = {"Location": "/stage/source000000.py", "Lines": -1,
           "Code": value, "Comment": 0, "Blank": 0, "Bytes": 5}
    process.run.side_effect = [ProcessResult(0, "scc 4.1.0", ""),
        ProcessResult(0, json.dumps([{"Files": [row]}]), "")]
    with pytest.raises(AnalysisError):
        Scc(process=process, files=files, command=("scc",), version="4.1.0").analyze((
            SourceFile("a.py", "Python", Population.PRODUCTION, b"pass\n"),))
