"""What `product-card` says about a card's `Language roots:` line, pinned in the text that says so.

WHY THIS EXISTS
    `product-card` claims to write `Language roots:`, so its prompt carries the rule and its
    SKILL.md must agree with it. A later edit that drops the section, or restores the sentence
    that bars an empty line, would fail no command without these tests. Each rule of the prompt's
    section is pinned by a short phrase the change spec states it in: the grammar, which documents
    are a source of a root and who wins between them, who reads the line, what the units table
    leaves unwritten, the ban on a guessed root, and what happens to each pair a card already
    carries. So is the never-guess rule that opens § *When the documents do not determine a
    field*, and where Step 3 of SKILL.md puts a missing line. That no other passage of the prompt
    contradicts the section stays with the diff review, and so do SKILL.md's Purpose paragraph and
    its table of the two files.

    Everything is read from committed files through this file's own location, as
    `test_product_fdr_inputs.py` does, with whitespace collapsed to single spaces so a wrapped
    sentence is still found.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO / "skills" / "interactive-product" / ".claude" / "skills" / "product-card"
RICH = SKILL_DIR / "prompts" / "rich.md"
SKILL = SKILL_DIR / "SKILL.md"

FIELDS_HEADING = "## The card's derived fields"
LANGUAGES_HEADING = "### `Languages:`"
ROOTS_HEADING = "### `Language roots:`"
TEST_COMMAND_HEADING = "### `Test command:`"
UNDETERMINED_HEADING = "## When the documents do not determine a field"
STEP_3_HEADING = "### Step 3 — Derive and write the two files"


def _flat(text: str) -> str:
    return " ".join(text.split())


def _section_lines(path: Path, heading: str) -> list[str]:
    """The lines under the heading, up to the next one of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = path.read_text(encoding="utf-8").splitlines()
    start = lines.index(heading)
    body: list[str] = []
    for line in lines[start + 1 :]:
        marks = len(line) - len(line.lstrip("#"))
        if 0 < marks <= level and line[marks : marks + 1] == " ":
            break
        body.append(line)
    return body


def _section(path: Path, heading: str) -> str:
    return _flat(" ".join(_section_lines(path, heading)))


def test_the_prompt_holds_one_language_roots_section_between_languages_and_test_command():
    headings = [line for line in _section_lines(RICH, FIELDS_HEADING) if line.startswith("### ")]
    assert headings.count(ROOTS_HEADING) == 1
    roots_at = headings.index(ROOTS_HEADING)
    assert headings[roots_at - 1] == LANGUAGES_HEADING
    assert headings[roots_at + 1] == TEST_COMMAND_HEADING


def test_the_language_roots_section_states_the_grammar():
    section = _section(RICH, ROOTS_HEADING)
    anchors = {
        "the pair form": "`<language>=<path>`",
        "no parent segment": "no `..` segment",
        "no leading slash": "no leading `/`",
        "dot means the product root": "`.` means the product root",
    }
    missing = [fact for fact, anchor in anchors.items() if anchor not in section]
    assert not missing, f"the Language roots section lost: {missing}"


def test_the_language_roots_section_names_the_units_table():
    assert "units table" in _section(RICH, ROOTS_HEADING)


def test_the_missing_information_paragraph_names_what_language_roots_is_derived_from():
    section = _section(RICH, UNDETERMINED_HEADING)
    assert "`Language roots:` is derived from the ADR and the SDD" in section


def test_the_skill_no_longer_calls_an_empty_language_roots_line_a_claim():
    assert "a claim the run cannot make" not in _flat(SKILL.read_text(encoding="utf-8"))


def test_the_skill_step_3_takes_a_missing_line_from_the_card_template():
    assert "<CORE>/templates/project_template.md" in _section(SKILL, STEP_3_HEADING)


def test_the_skill_step_3_leaves_the_stamped_empty_line_in_place():
    section = _section(SKILL, STEP_3_HEADING)
    assert "Every new card carries that empty line, and the run leaves it in place" in section


def test_the_skill_step_3_adds_a_missing_language_roots_line_only_for_a_stated_root():
    section = _section(SKILL, STEP_3_HEADING)
    assert "gets that line only where the present documents state a root" in section


def _missing(section: str, anchors: dict[str, str]) -> list[str]:
    return [fact for fact, anchor in anchors.items() if anchor not in section]


def test_the_language_roots_section_spells_a_pair_as_languages_does_and_gives_two_languages():
    missing = _missing(_section(RICH, ROOTS_HEADING), {
        "spelled as Languages: spells it": "spelled exactly as that line spells it",
        "a two-language example": "`Python=src/app, TypeScript=web`",
    })
    assert not missing, f"the Language roots section lost: {missing}"


def test_the_language_roots_section_names_its_two_sources_and_which_wins():
    missing = _missing(_section(RICH, ROOTS_HEADING), {
        "an ADR decision record is a source": "present ADR decision record",
        "the SDD's section 3 is a source": "the SDD's § 3",
        "the ADR record wins over the SDD": "the ADR record's folder",
        "the code on disk is no source": "neither is the product's code on disk",
    })
    assert not missing, f"the Language roots section lost: {missing}"


def test_the_language_roots_section_says_when_the_launcher_reads_the_line():
    missing = _missing(_section(RICH, ROOTS_HEADING), {
        "an SDD from before the units table": "written before the units table",
        "an empty or absent line": "empty or absent",
    })
    assert not missing, f"the Language roots section lost: {missing}"


def test_the_language_roots_section_writes_nothing_where_a_units_table_places_the_frames():
    missing = _missing(_section(RICH, ROOTS_HEADING), {
        "no value written": "write no `Language roots:` value",
        "the report names the units table": "the units table places the frames",
        "never sent to be filled by hand": "among the fields to fill by hand",
    })
    assert not missing, f"the Language roots section lost: {missing}"


def test_the_language_roots_section_writes_no_root_that_no_document_states():
    missing = _missing(_section(RICH, ROOTS_HEADING), {
        "no guessed root": "not `.`, and not a folder taken from the code on disk",
        "the report says what is missing": "what a document would have to state",
        "a card lacking the line gets none": "a card lacking the line gets none",
    })
    assert not missing, f"the Language roots section lost: {missing}"


def test_the_language_roots_section_settles_each_pair_the_card_already_carries():
    missing = _missing(_section(RICH, ROOTS_HEADING), {
        "a pair stated the same, or not stated, is kept": "kept byte for byte",
        "a pair stated differently is replaced": "replaced by the documents' root",
        "a pair for an undeclared language is kept": "kept as found",
        "and the report says the launcher refuses it": "refuses the card while that pair stands",
    })
    assert not missing, f"the Language roots section lost: {missing}"


def test_the_undetermined_section_still_opens_with_the_never_guess_rule():
    section = _section(RICH, UNDETERMINED_HEADING)
    assert section.startswith("**Leave the field as you found it, and report it.**")


def test_the_skill_step_3_puts_a_missing_language_roots_line_directly_after_languages():
    section = _section(SKILL, STEP_3_HEADING)
    assert "whose line the template places directly after `Languages:`" in section
