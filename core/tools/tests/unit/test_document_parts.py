"""Tests of cutting one cited part out of a Markdown document's bytes."""

from __future__ import annotations

import pytest
from kensai.domain.document_parts import headings, rule, section

DOCUMENT = (
    b"# Title\n\n## 1. One\n\nbody\n\n### Deeper\n\nmore\n\n## 2. Two\n\nlast\n"
)


def test_a_heading_cites_its_part_up_to_the_next_heading_of_its_level() -> None:
    assert section(DOCUMENT, "1. One") == b"## 1. One\n\nbody\n\n### Deeper\n\nmore\n"
    assert section(DOCUMENT, "Deeper") == b"### Deeper\n\nmore\n"


def test_a_part_ends_at_a_rule_line() -> None:
    document = b"## One\nbody\n\n---\n\nafter\n## Two\n"

    assert section(document, "One") == b"## One\nbody\n"


def test_trailing_blank_lines_are_dropped() -> None:
    assert section(b"## One\nbody\n\n   \n\n", "One") == b"## One\nbody\n"


@pytest.mark.parametrize("fence", [b"```", b"~~~"])
def test_a_heading_inside_a_fence_is_not_a_heading(fence: bytes) -> None:
    document = (
        b"## Real\n" + fence + b"\n## Fenced\n---\n- **CP-1:** fenced\n" + fence + b"\ntail\n"
    )

    assert section(document, "Fenced") is None
    assert rule(document, "CP-1") is None
    assert section(document, "Real") == document
    assert [heading.text for heading in headings(document)] == ["Real"]


def test_a_longer_fence_is_not_closed_by_a_shorter_one() -> None:
    document = b"````\n```\n## Fenced\n```\n````\n## Real\n"

    assert [heading.text for heading in headings(document)] == ["Real"]


def test_a_line_of_inline_backticks_opens_no_fence() -> None:
    document = b"``` x ``` is inline\n## Real\n"

    assert section(document, "Real") == b"## Real\n"


def test_a_level_one_heading_is_never_cited() -> None:
    assert section(DOCUMENT, "Title") is None


def test_headings_list_every_level_with_its_bounds() -> None:
    found = headings(DOCUMENT)

    assert [(heading.level, heading.text, heading.line) for heading in found] == [
        (1, "Title", 0), (2, "1. One", 2), (3, "Deeper", 6), (2, "2. Two", 10)]
    assert [heading.end for heading in found] == [13, 10, 10, 13]


def test_a_heading_matched_twice_picks_out_none() -> None:
    assert section(b"## One\na\n## One \nb\n", "One") is None


def test_an_absent_heading_picks_out_none() -> None:
    assert section(DOCUMENT, "Three") is None


def test_a_rule_cites_its_bullet_with_its_indented_lines() -> None:
    document = (
        b"- **CP-1:** The order it states:\n  1. first\n\n  2. second\n"
        b"- **CP-2:** next\n"
    )

    assert rule(document, "CP-1") == (
        b"- **CP-1:** The order it states:\n  1. first\n\n  2. second\n")


def test_an_indented_rule_ends_at_its_sibling() -> None:
    document = b"- outer\n  - **CP-1:** a\n    deeper\n  - **CP-2:** b\n"

    assert rule(document, "CP-1") == b"  - **CP-1:** a\n    deeper\n"


@pytest.mark.parametrize("identifier", ["CP-9", "CP-1"])
def test_a_rule_matched_twice_or_absent_picks_out_none(identifier: str) -> None:
    assert rule(b"- **CP-1:** a\n- **CP-1:** b\n", identifier) is None


def test_crlf_and_non_utf8_bytes_pass_through_unchanged() -> None:
    document = b"## One\r\n\xff\xfe\r\n- **CP-1:** \xff\r\n\r\n## Two\r\n"

    assert section(document, "One") == b"## One\r\n\xff\xfe\r\n- **CP-1:** \xff\r\n"
    assert rule(document, "CP-1") == b"- **CP-1:** \xff\r\n"


@pytest.mark.parametrize(
    ("before", "added"),
    [(b"## One\nbody\n", b"## Two\nnew\n"), (b"## One\nbody", b"\n\n## Two\nnew\n")],
)
def test_a_sibling_part_added_after_leaves_the_cited_part_unchanged(
    before: bytes, added: bytes
) -> None:
    assert section(before + added, "One") == _with_its_line_ended(section(before, "One"))


@pytest.mark.parametrize(
    ("before", "added"),
    [(b"- **CP-1:** a\n", b"- **CP-2:** b\n"), (b"- **CP-1:** a", b"\n\n- **CP-2:** b\n")],
)
def test_a_sibling_rule_added_after_leaves_the_cited_rule_unchanged(
    before: bytes, added: bytes
) -> None:
    assert rule(before + added, "CP-1") == _with_its_line_ended(rule(before, "CP-1"))


def _with_its_line_ended(part: bytes | None) -> bytes:
    """The part as it reads once a line follows it: the one line ending its last line gained, and
    nothing else (tl_instruction.md Task 3, "apart from that line ending")."""
    assert part is not None
    return part if part.endswith(b"\n") else part + b"\n"
