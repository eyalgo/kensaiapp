"""Tests of the SSDF catalogue's model and parser."""

from __future__ import annotations

import dataclasses

import pytest

from kensai.domain.report_evidence import Check
from kensai.domain.ssdf_catalogue import (
    Catalogue,
    CatalogueError,
    Control,
    Evidence,
    parse_catalogue,
)

TOP = {"framework": '"NIST SP 800-218"', "version": '"Version 1.1"'}


def toml_table(header: str, values: dict[str, str]) -> str:
    return "\n".join([header, *(f"{key} = {value}" for key, value in values.items())]) + "\n"


def evidence_values(**changes: str) -> dict[str, str]:
    values = {
        "check": '"gitleaks"',
        "statement": '"a line"',
        "ssdf_words": '"words"',
        "ssdf_place": '"task statement"',
    }
    return {**values, **changes}


def control_toml(
    identifier: str = '"PW.7.2"',
    title: str = '"A title"',
    evidence: tuple[dict[str, str], ...] | None = None,
) -> str:
    entries = (evidence_values(),) if evidence is None else evidence
    head = toml_table("[[controls]]", {"identifier": identifier, "title": title})
    return head + "".join(toml_table("[[controls.evidence]]", entry) for entry in entries)


def catalogue_bytes(*controls: str, **top: str) -> bytes:
    body = "".join(controls or (control_toml(),))
    return (toml_table("", {**TOP, **top}) + body).encode()


def refusal(data: bytes) -> str:
    with pytest.raises(CatalogueError) as raised:
        parse_catalogue(data)
    message = str(raised.value)
    assert message.splitlines() == [message]
    return message


def without(values: dict[str, str], key: str) -> dict[str, str]:
    return {name: value for name, value in values.items() if name != key}


def test_a_valid_catalogue_parses_in_file_order():
    data = catalogue_bytes(
        control_toml(
            identifier='"RV.1.1"',
            title='"Second in name, first in file"',
            evidence=(evidence_values(), evidence_values(check='"dependency audit"')),
        ),
        control_toml(identifier='"PW.4"'),
    )

    catalogue = parse_catalogue(data)

    first_evidence = Evidence(Check.GITLEAKS, "a line", "words", "task statement")
    assert catalogue == Catalogue(
        framework="NIST SP 800-218",
        version="Version 1.1",
        controls=(
            Control(
                "RV.1.1",
                "Second in name, first in file",
                (first_evidence, dataclasses.replace(first_evidence, check=Check.DEPENDENCY_AUDIT)),
            ),
            Control("PW.4", "A title", (first_evidence,)),
        ),
    )


def test_non_utf8_data_is_refused():
    assert refusal(b"\xff\xfe") == "It is not UTF-8 text."


def test_data_that_is_not_toml_is_refused():
    assert refusal(b"framework = \n").startswith("It is not valid TOML: ")


def test_deeply_nested_data_is_refused_and_never_raises_through():
    assert refusal(b"x = " + b"[" * 100_000).startswith("It is not valid TOML: ")


@pytest.mark.parametrize(
    ("data", "key", "place"),
    [
        (toml_table("", {"framework": TOP["framework"]}).encode() + control_toml().encode(),
         "version", "the top level"),
        (catalogue_bytes(toml_table("[[controls]]", {"identifier": '"PW.7"', "title": '"t"'})),
         "evidence", "control number 1"),
        (catalogue_bytes(control_toml(evidence=(without(evidence_values(), "ssdf_place"),))),
         "ssdf_place", "evidence entry number 1 of control number 1"),
    ],
    ids=["top", "control", "evidence"],
)
def test_a_missing_key_is_refused_at_each_level(data, key, place):
    assert refusal(data) == f'The key "{key}" is missing from {place}.'


@pytest.mark.parametrize(
    ("data", "place"),
    [
        (catalogue_bytes(extra='"x"'), "the top level"),
        (catalogue_bytes(toml_table("[[controls]]", {"extra": '"x"'})), "control number 1"),
        (catalogue_bytes(control_toml(evidence=(evidence_values(extra='"x"'),))),
         "evidence entry number 1 of control number 1"),
    ],
    ids=["top", "control", "evidence"],
)
def test_an_unknown_key_is_refused_at_each_level(data, place):
    assert refusal(data) == f'The key "extra" in {place} is not one a catalogue uses.'


