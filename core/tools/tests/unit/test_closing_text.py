"""The choice of a phase's closing text, read from the marked source."""

from __future__ import annotations

import pytest

from kensai.domain import closing_text
from kensai.domain.closing_text import Kept, Text
from kensai.domain.phase_prompts import Phase

SLOT = b"<!-- closing commit text -->"


def text_of(parts):
    return b"".join(part.data for part in parts)


def test_a_phase_gets_its_parts_in_file_order():
    source = (
        b"intro\n"
        b"<!-- hand to: review, close -->\nfirst\n"
        b"<!-- hand to: build -->\nsecond\n"
        b"<!-- hand to: close -->\nthird\n"
    )
    assert text_of(closing_text.parts_for(source, Phase.CLOSE)) == b"first\nthird\n"
    assert text_of(closing_text.parts_for(source, Phase.BUILD)) == b"second\n"


def test_a_part_naming_several_phases_reaches_each():
    source = b"<!-- hand to: review, pause, close -->\nshared\n"
    for phase in (Phase.REVIEW, Phase.PAUSE, Phase.CLOSE):
        assert closing_text.parts_for(source, phase) == [Text(b"shared\n")]


def test_text_before_the_first_marker_is_never_printed():
    source = b"---\nversion: 1\n---\nan intro\n<!-- hand to: close -->\nbody\n"
    assert closing_text.parts_for(source, Phase.CLOSE) == [Text(b"body\n")]


def test_a_marker_inside_a_fence_is_dropped_and_the_fence_stays_one_block():
    source = (
        b"<!-- hand to: review, close -->\n```\n"
        b"<!-- hand to: review, close -->\none\n"
        b"<!-- hand to: close -->\ntwo\n"
        b"<!-- hand to: review, close -->\nthree\n```\n"
    )
    assert text_of(closing_text.parts_for(source, Phase.REVIEW)) == b"```\none\nthree\n```\n"


def test_blank_lines_keep_paragraphs_apart_when_a_piece_between_them_is_left_out():
    source = (
        b"<!-- hand to: review, close -->\nfirst paragraph\n\n"
        b"<!-- hand to: close -->\nmiddle\n\n"
        b"<!-- hand to: review, close -->\nlast paragraph\n"
    )
    assert text_of(closing_text.parts_for(source, Phase.REVIEW)) == (
        b"first paragraph\n\nlast paragraph\n"
    )


def test_crlf_and_bytes_that_are_not_utf8_pass_through():
    source = b"<!-- hand to: close -->\r\nline\r\n\xff\xfe raw\r\n"
    assert closing_text.parts_for(source, Phase.CLOSE) == [Text(b"line\r\n\xff\xfe raw\r\n")]


def test_a_kept_piece_part_names_the_piece():
    source = b"<!-- hand to: review, close; kept in SKILL.md: directional -->\n"
    assert closing_text.parts_for(source, Phase.REVIEW) == [Kept("directional")]
    assert closing_text.parts_for(source, Phase.CLOSE) == [Kept("directional")]
    assert closing_text.parts_for(source, Phase.BUILD) is None


def test_a_kept_piece_is_returned_by_name():
    skill = (
        b"before\n<!-- closing text: directional -->\nthe piece\n\n"
        b"<!-- end closing text: directional -->\nafter\n"
    )
    assert closing_text.kept_piece(skill, "directional") == b"the piece\n\n"


@pytest.mark.parametrize(
    ("source", "phase"),
    [
        (b"<!-- hand to: close -->\nbody\n<!-- stray comment -->\n", Phase.CLOSE),
        (b"text only\n", Phase.CLOSE),
        (b"<!-- hand to: close, nonsense -->\nbody\n", Phase.CLOSE),
        (b"<!-- hand to: close; kept in SKILL.md: directional -->\nstray text\n", Phase.CLOSE),
        (b"<!-- hand to: close -->\nbody\n", Phase.REVIEW),
        (b"<!-- hand to: close -->\nbody\n<!-- hand to: close; -->\n", Phase.CLOSE),
        (b"<!-- hand to: close -->\nbody\n<!-- hand to: close; kept in SKILL.md: -->\n",
         Phase.CLOSE),
        (b"<!-- hand to: close -->\nbody\n<!-- hand to: close; directional -->\n", Phase.CLOSE),
    ],
    ids=["comment in neither form", "no hand to line", "not a phase",
         "text under a kept line", "no part for the phase", "nothing after the semicolon",
         "no name for the kept piece", "a name with no kept words"],
)
def test_parts_for_is_none_for_an_unreadable_source(source, phase):
    assert closing_text.parts_for(source, phase) is None


@pytest.mark.parametrize(
    "skill",
    [
        b"no pair here\n",
        b"<!-- closing text: x -->\nopen\n",
        b"<!-- closing text: x -->\na\n<!-- end closing text: x -->\n"
        b"<!-- closing text: x -->\nb\n<!-- end closing text: x -->\n",
        b"<!-- end closing text: x -->\na\n<!-- closing text: x -->\n",
    ],
    ids=["missing", "unclosed", "standing twice", "closed before it opens"],
)
def test_kept_piece_is_none_when_missing_unclosed_or_standing_twice(skill):
    assert closing_text.kept_piece(skill, "x") is None


def test_filled_replaces_the_slot_line_alone():
    prompt = b"head\n" + SLOT + b"\ntail\r\n"
    assert closing_text.filled(prompt, b"TEXT\n") == b"head\nTEXT\ntail\r\n"


def test_has_slot_is_false_for_the_words_inside_a_longer_line():
    assert closing_text.has_slot(b"a\n" + SLOT + b"\nb\n") is True
    assert closing_text.has_slot(b"see " + SLOT + b" here\n") is False
