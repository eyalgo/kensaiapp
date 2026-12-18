"""Every pointer into the closing commit's section reaches text its reader has.

The section left `SKILL.md` for `prompts/closing_commit.md`, and each piece is handed to the phases
it names. A pointer that still says `SKILL.md` holds a piece it no longer holds sends a reader to
text it is not given. Each row of CP-2814 is one case: the pointer's words stand in their file,
and the place in the row's last column holds the text the pointer leads to.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from testing.test_closing_commit_support import (
    REPO, ROWS, SKILL_DIR, SKILL_MD, file_text, printed)

POINTER = re.compile(
    r"\*The closing commit\*|\*Ask the chain before the marker is committed\*|\*Exit\*"
    r"|\*\*One language block\*\*|\*\*Which `Language resolution:` line stands\*\*")
HOME = re.compile(
    r"`SKILL\.md` §[^\n|]{0,40}(?:The closing commit|Ask the chain before|\*Exit\*)")


def _place(where: str) -> str:
    return file_text("SKILL.md") if where == "SKILL.md" else printed(where)


@pytest.mark.parametrize("row", ROWS, ids=[row[0] for row in ROWS])
def test_each_pointer_row_has_its_words_and_its_text(row):
    letter, pointers, places, texts = row

    for relative, words, times in pointers:
        assert file_text(relative).count(words) == times, (letter, relative, words)
    for where in places:
        place = _place(where)
        for text in texts:
            assert text in place, (letter, where, text)
    if letter == "i":
        halt = file_text("SKILL.md")
        assert ('git -C "<instance-repo>/.worktrees/<key>" log -1 main..<key> '
                "--grep='<key> — implementation complete' --format='%H'") in halt


def test_row_m_lines_name_the_close_and_tell_no_earlier_run_to_ask_for_it():
    [row] = [row for row in ROWS if row[0] == "m"]
    skill = file_text("SKILL.md").splitlines()
    for _, words, _ in row[1]:
        lines = [line for line in skill if words in line]
        assert lines, words
        for line in lines:
            assert not re.search(
                r"phase_prompt\.py close|ask for the close|open the close", line), line


def _covered_spans(name: str, line: str) -> list[tuple[int, int]]:
    """Where the words of a row's pointer in this file stand in the line."""
    return [found.span() for _, pointers, _, _ in ROWS for relative, words, _ in pointers
            if relative == name for found in re.finditer(re.escape(words), line)]


def uncovered(files: dict[str, str]) -> list[str]:
    """Each name of the section, of a named part of it or of a bold name, that no row of its own
    file covers, and each that gives `SKILL.md` as the section's home."""
    found = []
    for name, text in files.items():
        for number, line in enumerate(text.splitlines(), start=1):
            spans = _covered_spans(name, line)
            for pointer in POINTER.finditer(line):
                if HOME.search(line) or not any(
                        start <= pointer.start() and pointer.end() <= end for start, end in spans):
                    found.append(f"{name}:{number}: {line[pointer.start():][:80]}")
    return found


def _skill_files() -> dict[str, str]:
    files = {"SKILL.md": SKILL_MD.read_text()}
    for path in sorted((SKILL_DIR / "prompts").glob("*.md")):
        if path.name != "closing_commit.md":
            files[f"prompts/{path.name}"] = path.read_text()
    return files


def test_no_pointer_into_the_section_is_left_uncovered_and_none_names_skill_md_as_its_home():
    assert uncovered(_skill_files()) == []


@pytest.mark.parametrize(
    ("name", "pointer"),
    [
        ("prompts/landing.md", "See `SKILL.md` § *The closing commit* for the form."),
        ("prompts/landing.md", "Write the note (§ *The closing commit* of this prompt)."),
        ("SKILL.md", "Its form comes with the close, as § *Exit* says."),
        ("prompts/build.md", "(§ *The closing commit* of this prompt), and § *Exit* too."),
    ],
    ids=["the old home", "a section landing is not handed", "a part SKILL.md lost",
         "beside a covered pointer"],
)
def test_a_pointer_no_row_covers_is_named(name, pointer):
    files = _skill_files()
    files[name] += f"\n{pointer}\n"

    named = uncovered(files)

    assert len(named) == 1 and named[0].startswith(f"{name}:")


# CP-2818, CP-2827: a comment outside the skill that says `SKILL.md` holds the closing commit's form
# or the note lines of its record sends a reader to text the file no longer holds.
CODE_FILES = (
    "core/tools/chain_development.py",
    "core/tools/test_chain_development.py",
    "core/tools/tests/architecture/test_language_packets.py",
)
FORM_POINTER = re.compile(r"§ \*Commit forms\*")
CLOSING_WORDS = re.compile(
    r"closing|implementation complete|Developer Review Notes|note form|Deferred")
STAYS_IN_SKILL_MD = (", the pause commit", ": its per-task and pause subjects")
TEMPLATE_IN_SKILL_MD = re.compile(r"closing commit's (?:form|template|record)[^.]{0,40}`SKILL\.md`")


def _bare(line: str) -> str:
    return line.strip().lstrip("#").strip()