def test_an_unknown_key_holding_a_line_break_is_still_refused_on_one_line():
    refusal(catalogue_bytes(**{'"a\\nb"': '"x"'}))


@pytest.mark.parametrize("value", ['""', "3", "[]", "true"])
def test_an_empty_or_non_string_value_is_refused(value):
    expected = 'The value of "version" in the top level is empty or is not a string.'
    assert refusal(catalogue_bytes(version=value)) == expected
    refusal(catalogue_bytes(control_toml(title=value)))
    refusal(catalogue_bytes(control_toml(evidence=(evidence_values(statement=value),))))


@pytest.mark.parametrize("value", ['"a\\nb"', '"a\\r"', '"a\\u2028b"'])
def test_a_value_holding_a_line_break_is_refused(value):
    expected = (
        'The value of "title" in control number 1 holds a line break, '
        "and every value is printed on one line."
    )
    assert refusal(catalogue_bytes(control_toml(title=value))) == expected


@pytest.mark.parametrize("value", ['"x"', "[1]", "{}"])
def test_controls_or_evidence_that_is_not_a_list_of_tables_is_refused(value):
    controls = (toml_table("", {**TOP, "controls": value})).encode()
    evidence = catalogue_bytes(
        toml_table("[[controls]]", {"identifier": '"PW.7"', "title": '"t"', "evidence": value})
    )

    assert refusal(controls) == (
        'The value of "controls" at the top level is not a list of [[controls]] tables.'
    )
    assert refusal(evidence) == (
        'The value of "evidence" in control number 1 is not a list of '
        "[[controls.evidence]] tables."
    )


@pytest.mark.parametrize(
    "framework", ['"NIST SP 800-53"', '"nist sp 800-218"', '"NIST SP 800-218 "']
)
def test_another_framework_is_refused(framework):
    assert refusal(catalogue_bytes(framework=framework)) == (
        f"The framework is {framework}, and the only framework a catalogue may name is "
        "NIST SP 800-218."
    )


def test_no_control_is_refused():
    assert refusal(toml_table("", {**TOP, "controls": "[]"}).encode()) == "It maps no control."


def test_a_control_with_no_evidence_is_refused():
    data = catalogue_bytes(
        toml_table("[[controls]]", {"identifier": '"PW.7"', "title": '"t"', "evidence": "[]"})
    )

    assert refusal(data) == "Control number 1 names no evidence."


@pytest.mark.parametrize("identifier", ["PW.7", "PO.1.12", "PS.3", "RV.10.2"])
def test_a_well_formed_identifier_is_accepted(identifier):
    catalogue = parse_catalogue(catalogue_bytes(control_toml(identifier=f'"{identifier}"')))

    assert catalogue.controls[0].identifier == identifier


@pytest.mark.parametrize(
    "identifier", ["PW", "XX.1", "PW.", "PW.7.2.1", "pw.7", " PW.7", "PW.7a", "PW.\\u0667"]
)
def test_a_malformed_identifier_is_refused(identifier):
    message = refusal(catalogue_bytes(control_toml(identifier=f'"{identifier}"')))

    assert message.startswith('Control number 1 has the identifier "')
    assert message.endswith(
        '", which is not an SSDF practice or task identifier such as PW.7 or PW.7.2.'
    )


def test_a_duplicate_identifier_is_refused():
    data = catalogue_bytes(control_toml(), control_toml())

    assert refusal(data) == 'The identifier "PW.7.2" is given to more than one control.'


def test_an_unknown_check_is_refused():
    data = catalogue_bytes(control_toml(evidence=(evidence_values(check='"Semgrep"'),)))

    assert refusal(data) == (
        'The check "Semgrep" in evidence entry number 1 of control number 1 is not one of the '
        "four: dependency audit, osv-scanner, Semgrep CE, gitleaks."
    )


def test_a_duplicate_check_in_one_control_is_refused():
    data = catalogue_bytes(control_toml(evidence=(evidence_values(), evidence_values())))

    assert refusal(data) == 'Control number 1 names the check "gitleaks" more than once.'


def test_one_check_may_be_evidence_of_two_controls():
    data = catalogue_bytes(control_toml(), control_toml(identifier='"PW.4"'))

    assert len(parse_catalogue(data).controls) == 2
