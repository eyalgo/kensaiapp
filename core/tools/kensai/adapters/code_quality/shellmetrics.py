"""Run the hash-verified ShellMetrics that ships as `vendor/shellmetrics` with
exact-parser syntax and output checks.

Source revision: b3bfff2af6880443112cdbf2ea449440b30ab9b0+c683639e0f9fec50cddb703134fb705ca4485886
Bundled script: SHA-256 3e441936e204ca655c8551e73402d57c6e5b3cf995f2664320404a79959647da
Local correction: Git blob c683639e0f9fec50cddb703134fb705ca4485886, SHA-256 908244ddf855c4f93b04af3ebab45e5e0cd22863877ad84e92714d47550ca58e
"""
from __future__ import annotations

import csv
from hashlib import sha256
import io

from kensai.adapters.code_quality.shellmetrics_declarations import declarations
from kensai.adapters.code_quality.process import checked_run, require_version
from kensai.domain.code_quality.model import FunctionMetric, InvalidOutput, SourceFile
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import AnalysisError, Processes, ToolNotInstalled


_VERSION = "0.5.0"
_FIELDS = ["file", "func", "lineno", "lloc", "ccn", "lines", "comment", "blank"]


class _Rejected(Exception):
    """A well-formed row the source cannot hold: the file is marked, the run does not fail."""


def _parse(output: str, name: str, source: SourceFile,
           expected: set[tuple[str, int]]) -> list[FunctionMetric]:
    reader = csv.DictReader(io.StringIO(output), strict=True)
    if reader.fieldnames != _FIELDS:
        raise AnalysisError("ShellMetrics returned an invalid CSV schema")
    rows = list(reader)
    if not rows and all(not line.strip() or line.lstrip().startswith(b"#")
                        for line in source.content.splitlines()):
        return []
    controls = [row["func"] for row in rows]
    if controls.count("<begin>") > 1 or controls.count("<end>") > 1:
        raise AnalysisError("ShellMetrics returned duplicate source boundary rows")
    actual = set()
    functions = []
    main_count = 0
    rejection = None
    for row in rows:
        if set(row) != set(_FIELDS) or any(value is None for value in row.values()):
            raise AnalysisError("ShellMetrics returned a partial CSV row")
        if row["file"] != name:
            raise AnalysisError("ShellMetrics returned an unknown source location")
        counts = {field: int(row[field]) for field in _FIELDS[2:]}
        function = row["func"]
        negative = [field for field, value in counts.items() if value < 0]
        if negative:
            rejection = rejection or (f"negative metric {negative[0]} {counts[negative[0]]} "
                                      f"in function {function}")
            continue
        if function in ("<begin>", "<end>"):
            if counts["lines"] != len(source.content.splitlines()):
                raise AnalysisError("ShellMetrics returned incomplete source counts")
            continue
        if counts["ccn"] < 1:
            rejection = rejection or (f"cyclomatic complexity {counts['ccn']} is below 1 "
                                      f"in function {function} at line {counts['lineno']}")
            continue
        if function == "<main>":
            main_count += 1
            continue
        location = (function, counts["lineno"])
        if location not in expected:
            rejection = rejection or (f"function {function} at line {counts['lineno']} "
                                      "is not declared in the file")
            continue
        if location in actual:
            rejection = rejection or (f"function {function} at line {counts['lineno']} "
                                      "is returned twice")
            continue
        actual.add(location)
        functions.append(FunctionMetric(source.path, function, counts["lineno"], None,
            counts["lloc"], counts["ccn"], "ShellMetrics", "ShellMetrics logical lines (LLOC)",
            "native structural CCN; short-circuit boolean operators do not increment it"))
    if rejection:
        raise _Rejected(rejection)
    if len(rows) < 3 or [row["func"] for row in (rows[0], rows[-1])] != ["<begin>", "<end>"]:
        raise AnalysisError("ShellMetrics omitted source boundary rows")
    if actual != expected or main_count != 1:
        raise AnalysisError("ShellMetrics omitted function or main-scope rows")
    return functions


class ShellMetrics:
    def __init__(self, *, process: Processes, files: Files, parser: tuple[str, ...],
                 parser_identity: str, tool: str, tool_hash: str) -> None:
        self._process = process
        self._files = files
        self._parser = parser
        self._identity = parser_identity
        self._tool = tool
        self._hash = tool_hash

    def analyze(
        self, sources: tuple[SourceFile, ...],
    ) -> tuple[FunctionMetric | InvalidOutput, ...]:
        if not sources:
            return ()
        stage = self._files.stage(sources)
        try:
            identity = checked_run(self._process,
                (*self._parser, "--noprofile", "--norc", "--version"), stage.path)
            if not identity.splitlines() or identity.splitlines()[0] != self._identity:
                raise AnalysisError(f"Shell parser profile mismatch: {identity!r}")
            try:
                tool = self._files.read_tool(self._tool)
            except FileNotFoundError as exc:
                raise ToolNotInstalled(f"{self._tool} is not installed") from exc
            if sha256(tool).hexdigest() != self._hash:
                raise AnalysisError("ShellMetrics source checksum mismatch")
            self._files.write(stage.path, "shellmetrics", tool)
            command = (*self._parser, "--noprofile", "--norc", "shellmetrics", "--shell", "-")
            require_version(self._process, command, _VERSION, stage.path)
            names = dict(stage.names)
            source_by_path = {source.path: source for source in sources}
            rows, invalid = [], []
            for name, original in names.items():
                checked_run(self._process,
                    (*self._parser, "--noprofile", "--norc", "-n", name), stage.path)
                output = checked_run(self._process, (*command, "--csv", name), stage.path)
                parsed = checked_run(self._process, (*command, "--pretty", name), stage.path)
                source = source_by_path[original]
                try:
                    rows.extend(_parse(output, name, source, declarations(parsed, source)))
                except _Rejected as rejection:
                    invalid.append(InvalidOutput("ShellMetrics", _VERSION, original,
                                                 "functions", str(rejection)))
            rows.sort(key=lambda row: (row.path, row.start, row.name))
            return (*rows, *sorted(invalid, key=lambda row: row.path))
        except (ValueError, KeyError, TypeError, OSError, UnicodeError, csv.Error) as exc:
            raise AnalysisError(f"ShellMetrics analysis incomplete: {exc}") from exc
        finally:
            self._files.release(stage)
