#!/usr/bin/env python3
"""The finding-baseline command: split a scan against a baseline, check the baseline, identify.

Run from the instance root as
`core/tools/locked_python.sh core/tools/kensai/entrypoints/finding_baseline.py <operation> …`.

`split` prints the findings the baseline holds and those it does not, and returns 1 when one is
new. `check` prints one line when the baseline is complete, and otherwise lists on standard error
what lacks an entry and what has no finding, returning 1. `identify` prints each finding with the
identity an entry for it carries. An input the command cannot use returns 2, with nothing on
standard output and one `refused: ` line on standard error for each cause. The command writes no
file. `main` builds the real filesystem and the process's streams and hands them to `run`; the
judgement itself is `kensai.domain.finding_baseline`.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, NoReturn, TextIO

# The command reads a clone it must leave as it found it, so importing `kensai` below writes no
# `__pycache__` into the repository.
sys.dont_write_bytecode = True

# The command runs this file as a script, which puts only this file's folder on the path. The
# folder that holds `kensai` is added from the file's own place, so the repository's core and a
# pinned copy of it each import their own.
_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from kensai.adapters.filesystem import DiskFileSystem  # noqa: E402
from kensai.domain.finding_baseline import (  # noqa: E402
    Baseline,
    BaselineRefused,
    Finding,
    InputRefused,
    check_findings,
    is_full_commit_id,
    read_baseline,
    read_scan,
    split_findings,
)
from kensai.ports.filesystem import FileSystem  # noqa: E402

_PROG = "finding_baseline"
_SPLIT_NEW = 1
_CHECK_INCOMPLETE = 1
_REFUSED = 2

_DESCRIPTION = (
    "Split the findings of a Semgrep CE and gitleaks scan of core/tools into those a baseline "
    "already holds and those it does not, and check that a baseline gives every finding of its "
    "scan an outcome. A scan is three things: the JSON report semgrep scan wrote over "
    "core/tools, the JSON report gitleaks dir wrote over core/tools with --redact, and the "
    "folder both were run from, which is the root of a clone checked out at the scanned commit. "
    "The tool reads its inputs and changes no file. A finding is triaged by editing the "
    "baseline, and the head of the baseline says what an entry holds and what each outcome "
    "means. An input the tool cannot use stops the run with exit 2, nothing on standard output, "
    "and one line on standard error, beginning refused:, for each cause."
)
_SPLIT_SUMMARY = (
    "print which findings of a scan the baseline holds and which are new, and exit 1 when one "
    "is new"
)
_CHECK_SUMMARY = (
    "check that the baseline has an entry for every finding of a scan of its commit and no "
    "other entry, and exit 1 when it does not"
)
_IDENTIFY_SUMMARY = "print each finding of a scan with the identity an entry for it carries"
_SPLIT_DESCRIPTION = (
    "Print the findings of a scan in two groups. Under held: are the findings the baseline has "
    "an entry for. Under new: are the findings it has none for. A finding matches an entry when "
    "the scanner, the rule id, the file and the text the finding covers are all the same, "
    "whatever line the finding sits on. Where the scan holds more copies of one finding than the "
    "baseline has entries for it, the extra copies are new. The tool exits 0 when no finding is "
    "new, and 1 when one or more are."
)
_CHECK_DESCRIPTION = (
    "Check the baseline against a scan of the commit it names. When every finding of the scan "
    "has an entry and every entry has a finding, the tool prints one line saying so and exits 0. "
    "Otherwise it prints, on standard error, an untriaged: line for each finding with no entry "
    "and a no finding: line for each entry with no finding, and exits 1. An untriaged finding "
    "needs an entry with an outcome and a reason. An entry with no finding is removed."
)
_IDENTIFY_DESCRIPTION = (
    "Print one line for each finding of a scan: its scanner, its rule id, its file and line, "
    "and then its identity. The identity is the value an entry for that finding carries. It is "
    "sha256: followed by a digest of the text the finding covers, and it holds none of that "
    "text. The tool exits 0."
)
_WHERE = "absolute, or from the folder the tool is run in"
_BASELINE_HELP = f"the baseline file: {_WHERE}"
_SEMGREP_HELP = f"the JSON report semgrep scan wrote for the scan: {_WHERE}"
_GITLEAKS_HELP = f"the JSON report gitleaks dir wrote for the scan, made with --redact: {_WHERE}"
_TREE_HELP = (
    "the folder the scan was run from, which is the root of a clone checked out at the scanned "
    f"commit: {_WHERE}"
)
_COMMIT_HELP = "the commit the scan was made at, as its full 40-character id"

_COMMAND_LINE_UNREAD = (
    "the command line could not be read: {message}. "
    "The help, printed by --help, says how the tool is used."
)
_COMMIT_NOT_FULL = (
    'the commit given, "{commit}", is not a full commit id of 40 characters from 0-9 and a-f'
)
_COMMIT_NOT_THE_BASELINES = (
    "the commit given, {commit}, is not the commit {baseline} names, {named}. "
    "Check the baseline against a scan of the commit it names."
)


class _Unreadable(Exception):
    """argparse could not read the command line."""


class _HelpPrinted(Exception):
    """argparse printed a help and asked to exit."""


class _Parser(argparse.ArgumentParser):
    """An argparse parser that prints to the handed stream and ends in an exception, not an exit."""

    def __init__(self, *args: Any, stdout: TextIO, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._stdout = stdout

    def print_help(self, file: TextIO | None = None) -> None:
        super().print_help(file or self._stdout)

    def error(self, message: str) -> NoReturn:
        raise _Unreadable(message)

    def exit(self, status: int = 0, message: str | None = None) -> NoReturn:
        raise _HelpPrinted


class _ReadFromCwd(FileSystem):
    """Reads through the handed filesystem, a relative path from `cwd`. It has no other method."""

    def __init__(self, files: FileSystem, cwd: Path) -> None:
        self._files = files
        self._cwd = cwd

    def read(self, path: Path) -> str:
        return self._files.read(self._cwd / path)


def _build_parser(stdout: TextIO) -> argparse.ArgumentParser:
    parser = _Parser(prog=_PROG, description=_DESCRIPTION, stdout=stdout)
    operations = parser.add_subparsers(dest="operation", required=True)
    for name, summary, description, with_baseline in (
        ("split", _SPLIT_SUMMARY, _SPLIT_DESCRIPTION, True),
        ("check", _CHECK_SUMMARY, _CHECK_DESCRIPTION, True),
        ("identify", _IDENTIFY_SUMMARY, _IDENTIFY_DESCRIPTION, False),
    ):
        operation = operations.add_parser(
            name, help=summary, description=description, stdout=stdout
        )
        if with_baseline:
            operation.add_argument("--baseline", required=True, help=_BASELINE_HELP)
        if name == "check":
            operation.add_argument("--commit", required=True, help=_COMMIT_HELP)
        operation.add_argument("--semgrep", required=True, help=_SEMGREP_HELP)
        operation.add_argument("--gitleaks", required=True, help=_GITLEAKS_HELP)
        operation.add_argument("--tree", required=True, help=_TREE_HELP)
    return parser


def run(argv: list[str], *, files: FileSystem, cwd: Path, stdout: TextIO, stderr: TextIO) -> int:
    try:
        args = _build_parser(stdout).parse_args(argv)
    except _HelpPrinted:
        return 0
    except _Unreadable as unreadable:
        _refuse([_COMMAND_LINE_UNREAD.format(message=unreadable)], stderr)
        return _REFUSED
    reader = _ReadFromCwd(files, cwd)
    causes: list[str] = []
    baseline, named_commit = None, None
    if args.operation != "identify":
        baseline, named_commit = _read_baseline(Path(args.baseline), reader, causes)
    findings = _attempt(
        lambda: read_scan(
            semgrep_report=Path(args.semgrep),
            gitleaks_report=Path(args.gitleaks),
            tree=Path(args.tree),
            files=reader,
        ),
        causes,
    )
    if args.operation == "check":
        causes.extend(_commit_causes(args.commit, Path(args.baseline), named_commit))
    if causes:
        _refuse(causes, stderr)
        return _REFUSED
    assert findings is not None
    if args.operation == "identify":
        return _identify(findings, stdout)
    assert baseline is not None
    if args.operation == "split":
        return _split(baseline, findings, stdout)
    return _check(baseline, findings, args.commit, stdout, stderr)


def _attempt(read: Callable[[], Any], causes: list[str]) -> Any:
    try:
        return read()
    except InputRefused as refusal:
        causes.extend(refusal.causes)
        return None


def _read_baseline(
    path: Path, files: FileSystem, causes: list[str]
) -> tuple[Baseline | None, str | None]:
    """The baseline, or `None` after its causes; and the full commit id it names, refused or not."""
    try:
        baseline = read_baseline(path, files=files)
    except BaselineRefused as refusal:
        causes.extend(refusal.causes)
        return None, refusal.commit
    return baseline, baseline.commit


def _commit_causes(commit: str, baseline_path: Path, named: str | None) -> list[str]:
    """The one cause the commit given adds. The baseline's own commit is judged when it is read.

    The commit given is compared with the one the baseline names whenever that one is a full id,
    even when the baseline is refused for another cause, so the run reports every cause at once.
    """
    if not is_full_commit_id(commit):
        return [_COMMIT_NOT_FULL.format(commit=commit)]
    if named is not None and commit != named:
        return [
            _COMMIT_NOT_THE_BASELINES.format(commit=commit, baseline=baseline_path, named=named)
        ]
    return []


def _refuse(causes: Sequence[str], stderr: TextIO) -> None:
    stderr.write("".join(f"refused: {cause}\n" for cause in causes))


def _located(finding: Finding) -> str:
    return f"{finding.scanner} {finding.rule} {finding.path}:{finding.line}"


def _split(baseline: Baseline, findings: Sequence[Finding], stdout: TextIO) -> int:
    result = split_findings(baseline, findings)
    lines = [
        f"held: {len(result.held)}",
        *map(_located, result.held),
        f"new: {len(result.new)}",
        *map(_located, result.new),
    ]
    stdout.write("".join(f"{line}\n" for line in lines))
    return _SPLIT_NEW if result.new else 0


def _check(
    baseline: Baseline, findings: Sequence[Finding], commit: str, stdout: TextIO, stderr: TextIO
) -> int:
    result = check_findings(baseline, findings)
    if result.complete:
        stdout.write(f"complete: {len(findings)} findings at {commit}, each with an outcome\n")
        return 0
    lines = [f"untriaged: {_located(finding)}" for finding in result.untriaged]
    lines += [
        f"no finding: {entry.scanner} {entry.rule} {entry.path}" for entry in result.unmatched
    ]
    stderr.write("".join(f"{line}\n" for line in lines))
    return _CHECK_INCOMPLETE


def _identify(findings: Sequence[Finding], stdout: TextIO) -> int:
    stdout.write("".join(f"{_located(finding)} {finding.identity}\n" for finding in findings))
    return 0


def main(argv: list[str] | None = None) -> int:
    return run(
        sys.argv[1:] if argv is None else argv,
        files=DiskFileSystem(),
        cwd=Path.cwd(),
        stdout=sys.stdout,
        stderr=sys.stderr,
    )


if __name__ == "__main__":
    sys.exit(main())
