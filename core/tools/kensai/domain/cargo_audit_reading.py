"""Reading a `cargo audit --json` report's standard output into an audit reading."""

from __future__ import annotations

import json

from kensai.domain.bookkeeping_shared import AuditReading, BookkeepingRefusal, PrintedAdvisory

__all__ = ["parse_cargo_audit"]

_NOT_A_REPORT = "so it cannot be read as a finished cargo audit report"
_NOT_A_REPORT_OUTPUT = "so the output cannot be read as a finished cargo audit report"
_SECTION = "the report's \"vulnerabilities\" object"
_ENTRY_TEXT_KEYS = (
    ("advisory.id", "advisory", "id"),
    ("package.name", "package", "name"),
    ("package.version", "package", "version"),
)


def _report_document(stdout_text: str) -> object:
    """The JSON the text holds, or a refusal for text that is empty or is not JSON."""
    if not stdout_text.strip():
        raise BookkeepingRefusal(
            "the cargo audit's standard output is empty, so there is no cargo audit report to read."
        )
    try:
        return json.loads(stdout_text)
    except ValueError as error:
        raise BookkeepingRefusal(
            f"the cargo audit's standard output is not JSON, {_NOT_A_REPORT}: {error}"
        ) from None


def _vulnerabilities_section(document: object) -> dict:
    """The report's `vulnerabilities` object, with `found`, `count` and `list` of the right
    kinds, or a refusal naming the first of them that is not."""
    section = document.get("vulnerabilities") if isinstance(document, dict) else None
    if not isinstance(section, dict):
        raise BookkeepingRefusal(
            "the cargo audit's standard output is not a JSON object with a \"vulnerabilities\" "
            f"object, {_NOT_A_REPORT}."
        )
    count = section.get("count")
    if not isinstance(section.get("found"), bool):
        raise BookkeepingRefusal(
            f'{_SECTION} has no "found" that is true or false, {_NOT_A_REPORT_OUTPUT}.'
        )
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise BookkeepingRefusal(
            f'{_SECTION} has no "count" that is a whole number of 0 or more, '
            f"{_NOT_A_REPORT_OUTPUT}."
        )
    if not isinstance(section.get("list"), list):
        raise BookkeepingRefusal(
            f'{_SECTION} has no "list" that is a JSON list, {_NOT_A_REPORT_OUTPUT}.'
        )
    return section


def _text_at(entry: dict, outer: str, inner: str) -> str | None:
    holder = entry.get(outer)
    value = holder.get(inner) if isinstance(holder, dict) else None
    return value if isinstance(value, str) else None


def _read_entry(number: int, entry: object) -> PrintedAdvisory:
    """One entry of `list` as a printed advisory, or a refusal naming the entry and the key."""
    where = f'entry {number} of the report\'s "list"'
    if not isinstance(entry, dict):
        raise BookkeepingRefusal(f"{where} is not a JSON object, {_NOT_A_REPORT_OUTPUT}.")
    texts = []
    for key, outer, inner in _ENTRY_TEXT_KEYS:
        text = _text_at(entry, outer, inner)
        if text is None:
            raise BookkeepingRefusal(f'{where} has no "{key}" as text, {_NOT_A_REPORT_OUTPUT}.')
        texts.append(text)
    versions = entry.get("versions")
    patched = versions.get("patched") if isinstance(versions, dict) else None
    if not isinstance(patched, list):
        raise BookkeepingRefusal(f'{where} has no "versions.patched" list, {_NOT_A_REPORT_OUTPUT}.')
    if not all(isinstance(member, str) for member in patched):
        raise BookkeepingRefusal(
            f'{where} has a member of "versions.patched" that is not text, '
            f"{_NOT_A_REPORT_OUTPUT}."
        )
    return PrintedAdvisory(*texts, "; ".join(dict.fromkeys(patched)) if patched else None)


def _require_counts_agree(section: dict) -> None:
    count, length, found = section["count"], len(section["list"]), section["found"]
    if count != length:
        raise BookkeepingRefusal(
            f'the report\'s "count" says {count}, and the number of entries in its "list" is '
            f"{length}, {_NOT_A_REPORT_OUTPUT}."
        )
    if not found and length:
        raise BookkeepingRefusal(
            f'the report\'s "found" is false, and its "list" holds entries, {_NOT_A_REPORT_OUTPUT}.'
        )
    if found and not length:
        raise BookkeepingRefusal(
            f'the report\'s "found" is true, and its "list" is empty, {_NOT_A_REPORT_OUTPUT}.'
        )


def _require_no_warnings(document: dict) -> None:
    """A report whose `warnings` is absent, or an object every value of which is an empty list,
    passes. Any other is refused: what a report with warnings should print is not ruled."""
    warnings = document.get("warnings", {})
    if not isinstance(warnings, dict) or not all(isinstance(v, list) for v in warnings.values()):
        raise BookkeepingRefusal(
            'the cargo audit report\'s "warnings" section is not an object of lists, so the '
            "report is not read."
        )
    if any(warnings.values()):
        raise BookkeepingRefusal(
            'the cargo audit report lists warnings in its "warnings" section, and a report with '
            "warnings is not read."
        )


def parse_cargo_audit(stdout_text: str) -> AuditReading:
    """Read the standard output of `cargo audit --json`, or refuse text that is not a finished
    report. Standard error is not read, and only the keys of the report this reader names are.
    The checks run in a fixed order and stop at the first fault: the section's kinds, each entry
    in order, `count` and `found` against `list`, then `warnings`, which is last. One advisory
    for each distinct (id, package, version), in the order of the report's list, the first of a
    repeated triple winning. `fixed` is the entry's patched versions without repeats, joined
    with `; `, and None when it has none."""
    document = _report_document(stdout_text)
    section = _vulnerabilities_section(document)
    printed = [_read_entry(number, entry) for number, entry in enumerate(section["list"], 1)]
    _require_counts_agree(section)
    _require_no_warnings(document)
    advisories: dict[tuple[str, str, str], PrintedAdvisory] = {}
    for advisory in printed:
        advisories.setdefault((advisory.advisory, advisory.package, advisory.version), advisory)
    return AuditReading(tuple(advisories.values()), 0)
