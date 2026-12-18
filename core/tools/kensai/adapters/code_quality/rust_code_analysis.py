"""Normalize native spaces without assigning aggregate child CCN to an outer function.

CLI and scope schema: https://github.com/mozilla/rust-code-analysis/tree/v0.0.25
"""
from __future__ import annotations

import json
from pathlib import PurePosixPath
import re

from kensai.adapters.code_quality.process import checked_run, require_version
from kensai.domain.code_quality.model import FunctionMetric, InvalidOutput, SourceFile
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import AnalysisError, Processes


_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_NODE = re.compile(
    r"^[ \t\u2500-\u257f]*\{([^{}]+):\d+\}.*?from \((\d+), (\d+)\) to \((\d+), (\d+)\)",
    re.MULTILINE,
)
_ROOT_KINDS = {"module", "program", "source_file", "translation_unit"}


def _check_tree(dump: str) -> None:
    nodes = _NODE.findall(_ANSI.sub("", dump))
    if not nodes:
        raise AnalysisError("rust-code-analysis returned no syntax tree")
    for kind, row, column, end_row, end_column in nodes:
        if kind in ("ERROR", "error") or (kind not in _ROOT_KINDS
                                           and (row, column) == (end_row, end_column)):
            raise AnalysisError(f"rust-code-analysis parse error or missing node at {row}:{column}")


class _Rejected(Exception):
    """A well-formed value the source cannot hold: the file is marked, the run does not fail."""


def _number(value: object) -> int:
    if type(value) not in (int, float) or int(value) != value:
        raise AnalysisError(f"rust-code-analysis invalid metric: {value!r}")
    return int(value)


def _integer(value: object, *, minimum: int = 0, what: str = "metric") -> int:
    value = _number(value)
    if value < minimum:
        raise _Rejected(f"{what} {int(value)} is below {minimum}"
                        if what != "line" else f"line {int(value)} is below {minimum}")
    return int(value)


def _validate_schema(space: dict) -> None:
    """Check every native scope before any well-typed value can reject its file."""
    if not isinstance(space, dict) or not isinstance(space["spaces"], list):
        raise AnalysisError("rust-code-analysis returned an invalid scope schema")
    if not isinstance(space["kind"], str) or not (
        space["name"] is None or isinstance(space["name"], str)
    ):
        raise AnalysisError("rust-code-analysis returned an invalid scope identity")
    if space["kind"] in ("function", "closure"):
        _number(space["start_line"])
        _number(space["end_line"])
        _number(space["metrics"]["cyclomatic"]["sum"])
        for child in space["spaces"]:
            _number(child["metrics"]["cyclomatic"]["sum"])
    for child in space["spaces"]:
        _validate_schema(child)


def _walk(space: dict, path: str) -> list[FunctionMetric]:
    children = space["spaces"]
    rows = []
    if space["kind"] in ("function", "closure"):
        start = _integer(space["start_line"], minimum=1, what="line")
        end = _integer(space["end_line"], minimum=start, what="line")
        aggregate = _integer(space["metrics"]["cyclomatic"]["sum"], minimum=1,
                             what="cyclomatic complexity")
        child_ccn = sum(_integer(child["metrics"]["cyclomatic"]["sum"],
                                 what="negative cyclomatic complexity") for child in children)
        own_ccn = aggregate - child_ccn
        if own_ccn < 1:
            raise _Rejected(f"own-scope cyclomatic complexity {own_ccn} of "
                            f"{space['name'] or '<anonymous>'} at line {start} is below 1")
        rows.append(FunctionMetric(path, space["name"] or "<anonymous>", start, end,
            end - start + 1, own_ccn, "rust-code-analysis",
            "inclusive physical source-line span",
            "native cyclomatic sum minus immediate child-space cyclomatic sums"))
    for child in children:
        rows.extend(_walk(child, path))
    return rows


class RustCodeAnalysis:
    def __init__(self, *, process: Processes, files: Files,
                 command: tuple[str, ...], version: str) -> None:
        self._process = process
        self._files = files
        self._command = command
        self._version = version

    def analyze(self, sources: tuple[SourceFile, ...]) -> tuple[FunctionMetric | InvalidOutput, ...]:
        if not sources:
            return ()
        stage = self._files.stage(sources)
        try:
            require_version(self._process, self._command, self._version, stage.path)
            rows, invalid = [], []
            source_by_path = {source.path: source for source in sources}
            for name, original in stage.names:
                dump = checked_run(
                    self._process, (*self._command, "-d", "-p", name), stage.path)
                output = checked_run(self._process,
                    (*self._command, "-m", "-O", "json", "-p", name), stage.path)
                source = source_by_path[original]
                if not source.content.strip() and not dump.strip() and not output.strip():
                    continue
                _check_tree(dump)
                document = json.loads(output)
                if document["kind"] != "unit" or PurePosixPath(document["name"]).name != name:
                    raise AnalysisError("rust-code-analysis returned an unexpected source unit")
                _validate_schema(document)
                _number(document["metrics"]["nom"]["total"])
                if source.language == "Python":
                    _number(document["metrics"]["nom"].get("closures", 0))
                try:
                    metrics = _walk(document, original)
                    total = _integer(document["metrics"]["nom"]["total"],
                                     what="negative function count")
                    folded = (_integer(document["metrics"]["nom"].get("closures", 0),
                                       what="negative closure count")
                              if source.language == "Python" else 0)
                except _Rejected as rejection:
                    invalid.append(InvalidOutput("rust-code-analysis", self._version,
                                                 original, "functions", str(rejection)))
                    continue
                if total - folded != len(metrics):
                    raise AnalysisError("rust-code-analysis omitted or duplicated functions")
                rows.extend(metrics)
            rows.sort(key=lambda row: (row.path, row.start, row.end, row.name))
            return (*rows, *sorted(invalid, key=lambda row: row.path))
        except (ValueError, KeyError, TypeError, OSError, OverflowError) as exc:
            raise AnalysisError(f"rust-code-analysis analysis incomplete: {exc}") from exc
        finally:
            self._files.release(stage)
