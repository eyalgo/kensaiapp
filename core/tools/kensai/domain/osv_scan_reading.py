"""Reading an osv-scanner scan's standard output into an audit reading."""

from __future__ import annotations

import json
import re

from kensai.domain.bookkeeping_shared import AuditReading, BookkeepingRefusal, PrintedAdvisory

__all__ = ["parse_osv_scan"]

_PACKAGE_NAME_SEPARATORS = re.compile(r"[-_.]+")
_NOT_A_SCAN = "so it cannot be read as a finished osv-scanner scan"
_NOT_A_SCAN_OUTPUT = "so the output cannot be read as a finished osv-scanner scan"


class _UnreadableAffectedData(Exception):
    """A vulnerability's `affected` data is present and is not in the shape a scan prints."""


def _normalised_package_name(name: str) -> str:
    """PEP 503: lowercase, each run of `-`, `_` or `.` becoming one `-`."""
    return _PACKAGE_NAME_SEPARATORS.sub("-", name).lower()


def _require_kind(value: object, kind: type) -> None:
    if not isinstance(value, kind):
        raise _UnreadableAffectedData


def _fixed_releases(vulnerability: dict, package_name: str) -> str | None:
    """The `fixed` events of the vulnerability's `affected` entries for `package_name`, without
    repeats and in data order, joined with `, `; None when there are none. Every entry is
    checked, the ones for other packages included."""
    wanted = _normalised_package_name(package_name)
    releases: list[str] = []
    affected = vulnerability.get("affected", [])
    _require_kind(affected, list)
    for entry in affected:
        _require_kind(entry, dict)
        package = entry.get("package", {})
        _require_kind(package, dict)
        is_for_package = isinstance(package.get("name"), str) and (
            _normalised_package_name(package["name"]) == wanted
        )
        ranges = entry.get("ranges", [])
        _require_kind(ranges, list)
        for version_range in ranges:
            _require_kind(version_range, dict)
            events = version_range.get("events", [])
            _require_kind(events, list)
            for event in events:
                _require_kind(event, dict)
                if "fixed" in event:
                    _require_kind(event["fixed"], str)
                    if is_for_package:
                        releases.append(event["fixed"])
    return ", ".join(dict.fromkeys(releases)) or None


def parse_osv_scan(stdout_text: str) -> AuditReading:
    """Read the standard output of `osv-scanner scan source --format json`, or refuse text that is
    not a finished scan. Standard error holds only progress lines and is not read. One advisory
    for each distinct (id, package, version), in the order the scan printed them."""
    if not stdout_text.strip():
        raise BookkeepingRefusal(
            "the scan's standard output is empty, so there is no osv-scanner scan to read."
        )
    try:
        document = json.loads(stdout_text)
    except ValueError as error:
        raise BookkeepingRefusal(
            f"the scan's standard output is not JSON, {_NOT_A_SCAN}: {error}"
        ) from None
    results = document.get("results") if isinstance(document, dict) else None
    if not isinstance(results, list):
        raise BookkeepingRefusal(
            "the scan's standard output is not a JSON object with a \"results\" list, "
            f"{_NOT_A_SCAN}."
        )
    advisories: dict[tuple[str, str, str], PrintedAdvisory] = {}
    for result_number, result in enumerate(results, 1):
        packages = result.get("packages") if isinstance(result, dict) else None
        if not isinstance(packages, list):
            raise BookkeepingRefusal(
                f'result {result_number} of the scan has no "packages" list, {_NOT_A_SCAN_OUTPUT}.'
            )
        for package_number, entry in enumerate(packages, 1):
            where = f"package {package_number} of result {result_number}"
            package = entry.get("package") if isinstance(entry, dict) else None
            name = package.get("name") if isinstance(package, dict) else None
            version = package.get("version") if isinstance(package, dict) else None
            if not isinstance(name, str) or not isinstance(version, str):
                raise BookkeepingRefusal(
                    f"{where} does not give the package's name and version as text, "
                    f"{_NOT_A_SCAN_OUTPUT}."
                )
            vulnerabilities = entry.get("vulnerabilities")
            if not isinstance(vulnerabilities, list):
                raise BookkeepingRefusal(
                    f'{where} has no "vulnerabilities" list, {_NOT_A_SCAN_OUTPUT}.'
                )
            for vulnerability_number, vulnerability in enumerate(vulnerabilities, 1):
                vulnerability_where = (
                    f"vulnerability {vulnerability_number} of package {package_number} "
                    f"in result {result_number}"
                )
                advisory = vulnerability.get("id") if isinstance(vulnerability, dict) else None
                if not isinstance(advisory, str):
                    raise BookkeepingRefusal(
                        f'{vulnerability_where} has no "id" as text, {_NOT_A_SCAN_OUTPUT}.'
                    )
                try:
                    fixed = _fixed_releases(vulnerability, name)
                except _UnreadableAffectedData:
                    raise BookkeepingRefusal(
                        f'{vulnerability_where} has "affected" data the tool cannot read, '
                        f"{_NOT_A_SCAN_OUTPUT}."
                    ) from None
                advisories.setdefault(
                    (advisory, name, version), PrintedAdvisory(advisory, name, version, fixed)
                )
    return AuditReading(tuple(advisories.values()), 0)