def sends_to_skill_md_for_the_closing_form(files: dict[str, str]) -> list[str]:
    """Each line that points at `SKILL.md` § *Commit forms* for the closing commit, or says the
    closing commit's template is in `SKILL.md`, named as `path:line`."""
    named = []
    for name, text in files.items():
        lines = text.splitlines()
        for number, line in enumerate(lines):
            before = " ".join(_bare(other) for other in lines[max(0, number - 3):number])
            after = " ".join(_bare(other) for other in lines[number + 1:number + 3])
            window = f"{before} {_bare(line)} {after}"
            for found in FORM_POINTER.finditer(line):
                tail = line[found.end():]
                if tail.startswith(STAYS_IN_SKILL_MD):
                    continue
                context = f"{before} {_bare(line[:found.start()])} {_bare(tail)[:90]} {after[:60]}"
                if CLOSING_WORDS.search(context):
                    named.append(f"{name}:{number + 1}")
            line_start = len(before) + 1 if before else 0
            starts_here = any(
                line_start <= found.start() < line_start + len(_bare(line))
                for found in TEMPLATE_IN_SKILL_MD.finditer(window))
            if starts_here and f"{name}:{number + 1}" not in named:
                named.append(f"{name}:{number + 1}")
    return named


def _code_files() -> dict[str, str]:
    return {name: (REPO / name).read_text(encoding="utf-8") for name in CODE_FILES}


def test_no_comment_in_the_chain_or_its_test_file_names_skill_md_as_the_home_of_the_closing_form():
    assert sends_to_skill_md_for_the_closing_form(_code_files()) == []


def test_a_comment_that_sends_a_reader_to_skill_md_for_the_closing_form_is_named():
    files = _code_files()
    files["core/tools/chain_development.py"] += (
        "# The marker's body, after `development-implementation/SKILL.md` § *Commit forms*,\n"
        "# the closing commit.\n")
    files["core/tools/tests/architecture/test_language_packets.py"] += (
        "# the closing commit's template is in `SKILL.md`, and the rest in the review prompt.\n")

    already = sends_to_skill_md_for_the_closing_form(_code_files())
    added = [entry for entry in sends_to_skill_md_for_the_closing_form(files)
             if entry not in already]

    assert [entry.split(":")[0] for entry in added] == [
        "core/tools/chain_development.py", "core/tools/tests/architecture/test_language_packets.py"]


# CP-2818, CP-2827: the seal's skill names the file that holds the form.
def test_the_seals_skill_names_closing_commit_md_and_that_file_holds_the_form():
    seal = (REPO / "skills/pm/.claude/skills/tobiishi-seal/SKILL.md").read_text(encoding="utf-8")
    flat = " ".join(seal.split())

    assert (
        "`development-implementation` `prompts/closing_commit.md` § *The closing commit*" in flat)
    assert "`SKILL.md` § *Commit forms*, *The closing commit*" not in flat
    source = file_text("prompts/closing_commit.md")
    assert "**Subject:** `developer: <key> — implementation complete`" in source
    assert "Deferred: task <N> — <the blocked case> — <record>" in source


# CP-2818, CP-2827: the outcome contract's pointer names the file that holds the form.
def test_the_step_outcome_contract_names_closing_commit_md_and_that_file_holds_the_form():
    contract = (REPO / "core/doctrine/flow/step_outcome_contract.md").read_text(encoding="utf-8")
    flat = " ".join(contract.split())

    assert ("`.claude/skills/development-implementation/prompts/closing_commit.md` "
            "§ *The closing commit*") in flat
    assert (
        "development-implementation/SKILL.md` § *Commit forms*, *The closing commit*" not in flat)
    source = file_text("prompts/closing_commit.md")
    assert "**Subject:** `developer: <key> — implementation complete`" in source
    assert "Deferred: task <N> — <the blocked case> — <record>" in source


# CP-2818: no committed line outside the skill names `SKILL.md` as the home of the closing form.
# Dated records keep their words, data a test reads is no pointer, and this file spells the old
# pointer out.
NOT_STANDING = {"trail", "archive", "findings", "fixtures", "evals", "__pycache__"}
OLD_HOME = re.compile(
    r"development-implementation[`/ ]{1,3}SKILL\.md`?,? § "
    r"(?:\*Commit forms\*, )?(?:\*The closing commit\*|the closing commit|\*Exit\*"
    r"|\*Ask the chain before the marker is committed\*)")


def _standing_files() -> list[Path]:
    return [path for root in ("core", "skills") for kind in ("*.md", "*.py", "*.sh")
            for path in sorted((REPO / root).rglob(kind))
            if not NOT_STANDING & set(path.relative_to(REPO).parts)
            and path.name != "CHANGELOG.md" and not path.name.endswith("report.md")
            and path != Path(__file__).resolve()]


def names_the_old_home(text: str) -> bool:
    """Whether the text, its line wraps and comment marks undone, holds the old pointer."""
    return bool(OLD_HOME.search(" ".join(_bare(line) for line in text.splitlines())))


def test_no_standing_file_outside_the_skill_names_skill_md_as_the_closing_forms_home():
    assert [str(path.relative_to(REPO)) for path in _standing_files()
            if names_the_old_home(path.read_text(encoding="utf-8"))] == []


def test_the_old_pointer_is_seen_whether_it_wraps_or_not():
    assert names_the_old_home(
        "(`development-implementation` `SKILL.md` § *Commit forms*, *The closing commit*)")
    assert names_the_old_home(
        "# `.claude/skills/development-implementation/SKILL.md` § *Commit forms*,\n"
        "# the closing commit): the line\n")
    assert not names_the_old_home(
        "`development-implementation/SKILL.md` § *Commit forms*, the pause commit")


def test_the_plans_review_lane_names_closing_commit_md_as_the_home_of_its_record():
    plan = (REPO / "skills/tech-lead/.claude/skills/development-plan/prompts/plan.md").read_text(
        encoding="utf-8")

    assert ("The developer records a verdict per line in `Developer Review Notes` "
            "(`development-implementation` `prompts/closing_commit.md` § *The closing commit*)"
            ) in plan
    assert "- Task N review (lane c) — " in file_text("prompts/closing_commit.md")
