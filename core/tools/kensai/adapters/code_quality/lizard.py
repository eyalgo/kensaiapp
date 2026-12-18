"""Lizard native Swift NLOC/CCN, guarded by a pinned nonexecuting syntax parser.

CSV schema: https://github.com/terryyin/lizard/tree/1.26.1
"""
from __future__ import annotations

from collections import Counter
import csv
import io
from pathlib import PurePosixPath
import re

from kensai.adapters.code_quality.process import checked_run, require_version
from kensai.domain.code_quality.model import FunctionMetric, InvalidOutput, SourceFile
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import AnalysisError, Processes, ToolNotInstalled


_DECLARATION = re.compile(
    r"\((?:func_decl|constructor_decl|destructor_decl)\b[^\n]*?range=\[[^\n]*?:(\d+):\d+"
    r" - line:\d+:\d+\] \"([^\"]+)\"")
_NODE_HEADER = re.compile(r"^(\s*)\((\w+)\b")
_QUOTED_TEXT = re.compile(r'"(?:\\.|[^"\\])*"')
_COMPLEXITY_DEFINITION = (
    "native Swift cyclomatic complexity; closure branches belong to enclosing function"
)


def _expected_declarations(tree: str) -> Counter[tuple[int, str]]:
    """Count declaration-owned bodies using the dump's indented node headers."""
    ancestors: list[tuple[int, tuple[int, str] | None]] = []
    expected: Counter[tuple[int, str]] = Counter()
    for line in tree.splitlines():
        node = _NODE_HEADER.match(line)
        if node is None:
            continue
        indent = len(node[1])
        while ancestors and ancestors[-1][0] >= indent:
            ancestors.pop()
        if node[2] == "brace_stmt" and ancestors:
            declaration = ancestors[-1][1]
            if declaration is not None:
                expected[declaration] += 1
        declaration = _DECLARATION.search(line)
        key = None
        flags = _QUOTED_TEXT.sub("", line).split()
        if declaration is not None and "implicit" not in flags:
            key = (int(declaration[1]), declaration[2].split("(", 1)[0])
        ancestors.append((indent, key))
    return expected


class Lizard:
    def __init__(self, *, process: Processes, files: Files, command: tuple[str, ...],
                 version: str, parser: tuple[str, ...], parser_version: str) -> None:
        self._process = process
        self._files = files
        self._command = command
        self._version = version
        self._parser = parser
        self._parser_version = parser_version

    def analyze(self, sources: tuple[SourceFile, ...]) -> tuple[FunctionMetric | InvalidOutput, ...]:
        if not sources:
            return ()
        stage = self._files.stage(sources)
        try:
            require_version(self._process, self._command, self._version, stage.path)
            version = self._parser_run(("--version",), stage.path)
            if re.search(r"Swift version ([\d.]+)", version).group(1) != self._parser_version:
                raise AnalysisError(f"Swift parser version mismatch: {version}")
            rows, invalid = [], []
            for name, original in stage.names:
                tree = self._parser_run(("-frontend", "-dump-parse", name), stage.path)
                if "(source_file " not in tree:
                    raise AnalysisError("Swift parser returned no source unit")
                expected = _expected_declarations(tree)
                output = checked_run(self._process,
                    (*self._command, "--csv", "--no-gitignore", "-i", "-1", name), stage.path)
                actual, file_rows, defects = Counter(), [], []
                for fields in csv.reader(io.StringIO(output)):
                    if len(fields) != 11 or PurePosixPath(fields[6]).name != name:
                        raise AnalysisError("Lizard returned a malformed function row")
                    size, ccn, start, end = (int(fields[index]) for index in (0, 1, 9, 10))
                    if size < 1 or ccn < 1 or start < 1 or end < start:
                        defects.append(
                            f"function {fields[7]} has size {size}, cyclomatic complexity {ccn} "
                            f"and location {start}-{end}: a size or cyclomatic complexity below 1, "
                            "or an invalid location")
                        continue
                    if (start, fields[7]) not in expected:
                        defects.append(f"function {fields[7]} at line {start} is not declared "
                                       "in the file")
                        continue
                    actual[(start, fields[7])] += 1
                    file_rows.append(FunctionMetric(original, fields[7], start, end, size, ccn,
                        "Lizard", "native non-comment source lines (NLOC)",
                        _COMPLEXITY_DEFINITION))
                if defects:
                    invalid.append(InvalidOutput("Lizard", self._version, original, "functions",
                                                 "; ".join(defects)))
                    continue
                rows.extend(file_rows)
                if actual != expected:
                    raise AnalysisError("Lizard omitted or duplicated parsed Swift functions")
            rows.sort(key=lambda row: (row.path, row.start, row.end, row.name))
            return (*rows, *sorted(invalid, key=lambda row: row.path))
        except (ValueError, KeyError, TypeError, AttributeError, OSError, csv.Error) as exc:
            raise AnalysisError(f"Lizard analysis incomplete: {exc}") from exc
        finally:
            self._files.release(stage)

    def _parser_run(self, arguments: tuple[str, ...], cwd: str) -> str:
        result = self._process.run((*self._parser, *arguments), cwd)
        if result.not_installed:
            raise ToolNotInstalled(f"{self._parser[0]} is not installed")
        if result.returncode != 0:
            raise AnalysisError(f"Swift parser failed: {result.returncode}: {result.stderr}")
        return result.stdout
