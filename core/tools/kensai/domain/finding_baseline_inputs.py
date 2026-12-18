"""Reading the finding baseline and a scan's two reports, and refusing what cannot be used.

Every cause across an input is gathered before `InputRefused` is raised, so one run names all of
them. The words of each cause are `change_text.md`'s of the change that wrote this module; a cause
is one line and carries no `refused: ` prefix. A path in a cause is shown as it was handed in.

`kensai.domain.finding_baseline` re-exports `read_baseline` and `read_scan`.
"""

from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from kensai.domain.finding_baseline_model import (
    SCANNERS,
    Baseline,
    BaselineRefused,
    Entry,
    Finding,
    InputRefused,
    Outcome,
    finding_order,
    identity_of,
    is_full_commit_id,
    is_inside_core_tools,
)
from kensai.ports.filesystem import FileSystem

_WHITESPACE = re.compile(r"\s+")
_IDENTITY = re.compile(r"sha256:[0-9a-f]{64}")
_ENTRY_KEYS = ("scanner", "rule", "path", "identity", "outcome", "reason")
_VERSION_KEYS = ("semgrep_version", "gitleaks_version")
_REDACTED = "REDACTED"
_MISSING = object()

_SEMGREP = "Semgrep CE"
_GITLEAKS = "gitleaks"
_SEMGREP_FIELDS = (
    ("check_id", str),
    ("path", str),
    ("start.line", int),
    ("start.offset", int),
    ("end.offset", int),
)
_GITLEAKS_FIELDS = (
    ("RuleID", str),
    ("File", str),
    ("StartLine", int),
    ("Match", str),
    ("Secret", str),
)

_COMMIT_MISSING = "commit is missing, or is not a full commit id of 40 characters from 0-9 and a-f"
_VERSION_MISSING = (
    "{key} is missing, empty or not a string in quotes. "
    "It names the version of the scanner the scan ran with."
)
_ENTRIES_MALFORMED = "finding is not a list of [[finding]] entries"
_OUTSIDE_BASELINE = (
    'entry {n}: path "{value}" is not inside core/tools/. '
    "A path starts core/tools/ and has no .. part."
)
_OUTSIDE_REPORT = (
    '{report}: {scanner} finding {n}: path "{value}" is not inside core/tools/. '
    "Run the scan from the root of the clone, over core/tools."
)
_UNREDACTED = (
    "{report}: a finding's Secret is not REDACTED, and the tool reads only a report made with "
    "gitleaks --redact. Make the report again with --redact."
)
_CLONE = "The tree is the clone the scan was run from"


def read_baseline(path: Path, *, files: FileSystem) -> Baseline:
    """The baseline at `path`, or `InputRefused` holding every cause found in it."""
    causes: list[str] = []
    text = _read_text(files, path, "the baseline", causes)
    document = None if text is None else _parse_toml(text, path, causes)
    entries: tuple[Entry, ...] = ()
    if document is not None:
        causes.extend(_head_causes(document, path))
        entries = _read_entries(document, path, causes)
    if causes or document is None:
        raise BaselineRefused(causes, commit=_named_commit(document))
    return Baseline(
        document["commit"], document["semgrep_version"], document["gitleaks_version"], entries
    )


def read_scan(
    *, semgrep_report: Path, gitleaks_report: Path, tree: Path, files: FileSystem
) -> tuple[Finding, ...]:
    """Every finding of the two reports in `finding_order`, or `InputRefused` with every cause."""
    causes: list[str] = []
    findings = [
        *_semgrep_findings(semgrep_report, tree, files, causes),
        *_gitleaks_findings(gitleaks_report, files, causes),
    ]
    if causes:
        raise InputRefused(causes)
    return tuple(sorted(findings, key=finding_order))


def _reason(error: Exception) -> str:
    return _WHITESPACE.sub(" ", str(error)).strip()


def _read_text(files: FileSystem, path: Path, label: str, causes: list[str]) -> str | None:
    try:
        return files.read(path)
    except (OSError, UnicodeDecodeError) as error:
        causes.append(f"{path}: {label} could not be read: {_reason(error)}")
        return None


