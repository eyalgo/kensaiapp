"""The catalogue of NIST SSDF controls — its model, and the parser that refuses a bad one.

The catalogue is TOML data: the framework, the version its identifiers and titles are taken from,
and for each control it maps the checks that are its evidence. The key sets are closed, so a
misspelt key is refused and never ignored. `CatalogueError` carries one whole sentence naming the
first thing that does not fit, and no file path; the caller that read the file adds it.

Pure: it reads the bytes it is handed and nothing else.
"""

from __future__ import annotations

import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass

from kensai.domain.report_evidence import Check

__all__ = ["Catalogue", "CatalogueError", "Control", "Evidence", "parse_catalogue"]

_FRAMEWORK = "NIST SP 800-218"
# A practice or a task of SP 800-218, such as `PW.7` or `PW.7.2`.
_IDENTIFIER = re.compile(r"(?:PO|PS|PW|RV)\.[0-9]+(?:\.[0-9]+)?")

_TOP_LEVEL = "the top level"
_TOP_KEYS = ("framework", "version", "controls")
_CONTROL_KEYS = ("identifier", "title", "evidence")
_EVIDENCE_KEYS = ("check", "statement", "ssdf_words", "ssdf_place")


class CatalogueError(Exception):
    """A catalogue that cannot be used; the message is one line naming why, without its path."""

    def __init__(self, cause: str) -> None:
        super().__init__(" ".join(cause.splitlines()))


@dataclass(frozen=True)
class Evidence:
    """One check as a control's evidence."""

    check: Check
    statement: str
    """What a report says that shows the check ran to a result."""
    ssdf_words: str
    """The words of the framework's text for the control that describe what the check does."""
    ssdf_place: str
    """Where in that text those words are."""


@dataclass(frozen=True)
class Control:
    identifier: str
    title: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True)
class Catalogue:
    """The mapped controls, in the file's order, which is the register's order."""

    framework: str
    version: str
    controls: tuple[Control, ...]


def parse_catalogue(data: bytes) -> Catalogue:
    """Return the catalogue `data` holds, or raise `CatalogueError` at its first fault."""
    document = _read_toml(data)
    _require_keys(document, _TOP_KEYS, _TOP_LEVEL)
    framework = _string(document, "framework", _TOP_LEVEL)
    version = _string(document, "version", _TOP_LEVEL)
    tables = _tables(
        document["controls"],
        'The value of "controls" at the top level is not a list of [[controls]] tables.',
    )
    if framework != _FRAMEWORK:
        raise CatalogueError(
            f'The framework is "{framework}", and the only framework a catalogue may name is '
            f"{_FRAMEWORK}."
        )
    if not tables:
        raise CatalogueError("It maps no control.")
    controls: dict[str, Control] = {}
    for number, table in enumerate(tables, start=1):
        control = _control(table, number)
        if control.identifier in controls:
            raise CatalogueError(
                f'The identifier "{control.identifier}" is given to more than one control.'
            )
        controls[control.identifier] = control
    return Catalogue(framework, version, tuple(controls.values()))


def _read_toml(data: bytes) -> dict[str, object]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise CatalogueError("It is not UTF-8 text.") from None
    try:
        return tomllib.loads(text)
    except (ValueError, RecursionError) as error:
        raise CatalogueError(f"It is not valid TOML: {error}") from error


def _control(table: Mapping[str, object], number: int) -> Control:
    place = f"control number {number}"
    _require_keys(table, _CONTROL_KEYS, place)
    identifier = _string(table, "identifier", place)
    if _IDENTIFIER.fullmatch(identifier) is None:
        raise CatalogueError(
            f'Control number {number} has the identifier "{identifier}", which is not an SSDF '
            "practice or task identifier such as PW.7 or PW.7.2."
        )
    title = _string(table, "title", place)
    entries = _tables(
        table["evidence"],
        f'The value of "evidence" in {place} is not a list of [[controls.evidence]] tables.',
    )
    if not entries:
        raise CatalogueError(f"Control number {number} names no evidence.")
    evidence: dict[Check, Evidence] = {}
    for entry_number, entry in enumerate(entries, start=1):
        item = _evidence(entry, f"evidence entry number {entry_number} of {place}")
        if item.check in evidence:
            raise CatalogueError(
                f'Control number {number} names the check "{item.check.value}" more than once.'
            )
        evidence[item.check] = item
    return Control(identifier, title, tuple(evidence.values()))


def _evidence(table: Mapping[str, object], place: str) -> Evidence:
    _require_keys(table, _EVIDENCE_KEYS, place)
    name = _string(table, "check", place)
    try:
        check = Check(name)
    except ValueError:
        four = ", ".join(known.value for known in Check)
        raise CatalogueError(
            f'The check "{name}" in {place} is not one of the four: {four}.'
        ) from None
    return Evidence(
        check=check,
        statement=_string(table, "statement", place),
        ssdf_words=_string(table, "ssdf_words", place),
        ssdf_place=_string(table, "ssdf_place", place),
    )


def _require_keys(table: Mapping[str, object], keys: tuple[str, ...], place: str) -> None:
    """Refuse a table whose keys are not exactly `keys`, before any value of it is read."""
    for key in table:
        if key not in keys:
            raise CatalogueError(f'The key "{key}" in {place} is not one a catalogue uses.')
    for key in keys:
        if key not in table:
            raise CatalogueError(f'The key "{key}" is missing from {place}.')


def _string(table: Mapping[str, object], key: str, place: str) -> str:
    value = table[key]
    if not isinstance(value, str) or not value:
        raise CatalogueError(f'The value of "{key}" in {place} is empty or is not a string.')
    if value.splitlines() != [value]:
        raise CatalogueError(
            f'The value of "{key}" in {place} holds a line break, '
            "and every value is printed on one line."
        )
    return value


def _tables(value: object, refusal: str) -> list[dict[str, object]]:
    if not isinstance(value, list) or not all(isinstance(entry, dict) for entry in value):
        raise CatalogueError(refusal)
    return value
