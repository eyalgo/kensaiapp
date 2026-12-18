"""Parse scc's by-file JSON, requiring a row for every staged source.

Command/output owner: https://github.com/boyter/scc/tree/v4.1.0
"""
from __future__ import annotations

import json
from pathlib import PurePosixPath

from kensai.adapters.code_quality.process import checked_run, require_version
from kensai.domain.code_quality.model import FileSize, InvalidOutput, SourceFile
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import AnalysisError, Processes


_COUNTERS = (("Lines", "physical lines"), ("Code", "code lines"),
             ("Comment", "comment lines"), ("Blank", "blank lines"), ("Bytes", "bytes"))


class Scc:
    def __init__(self, *, process: Processes, files: Files,
                 command: tuple[str, ...], version: str) -> None:
        self._process = process
        self._files = files
        self._command = command
        self._version = version

    def analyze(self, sources: tuple[SourceFile, ...]) -> tuple[FileSize | InvalidOutput, ...]:
        if not sources:
            return ()
        stage = self._files.stage(sources)
        try:
            require_version(self._process, self._command, self._version, stage.path)
            output = checked_run(self._process, (*self._command, "--no-config", "--no-gitignore",
                "--no-ignore", "--no-scc-ignore", "--by-file", "--format", "json", "."), stage.path)
            names = dict(stage.names)
            rows, invalid = [], []
            seen = set()
            for group in json.loads(output):
                for item in group["Files"]:
                    name = PurePosixPath(item["Location"]).name
                    if name not in names or name in seen:
                        raise AnalysisError(f"scc returned an unknown or duplicate source: {name}")
                    seen.add(name)
                    values = {counter: item[counter] for counter, _ in _COUNTERS}
                    for counter, value in values.items():
                        if type(value) is not int:
                            raise AnalysisError(f"scc invalid {counter}: {value!r}")
                    negative = [(counter, value) for counter, value in values.items() if value < 0]
                    if negative:
                        counter, value = negative[0]
                        invalid.append(InvalidOutput("scc", self._version, names[name],
                            "file size", f"negative {counter} {value}"))
                        continue
                    for counter, measure in _COUNTERS:
                        value = item[counter]
                        rows.append(FileSize(names[name], measure, value))
            if seen != set(names):
                raise AnalysisError(f"scc omitted candidate files: {sorted(set(names) - seen)}")
            rows.sort(key=lambda row: (row.path, list(dict(_COUNTERS).values())
                                       .index(row.measure)))
            return (*rows, *sorted(invalid, key=lambda row: row.path))
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise AnalysisError(f"scc analysis incomplete: {exc}") from exc
        finally:
            self._files.release(stage)