def _parse_toml(text: str, path: Path, causes: list[str]) -> dict[str, Any] | None:
    try:
        return tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        causes.append(f"{path}: the baseline is not TOML: {_reason(error)}")
        return None


def _parse_json(text: str, path: Path, scanner: str, causes: list[str]) -> Any:
    try:
        return json.loads(text)
    except ValueError as error:
        causes.append(f"{path}: the {scanner} report is not JSON: {_reason(error)}")
        return _MISSING


def _named_commit(document: Mapping[str, Any] | None) -> str | None:
    commit = None if document is None else document.get("commit")
    return commit if isinstance(commit, str) and is_full_commit_id(commit) else None


def _head_causes(document: Mapping[str, Any], path: Path) -> list[str]:
    causes = []
    if _named_commit(document) is None:
        causes.append(f"{path}: {_COMMIT_MISSING}")
    for key in _VERSION_KEYS:
        version = document.get(key)
        if not (isinstance(version, str) and version.strip()):
            causes.append(f"{path}: {_VERSION_MISSING.format(key=key)}")
    return causes


def _read_entries(
    document: Mapping[str, Any], path: Path, causes: list[str]
) -> tuple[Entry, ...]:
    tables = document.get("finding", [])
    if not (isinstance(tables, list) and all(isinstance(table, dict) for table in tables)):
        causes.append(f"{path}: {_ENTRIES_MALFORMED}")
        return ()
    entries = []
    for n, table in enumerate(tables, start=1):
        entry_causes = _entry_causes(n, table, path)
        causes.extend(entry_causes)
        if not entry_causes:
            entries.append(_entry_of(table))
    return tuple(entries)


def _entry_causes(n: int, table: Mapping[str, Any], path: Path) -> list[str]:
    causes = []
    for key in _ENTRY_KEYS:
        if key not in table:
            causes.append(f"{path}: entry {n} has no {key}")
        elif not isinstance(table[key], str):
            causes.append(f"{path}: entry {n}: {key} is not a string in quotes")
    for key in table:
        if key not in _ENTRY_KEYS:
            causes.append(
                f"{path}: entry {n} has a key the baseline does not use: {key}. "
                "An entry holds scanner, rule, path, identity, outcome and reason, "
                "and nothing else."
            )
    causes.extend(f"{path}: {value_cause}" for value_cause in _value_causes(n, table))
    return causes


def _value_causes(n: int, table: Mapping[str, Any]) -> list[str]:
    def text(key: str) -> str | None:
        value = table.get(key)
        return value if isinstance(value, str) else None

    causes = []
    scanner, entry_path, identity = text("scanner"), text("path"), text("identity")
    outcome, reason = text("outcome"), text("reason")
    if scanner is not None and scanner not in SCANNERS:
        causes.append(f'entry {n}: scanner is "{scanner}", and it must be semgrep or gitleaks')
    if entry_path is not None and not is_inside_core_tools(entry_path):
        causes.append(_OUTSIDE_BASELINE.format(n=n, value=entry_path))
    if identity is not None and not _IDENTITY.fullmatch(identity):
        causes.append(
            f"entry {n}: identity is not sha256: followed by 64 characters from 0-9 and a-f. "
            "The identify operation prints each finding's identity."
        )
    if outcome is not None and outcome not in {member.value for member in Outcome}:
        causes.append(
            f'entry {n}: outcome "{outcome}" is not one of not-a-weakness, accepted or to-fix'
        )
    if reason is not None and not reason.strip():
        causes.append(
            f"entry {n}: reason is empty. Write one line saying why the outcome was chosen."
        )
    elif reason is not None and ("\n" in reason or "\r" in reason):
        causes.append(f"entry {n}: reason runs over more than one line. Write it as one line.")
    return causes


def _entry_of(table: Mapping[str, str]) -> Entry:
    return Entry(
        scanner=table["scanner"],
        rule=table["rule"],
        path=table["path"],
        identity=table["identity"],
        outcome=Outcome(table["outcome"]),
        reason=table["reason"],
    )


def _field(item: Any, dotted: str) -> Any:
    for part in dotted.split("."):
        if not isinstance(item, dict) or part not in item:
            return _MISSING
        item = item[part]
    return item


