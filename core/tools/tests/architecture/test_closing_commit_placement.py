"""Each piece of the closing commit's section is written in the one place the table gives it.

The form left `SKILL.md` for `prompts/closing_commit.md`, where each piece names the phases it is
handed to. `SKILL.md` keeps five pieces, because a run needs them before its first prompt or at a
halt. These tests hold that table (CP-2808), the five kept pieces (CP-2809), one copy of each
line (CP-2810), the task and pause forms that stay (CP-2819, CP-2820, CP-2826) and the README.
"""

from __future__ import annotations

import re

from kensai.domain.phase_prompts import Phase
from testing.test_closing_commit_support import (
    ALL_PHASES, BASE_SECTION, KEPT, PIECES, REPO, SKILL_DIR, SKILL_MD, SOURCE, file_text, holds,
    printed)

OUT_OF_SKILL = [key for number, key, _, kept in PIECES if kept is None]
HAND_TO = re.compile(r"<!-- hand to: ([a-z, -]+)(?:; kept in SKILL\.md: ([a-z-]+))? -->")


def test_skill_md_holds_none_of_the_lines_the_table_keeps_out():
    skill = SKILL_MD.read_text()

    for key in OUT_OF_SKILL:
        assert not holds(skill, key), key


def test_skill_md_holds_the_five_kept_pieces():
    skill = SKILL_MD.read_text()

    for name, key in KEPT.items():
        assert skill.count(f"<!-- closing text: {name} -->") == 1, name
        assert skill.count(f"<!-- end closing text: {name} -->") == 1, name
        assert key in skill, name


def test_skill_md_holds_no_base_section_line_beyond_the_five_and_those_it_held_outside():
    skill = SKILL_MD.read_text()
    kept = set(_kept_lines(skill))
    standing = set(skill.splitlines())

    leaked = [line for line in BASE_SECTION.read_text().splitlines()
              if len(line.strip()) > 12 and not line.startswith("```")
              and line in standing and line not in kept]
    assert leaked == []


def _kept_lines(skill: str) -> list[str]:
    lines = []
    for name in KEPT:
        match = re.search(
            rf"<!-- closing text: {name} -->\n(.*?)<!-- end closing text: {name} -->", skill,
            re.DOTALL)
        assert match, name
        lines += match.group(1).splitlines()
    return lines


def test_no_line_of_the_base_section_stands_more_often_across_the_skill_than_at_the_base():
    base = [line for line in BASE_SECTION.read_text().splitlines()
            if len(line.strip()) > 12 and not line.startswith("```")]
    texts = [SKILL_MD.read_text()] + [
        path.read_text() for path in sorted((SKILL_DIR / "prompts").glob("*.md"))]
    across = [line for text in texts for line in text.splitlines()]

    for line in set(base):
        assert across.count(line) <= max(base.count(line), 1), line
    assert across.count("1. The language line and the roll-call line are the saved result's where "
                        "this run took a counting result, and this run's own otherwise. An earlier "
                        "pause's language and roll-call lines never stand.") == 1


def _source_markers() -> list[tuple[set[str], str | None]]:
    return [(set(names.split(", ")), kept)
            for names, kept in HAND_TO.findall(SOURCE.read_text())]


def test_the_phases_each_piece_names_equal_the_table_and_every_piece_names_the_close():
    markers = _source_markers()
    source = SOURCE.read_text()

    for number, key, phases, kept in PIECES:
        carrying = [names for names, marked in markers if marked == kept] if kept else None
        if kept is not None:
            assert carrying == [set(phases)], (number, carrying)
            continue
        assert any(key in block and set(phases) == names
                   for names, block in _blocks(source)), (number, key)
    assert all("close" in names for names, _ in markers)
    assert set(ALL_PHASES) >= set().union(*(names for names, _ in markers))


def _blocks(source: str) -> list[tuple[set[str], str]]:
    """Each marker's phases and the text under it, up to the next marker."""
    parts = HAND_TO.split(source)
    return [(set(parts[i].split(", ")), parts[i + 2]) for i in range(1, len(parts) - 2, 3)]


def test_the_phases_the_source_names_are_exactly_the_phases_whose_prompt_holds_a_slot():
    named = set().union(*(names for names, _ in _source_markers()))
    with_slot = {phase.value for phase in Phase
                 if "<!-- closing commit text -->" in file_text(f"prompts/{phase.prompt_file}")}

    assert named == with_slot


def test_skill_md_holds_the_red_in_progress_and_gate_command_forms():
    skill = SKILL_MD.read_text()

    for form in ("`— red`", "`— in-progress`", "Gate command: <the command that run issued, "
                 "verbatim>", "### A task's commits", "### The pause commit"):
        assert form in skill, form


def test_the_pause_commit_section_gives_the_subject_and_leaves_out_the_skills_block():
    skill = SKILL_MD.read_text()
    section = skill[skill.index("### The pause commit"):]
    section = section[:section.index("\n## ")]

    assert "**Subject:** `developer: <key> — implementation paused after task <N>`" in section
    assert "Leave out the `Skills run this session:` checklist" in section
    assert "implementation complete`" in section


def test_the_pause_output_gives_how_the_commit_is_made_and_the_body_with_no_skills_block():
    out = printed("pause")

    assert holds(out, "Commit it through the shared builder")
    for key in ("Run: <name>", "Deferred: task <N> — <the blocked case>",
                "- Cases added beyond the instruction: <n>", "- Rule discrimination (task N)"):
        assert holds(out, key), key
    assert not holds(out, "Skills run this session:")


def test_readme_and_skill_md_say_the_form_comes_with_the_close():
    readme = (SKILL_DIR / "README.md").read_text()
    skill = SKILL_MD.read_text()

    assert "prompts/closing_commit.md" in readme
    assert "close" in readme.split("prompts/closing_commit.md", 1)[1][:400]
    for text in (readme, skill):
        assert not re.search(
            r"SKILL\.md[^\n]{0,40} (holds|carries) the (closing commit|form)", text)
    assert "comes with the close" in skill
    sentences = re.split(r"(?<=\.)\s|\n- ", readme)
    assert [sentence for sentence in sentences
            if "SKILL.md" in sentence and "closing" in sentence] == []


STRUCTURE_MAP = REPO / "core/doctrine/setup/kensaiapp_structure.md"
COMMAND = REPO / "core/tools/kensai/entrypoints/phase_prompt.py"


def _map_entry(path: str) -> str:
    text = STRUCTURE_MAP.read_text(encoding="utf-8")
    opening = f"\n- `{path}` — `[create]` — "
    assert text.count(opening) == 1, path
    return " ".join(text.split(opening, 1)[1].split("\n- ", 1)[0].split("\n\n", 1)[0].split())


def test_the_command_and_its_map_entry_say_the_form_comes_with_the_close():
    docstring = " ".join(COMMAND.read_text(encoding="utf-8").split('"""')[1].split())
    entry = _map_entry("core/tools/kensai/entrypoints/phase_prompt.py")

    assert "come with `close`" in docstring
    assert "come with the close" in entry and "the language lines" in entry
    for text in (docstring, entry):
        assert not re.search(r"`?SKILL\.md`?[^.]{0,40} (holds|carries) the (closing|form)", text)


def test_the_structure_map_has_an_entry_for_each_new_domain_module():
    for module in ("closing_text.py", "relabel.py"):
        assert _map_entry(f"core/tools/kensai/domain/{module}")
