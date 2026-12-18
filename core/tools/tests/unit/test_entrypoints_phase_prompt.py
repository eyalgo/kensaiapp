"""What a phase prints: its prompt, with the closing commit's text put in the slot."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

from kensai.domain.phase_prompts import Phase
from kensai.entrypoints.phase_prompt import (
    Printed, Unreadable, printed_text, read_prompt_bytes)

CORE = Path("/c/core")
SKILL = "/c/skills/developer/.claude/skills/development-implementation"
PROMPTS = f"{SKILL}/prompts"
SLOT = b"<!-- closing commit text -->\n"
SOURCE = (
    b"intro\n<!-- hand to: build -->\nfor build\n"
    b"<!-- hand to: close -->\nfor close\n"
)


def reader_of(files):
    """The checked mock of the command's own reader, answering from `files`."""
    return create_autospec(read_prompt_bytes, side_effect=files.get)


def asked(reader):
    return [call.args[0] for call in reader.call_args_list]


def test_a_prompt_with_no_slot_is_printed_byte_for_byte():
    prompt = b"line one\r\nline two\n"
    reader = reader_of({f"{PROMPTS}/landing.md": prompt})
    assert printed_text(Phase.LANDING, CORE, reader) == Printed(prompt)


def test_a_prompt_with_no_slot_reads_no_other_file():
    reader = reader_of({f"{PROMPTS}/landing.md": b"text\n"})
    printed_text(Phase.LANDING, CORE, reader)
    assert asked(reader) == [f"{PROMPTS}/landing.md"]


def test_a_slot_is_filled_with_the_phases_parts_from_closing_commit_md():
    reader = reader_of({
        f"{PROMPTS}/build.md": b"before\n" + SLOT + b"after\n",
        f"{PROMPTS}/closing_commit.md": SOURCE,
    })
    assert printed_text(Phase.BUILD, CORE, reader) == Printed(b"before\nfor build\nafter\n")


def test_a_kept_piece_is_taken_from_skill_md():
    reader = reader_of({
        f"{PROMPTS}/close.md": b"a\n" + SLOT + b"b\n",
        f"{PROMPTS}/closing_commit.md": b"<!-- hand to: close; kept in SKILL.md: tree -->\n",
        f"{SKILL}/SKILL.md": (
            b"x\n<!-- closing text: tree -->\nkept\n<!-- end closing text: tree -->\n"
        ),
    })
    assert printed_text(Phase.CLOSE, CORE, reader) == Printed(b"a\nkept\nb\n")


def test_skill_md_is_not_read_when_no_chosen_part_is_kept():
    reader = reader_of({
        f"{PROMPTS}/build.md": SLOT,
        f"{PROMPTS}/closing_commit.md": SOURCE,
    })
    printed_text(Phase.BUILD, CORE, reader)
    assert f"{SKILL}/SKILL.md" not in asked(reader)


def test_an_unreadable_prompt_reports_its_path():
    assert printed_text(Phase.BUILD, CORE, reader_of({})) == Unreadable(f"{PROMPTS}/build.md")


def test_an_unreadable_closing_commit_md_reports_its_path():
    reader = reader_of({f"{PROMPTS}/build.md": SLOT})
    assert printed_text(Phase.BUILD, CORE, reader) == Unreadable(f"{PROMPTS}/closing_commit.md")


def test_a_source_that_cannot_be_read_as_marked_text_reports_closing_commit_md():
    reader = reader_of({
        f"{PROMPTS}/build.md": SLOT,
        f"{PROMPTS}/closing_commit.md": b"no markers\n",
    })
    assert printed_text(Phase.BUILD, CORE, reader) == Unreadable(f"{PROMPTS}/closing_commit.md")


def test_a_missing_kept_piece_reports_skill_md():
    reader = reader_of({
        f"{PROMPTS}/close.md": SLOT,
        f"{PROMPTS}/closing_commit.md": b"<!-- hand to: close; kept in SKILL.md: tree -->\n",
        f"{SKILL}/SKILL.md": b"no pair\n",
    })
    assert printed_text(Phase.CLOSE, CORE, reader) == Unreadable(f"{SKILL}/SKILL.md")
