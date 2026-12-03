"""The security evidence register of one commit — its reports gathered, and the text they make.

A report is every entry of the commit's tree whose file name is exactly `security-report.md`. Each
is read from the commit as it is held there; one that is no regular file, or no UTF-8 text, is kept
with the reason and is evidence through no check. The register lists, under each control of the
catalogue, the reports that are evidence through one of its checks.

The register is a function of the commit and the catalogue alone: no date, host or absolute path
goes into it, and its order is the paths' own bytes, never a locale's.

Pure: it reaches git only through the `Git` it is handed.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from kensai.domain.report_evidence import Check, evidenced_checks
from kensai.domain.ssdf_catalogue import Catalogue, Control
from kensai.ports.git import Git, TreeEntry

REPORT_NAME = "security-report.md"

_REGULAR_FILE_MODES = frozenset({"100644", "100755"})
_TITLE = "# Security evidence register — NIST SSDF"
_UNREADABLE_HEADING = "## Reports that could not be read"
_NOTHING_LISTED = "none"
# A line break, which would add a line to the register, or a byte of a path that is not UTF-8,
# which `surrogateescape` keeps as a lone surrogate and which UTF-8 text cannot hold.
_UNPRINTABLE_IN_A_PATH = re.compile("[\r\n\udc80-\udcff]")
_REPLACEMENT = "�"


class Unreadable(str, Enum):
    """Why a report could not be read, in the register's words."""

    NOT_UTF8 = "not UTF-8 text"
    SYMBOLIC_LINK = "a symbolic link"
    SUBMODULE = "a submodule"


_UNREADABLE_MODES = {"120000": Unreadable.SYMBOLIC_LINK, "160000": Unreadable.SUBMODULE}


@dataclass(frozen=True)
class GatheredReport:
    """One report of a commit."""

    path: str
    """From the repository's top level, as the `Git` listing keys it."""
    checks: frozenset[Check]
    """The checks it is evidence through; empty whenever `unreadable` is set."""
    unreadable: Unreadable | None


def gather_reports(top: Path, commit_id: str, *, git: Git) -> list[GatheredReport]:
    """Return every report the commit `commit_id` holds, ordered by the bytes of its path.

    `GitError` when git fails, and `ValueError` for a report entry of a mode the port's contract
    does not admit.
    """
    entries = git.tree_listing(top, commit_id)
    paths = [path for path in entries if path.rsplit("/", 1)[-1] == REPORT_NAME]
    return [
        _read_report(top, path, entries[path], git=git)
        for path in sorted(paths, key=_path_bytes)
    ]


def render_register(
    commit_id: str, catalogue: Catalogue, reports: Sequence[GatheredReport]
) -> str:
    """Return the register of `reports`, listed in the order given, ending in one newline."""
    unread = [
        _listed(report.path, report.unreadable.value)
        for report in reports
        if report.unreadable is not None
    ]
    summary = [
        f"Commit read: `{commit_id}`",
        f"Catalogue: {catalogue.framework}, {catalogue.version}",
        f"Reports: {len(reports)} tracked, {len(unread)} could not be read",
    ]
    blocks = [[_TITLE], summary]
    for control in catalogue.controls:
        blocks.extend(_control_blocks(control, reports))
    blocks.extend([[_UNREADABLE_HEADING], unread or [_NOTHING_LISTED]])
    return "\n\n".join("\n".join(lines) for lines in blocks) + "\n"


def _path_bytes(path: str) -> bytes:
    return path.encode("utf-8", "surrogateescape")


def _read_report(top: Path, path: str, entry: TreeEntry, *, git: Git) -> GatheredReport:
    if entry.mode in _UNREADABLE_MODES:
        return _unread(path, _UNREADABLE_MODES[entry.mode])
    if entry.mode not in _REGULAR_FILE_MODES:
        raise ValueError(f"{path}: git listed an entry of mode {entry.mode}")
    try:
        text = git.blob_bytes(top, entry.object_id).decode("utf-8")
    except UnicodeDecodeError:
        return _unread(path, Unreadable.NOT_UTF8)
    return GatheredReport(path, evidenced_checks(text), None)


def _unread(path: str, reason: Unreadable) -> GatheredReport:
    return GatheredReport(path, frozenset(), reason)


def _control_blocks(control: Control, reports: Sequence[GatheredReport]) -> list[list[str]]:
    """The heading, the `Evidence:` lines and the list of one control."""
    statements = [f"Evidence: {item.check.value} — {item.statement}" for item in control.evidence]
    listed = []
    for report in reports:
        shared = [item.check.value for item in control.evidence if item.check in report.checks]
        if shared:
            listed.append(_listed(report.path, ", ".join(shared)))
    return [
        [f"## {control.identifier} — {control.title}"],
        statements,
        listed or [_NOTHING_LISTED],
    ]


def _listed(path: str, what: str) -> str:
    return f"- `{_UNPRINTABLE_IN_A_PATH.sub(_REPLACEMENT, path)}` — {what}"
