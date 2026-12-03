"""Tests for the judge in `server_test_support` of a path that names a file of `development-plan` or
`ad-hoc-plan` at a skill-folder place. The judge is a pure function over one served file's text.
"""

from __future__ import annotations

import pytest
from server_test_support import skill_folder_paths

PIN_PATH = "<CORE>/../skills/tech-lead/.claude/skills/ad-hoc-plan/templates/brief.md"


def test_a_sibling_path_after_a_backtick_passes():
    assert skill_folder_paths("Follow `../development-plan/prompts/plan.md` first.") == []


def test_a_sibling_path_at_line_start_passes():
    text = "Read\n../development-plan/references/tl_instruction_template.md\nfor the shape."

    assert skill_folder_paths(text) == []


@pytest.mark.parametrize("opener", ['"', "("])
def test_a_sibling_path_after_a_quote_or_open_parenthesis_passes(opener):
    assert skill_folder_paths(f"see {opener}../development-plan/prompts/plan.md") == []


@pytest.mark.parametrize("anchor", [":L3", ":L3-L3"])
def test_a_path_ending_in_a_line_anchor_passes(anchor):
    path = f"skills/tech-lead/.claude/skills/development-plan/SKILL.md{anchor}"

    assert skill_folder_paths(f"from `{path}`") == []


def test_a_bare_folder_name_is_not_looked_at():
    assert skill_folder_paths("ad-hoc-plan/\n    SKILL.md") == []


@pytest.mark.parametrize("after", [" ", "\t", "`", '"', "'", ")"])
def test_a_folder_name_ended_by_a_space_a_backtick_a_quote_or_a_close_is_not_looked_at(after):
    assert skill_folder_paths(f"(`skills/tech-lead/.claude/skills/ad-hoc-plan/{after} x") == []


def test_a_line_anchor_after_a_folder_and_not_a_file_name_fails():
    path = "skills/tech-lead/.claude/skills/development-plan/:L3"

    assert skill_folder_paths(f"from `{path}`") == [(1, path)]


def test_a_path_relative_to_the_skill_folder_is_not_looked_at():
    text = "`references/tl_instruction_template.md` and `prompts/plan.md`"

    assert skill_folder_paths(text) == []


def test_a_pin_path_into_a_skill_folder_fails():
    assert skill_folder_paths(f"line one\nRead `{PIN_PATH}`.") == [(2, PIN_PATH)]


def test_a_repository_path_into_a_skill_folder_fails():
    repository = "skills/tech-lead/.claude/skills/development-plan/references/x.md"
    hidden = ".claude/skills/development-plan/x.md"

    assert skill_folder_paths(f"`{repository}`\n`{hidden}`") == [(1, repository), (2, hidden)]


def test_an_absolute_or_home_anchored_path_fails():
    absolute = "/pins/one/skills/tech-lead/.claude/skills/development-plan/prompts/plan.md"
    home = "~/work/skills/ad-hoc-plan/x.md"

    assert skill_folder_paths(f"{absolute}\n{home}") == [(1, absolute), (2, home)]


def test_a_double_dot_before_the_segment_that_does_not_start_the_path_fails():
    text = "`../../development-plan/x.md`"

    assert skill_folder_paths(text) == [(1, "../../development-plan/x.md")]


def test_every_failing_occurrence_on_a_line_is_returned():
    text = f"`{PIN_PATH}` and `../development-plan/prompts/plan.md` and `a/ad-hoc-plan/y.md`"

    assert skill_folder_paths(text) == [(1, PIN_PATH), (1, "a/ad-hoc-plan/y.md")]
