"""Reading the text uv's audit printed into an audit reading."""

from __future__ import annotations

import re
from dataclasses import replace

from kensai.domain.bookkeeping_shared import AuditReading, BookkeepingRefusal, PrintedAdvisory

__all__ = ["AUDIT_ADVISORY_INFORMATION", "AUDIT_ERROR_PREFIX", "parse_audit"]

AUDIT_ERROR_PREFIX = "error:"
AUDIT_ADVISORY_INFORMATION = "Advisory information:"
_AUDIT_SUMMARY_LINE = re.compile(
    r"^Found (no|[0-9]+) known vulnerabilit(?:y|ies)"
    r"(?: and (no|[0-9]+) adverse project status(?:es)?)? in [0-9]+ packages?$"
)
_AUDIT_PACKAGE_HEADING = re.compile(r"^(\S+) (\S+) has [0-9]+ known vulnerabilit(?:y|ies):$")
_AUDIT_ADVISORY_LINE = re.compile(r"^- (\S+): ")
_AUDIT_FIXED_LINE = re.compile(r"^\s+Fixed in: (.+)$")


def _summary_count(word: str) -> int:
    return 0 if word == "no" else int(word)


def parse_audit(stdout_text: str, stderr_text: str) -> AuditReading:
    """Read the text uv's audit printed, standard output then standard error as one line
    sequence, or refuse input that is not a finished uv audit."""
    lines = stdout_text.splitlines() + stderr_text.splitlines()
    if not any(line.strip() for line in lines):
        raise BookkeepingRefusal(
            "both audit output files are empty, so there is no audit output to read."
        )
    error_line = next((line for line in lines if line.startswith(AUDIT_ERROR_PREFIX)), None)
    if error_line is not None:
        raise BookkeepingRefusal(
            f"the audit printed an error, and the output of a failed audit is not read: "
            f"{error_line}"
        )
    summary = None
    advisories: list[PrintedAdvisory] = []
    heading: tuple[str, str] | None = None
    for line in lines:
        text = line.rstrip()
        summary_match = _AUDIT_SUMMARY_LINE.match(text)
        if summary_match is not None:
            summary = summary if summary is not None else summary_match
            heading = None
            continue
        heading_match = _AUDIT_PACKAGE_HEADING.match(text)
        if heading_match is not None:
            heading = (heading_match.group(1), heading_match.group(2))
            continue
        if heading is None or not text.strip():
            continue
        advisory_match = _AUDIT_ADVISORY_LINE.match(text)
        fixed_match = _AUDIT_FIXED_LINE.match(text)
        if advisory_match is not None:
            advisories.append(PrintedAdvisory(advisory_match.group(1), *heading, None))
        elif fixed_match is not None and advisories:
            advisories[-1] = replace(advisories[-1], fixed=fixed_match.group(1))
        elif not text.lstrip().startswith(AUDIT_ADVISORY_INFORMATION):
            heading = None
    if summary is None:
        raise BookkeepingRefusal(
            'the audit output has no summary line "Found ... known vulnerabilities", so it '
            "cannot be read as a finished uv audit."
        )
    counted = _summary_count(summary.group(1))
    if counted != len(advisories):
        raise BookkeepingRefusal(
            f"the audit's summary counts {counted} known vulnerabilities, and its output "
            f"lists {len(advisories)} advisories."
        )
    adverse = _summary_count(summary.group(2) or "no")
    return AuditReading(tuple(advisories), adverse)