def _typed_fields(
    report: Path, scanner: str, n: int, item: Any, fields: tuple[tuple[str, type], ...],
    causes: list[str],
) -> dict[str, Any] | None:
    """The finding's fields by name, or `None` after a cause for each it lacks or mistypes."""
    values: dict[str, Any] = {}
    refused = False
    for name, kind in fields:
        value = _field(item, name)
        whole = kind is int
        if value is _MISSING:
            causes.append(f"{report}: {scanner} finding {n} has no {name}")
        elif not isinstance(value, kind) or (whole and isinstance(value, bool)):
            expected = "a whole number" if whole else "a string"
            causes.append(f"{report}: {scanner} finding {n}: {name} is not {expected}")
        else:
            values[name] = value
            continue
        refused = True
    return None if refused else values


def _semgrep_findings(
    report: Path, tree: Path, files: FileSystem, causes: list[str]
) -> list[Finding]:
    text = _read_text(files, report, f"the {_SEMGREP} report", causes)
    document = _MISSING if text is None else _parse_json(text, report, _SEMGREP, causes)
    if document is _MISSING:
        return []
    results = document.get("results") if isinstance(document, dict) else None
    if not isinstance(results, list):
        causes.append(
            f"{report}: the {_SEMGREP} report has no results list, so it is not a {_SEMGREP} "
            "JSON report"
        )
        return []
    findings = []
    for n, result in enumerate(results, start=1):
        values = _typed_fields(report, _SEMGREP, n, result, _SEMGREP_FIELDS, causes)
        if values is None:
            continue
        path = values["path"]
        if not is_inside_core_tools(path):
            causes.append(_OUTSIDE_REPORT.format(report=report, scanner=_SEMGREP, n=n, value=path))
            continue
        matched = _covered_bytes(report, tree, n, values, files, causes)
        if matched is not None:
            findings.append(
                Finding("semgrep", values["check_id"], path, values["start.line"], matched)
            )
    return findings


def _covered_bytes(
    report: Path, tree: Path, n: int, values: Mapping[str, Any], files: FileSystem,
    causes: list[str],
) -> str | None:
    """The identity of the bytes a result's offsets name in its file, or `None` after one cause."""
    path, start, end = values["path"], values["start.offset"], values["end.offset"]
    try:
        source = files.read(tree / path).encode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        causes.append(
            f"{report}: {_SEMGREP} finding {n}: {path} could not be read under {tree}: "
            f"{_reason(error)}. {_CLONE}."
        )
        return None
    if not 0 <= start <= end <= len(source):
        causes.append(
            f"{report}: {_SEMGREP} finding {n}: bytes {start} to {end} are not a span of {path} "
            f"under {tree}, which is {len(source)} bytes long. {_CLONE}, at the scanned commit."
        )
        return None
    return identity_of(source[start:end])


def _gitleaks_findings(report: Path, files: FileSystem, causes: list[str]) -> list[Finding]:
    text = _read_text(files, report, f"the {_GITLEAKS} report", causes)
    document = _MISSING if text is None else _parse_json(text, report, _GITLEAKS, causes)
    if document is _MISSING:
        return []
    if not isinstance(document, list):
        causes.append(
            f"{report}: the {_GITLEAKS} report is not a list of findings, so it is not a "
            f"{_GITLEAKS} JSON report"
        )
        return []
    findings = []
    unredacted = False
    for n, item in enumerate(document, start=1):
        values = _typed_fields(report, _GITLEAKS, n, item, _GITLEAKS_FIELDS, causes)
        if values is None:
            continue
        unredacted = unredacted or values["Secret"] != _REDACTED
        if not is_inside_core_tools(values["File"]):
            causes.append(
                _OUTSIDE_REPORT.format(report=report, scanner=_GITLEAKS, n=n, value=values["File"])
            )
            continue
        findings.append(
            Finding(
                "gitleaks",
                values["RuleID"],
                values["File"],
                values["StartLine"],
                identity_of(values["Match"].encode("utf-8")),
            )
        )
    if unredacted:
        causes.append(_UNREDACTED.format(report=report))
    return findings
