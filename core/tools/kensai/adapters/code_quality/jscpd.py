"""Run exact token-clone detection within one population, validating scanned-source evidence.

Output contract: https://github.com/kucherenko/jscpd/tree/v5.4.3 — `statistics.total` counts,
`summary.files[]` as the analysed-file inventory, and `duplicates[]` rows with `kind`, `lines`
and `firstFile`/`secondFile` `name`, `start` and `end`. Detection runs at jscpd's own defaults.
"""
from __future__ import annotations

import json
from pathlib import PurePosixPath

from kensai.adapters.code_quality.process import require_version
from kensai.domain.code_quality.model import Clone, InvalidOutput, SourceFile
from kensai.domain.code_quality.effects import Files
from kensai.ports.code_quality import AnalysisError, Processes, ToolNotInstalled

# 5.4.3 prints this on stderr, with exit 0 and a valid report, when every staged file is below its
# minimum block. It is the one stderr line this adapter accepts, and only for an empty report.
NO_FILES_WARNING = ("Warning: jscpd analyzed no files: check the paths and the --format, "
                    "--ignore and --pattern filters")


def jscpd_arguments(count: int, largest: int) -> tuple[str, ...]:
    """Flags only. The size cap admits the largest staged file, because 5.4.3 skips a larger one
    with exit 0 and no report; the summary lists every analysed file."""
    return ("--no-gitignore", "--pattern", "source*", "--absolute", "--silent",
            "--reporters", "json", "--output", ".", "--max-size", str(largest + 1),
            "--summary", "--summary-top", str(count), ".")


def _integer(value: object) -> bool:
    return type(value) is int


def _inventory(entries: list, names: dict[str, str], total: object) -> None:
    if not _integer(total) or total != len(entries):
        raise AnalysisError("jscpd returned an invalid source inventory: its length differs "
                            "from the sources total")
    folders, seen = set(), set()
    for entry in entries:
        path = PurePosixPath(entry["path"])
        if ".." in path.parts or path.name not in names or path.name in seen:
            raise AnalysisError("jscpd returned an invalid source inventory: an entry names a "
                                "file the adapter did not stage, or lists one twice")
        seen.add(path.name)
        folders.add(path.parent)
    if len(folders) > 1:
        raise AnalysisError("jscpd returned an invalid source inventory: entries span folders")


def _defect(row: dict, names: dict[str, str]) -> str | None:
    """The reason a well-formed row cannot describe source, or None for a usable row."""
    first, second = row["firstFile"], row["secondFile"]
    spans = ((first["start"], first["end"]), (second["start"], second["end"]))
    if any(start < 1 or end < 1 for start, end in spans) or row["lines"] < 1:
        reason = "a line below 1"
    elif any(end < start for start, end in spans):
        reason = "an end before its start"
    else:
        return None
    first_path = names[PurePosixPath(first["name"]).name]
    second_path = names[PurePosixPath(second["name"]).name]
    return (f"clone row {first_path}:{spans[0][0]}-{spans[0][1]} and "
            f"{second_path}:{spans[1][0]}-{spans[1][1]} has {reason}")


class Jscpd:
    def __init__(self, *, process: Processes, files: Files,
                 command: tuple[str, ...], version: str) -> None:
        self._process = process
        self._files = files
        self._command = command
        self._version = version

    def analyze(self, sources: tuple[SourceFile, ...]) -> tuple[Clone | InvalidOutput, ...]:
        if len({source.population for source in sources}) > 1:
            raise AnalysisError("jscpd requires one source population per run")
        if not sources:
            return ()
        stage = self._files.stage(sources)
        try:
            require_version(self._process, self._command, self._version, stage.path)
            largest = max(len(source.content) for source in sources)
            command = (*self._command, *jscpd_arguments(len(sources), largest))
            result = self._process.run(command, stage.path)
            if result.not_installed:
                raise ToolNotInstalled(f"{command[0]} is not installed")
            warned = result.stderr.strip() == NO_FILES_WARNING
            if result.returncode != 0 or (result.stderr.strip() and not warned):
                raise AnalysisError(f"{command[0]} failed: {result.returncode}: {result.stderr}")
            document = json.loads(self._files.read(stage.path, "jscpd-report.json"))
            names = dict(stage.names)
            duplicates = document["duplicates"]
            inventory = document["summary"]["files"]
            total = document["statistics"]["total"]
            if not isinstance(duplicates, list) or not isinstance(inventory, list):
                raise AnalysisError("jscpd returned invalid report containers")
            if not _integer(total["clones"]) or total["clones"] != len(duplicates):
                raise AnalysisError("jscpd omitted clone rows or returned invalid clone counts")
            _inventory(inventory, names, total["sources"])
            if warned and (total["sources"] or duplicates):
                raise AnalysisError("jscpd warned it analysed no files but reported sources")
            clones, defects = [], {}
            for item in duplicates:
                first, second = item["firstFile"], item["secondFile"]
                if item["kind"] != "exact":
                    raise AnalysisError(f"jscpd returned a {item['kind']!r} clone at its defaults")
                counts = (first["start"], first["end"], second["start"], second["end"],
                          item["lines"])
                if not all(_integer(value) for value in counts):
                    raise AnalysisError("jscpd invalid clone location or length")
                first_name = names[PurePosixPath(first["name"]).name]
                second_name = names[PurePosixPath(second["name"]).name]
                defect = _defect(item, names)
                if defect is not None:
                    for path in (first_name, second_name):
                        defects.setdefault(path, set()).add(defect)
                    continue
                clones.append(Clone(first_name, first["start"], first["end"], second_name,
                                    second["start"], second["end"], item["lines"]))
            clones.sort(key=lambda row: (row.first_path, row.first_start,
                                         row.second_path, row.second_start))
            invalid = [InvalidOutput("jscpd", self._version, path, "duplication",
                                     "; ".join(sorted(reasons)))
                       for path, reasons in sorted(defects.items())]
            return (*clones, *invalid)
        except (ValueError, KeyError, TypeError, OSError) as exc:
            raise AnalysisError(f"jscpd analysis incomplete: {exc}") from exc
        finally:
            self._files.release(stage)
