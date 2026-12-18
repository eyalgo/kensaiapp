"""Normalize lint findings without confusing ShellCheck's parse/read failures with quality debt.

Exit/JSON contract: https://github.com/koalaman/shellcheck/tree/v0.12.0
"""
from __future__ import annotations

import json
from pathlib import PurePosixPath

from kensai.adapters.code_quality.process import require_version
from kensai.domain.code_quality.model import Diagnostic, InvalidOutput, LintSeverity, SourceFile
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import AnalysisError, Processes, ToolNotInstalled


_PARSE_FAILURES = {1072, 1073}
_COORDINATES = ("line", "column", "endLine", "endColumn")


class ShellCheck:
    def __init__(self, *, process: Processes, files: Files,
                 command: tuple[str, ...], version: str) -> None:
        self._process = process
        self._files = files
        self._command = command
        self._version = version

    def analyze(self, sources: tuple[SourceFile, ...]) -> tuple[Diagnostic | InvalidOutput, ...]:
        if not sources:
            return ()
        stage = self._files.stage(sources)
        try:
            require_version(self._process, self._command, self._version, stage.path)
            names = dict(stage.names)
            result = self._process.run((*self._command, "--norc", "--format=json1", "--shell=bash",
                                        *names), stage.path)
            if result.not_installed:
                raise ToolNotInstalled(f"{self._command[0]} is not installed")
            if result.returncode not in (0, 1) or result.stderr.strip():
                raise AnalysisError(f"ShellCheck could not analyze its input: {result.stderr}")
            document = json.loads(result.stdout)
            comments = document["comments"]
            if not isinstance(comments, list) or (result.returncode == 1 and not comments):
                raise AnalysisError("ShellCheck returned incomplete diagnostic output")
            diagnostics, rejected = [], {}
            for item in comments:
                if type(item["code"]) is not int or item["code"] in _PARSE_FAILURES:
                    raise AnalysisError(f"ShellCheck parse failure: {item['message']}")
                path = names[PurePosixPath(item["file"]).name]
                coordinates = {key: item[key] for key in _COORDINATES}
                if any(type(value) is not int for value in coordinates.values()):
                    raise AnalysisError("ShellCheck returned invalid diagnostic coordinates")
                below = [key for key, value in coordinates.items() if value < 1]
                if below:
                    rejected.setdefault(path, f"{below[0]} {coordinates[below[0]]} is below 1")
                    continue
                diagnostics.append(Diagnostic(path, *coordinates.values(),
                    LintSeverity(item["level"]), item["code"], item["message"]))
            kept = sorted((row for row in diagnostics if row.path not in rejected),
                          key=lambda row: (row.path, row.line, row.column, row.code))
            invalid = [InvalidOutput("ShellCheck", self._version, path, "lint", defect)
                       for path, defect in sorted(rejected.items())]
            return (*kept, *invalid)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise AnalysisError(f"ShellCheck analysis incomplete: {exc}") from exc
        finally:
            self._files.release(stage)
