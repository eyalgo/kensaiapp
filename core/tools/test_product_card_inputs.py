"""What `product-card` reads, and what it does with a missing document, pinned in its own text.

WHY THIS EXISTS
    The card skill used to halt unless the SDD, `docs/adr/`, the FDR and the NFDR all existed, so
    a product whose definition stops at the PRD and the finish line never got its card. The skill
    and its authoring prompt now fill what the present documents determine, report every field they
    left, and ask for the fields a missing document left to be filled by hand. A later edit that
    restores an old sentence, or drops a halt that stays, would fail no command, so these tests
    hold the checkable words of both files.

    One more case pins that both files name the card's `Unit-tier command:` line: the prompt
    gives it a section of its own, and the skill lists it among the card fields the run writes.
    Another pins that each section saying a field is left as found names that line too, and two
    pins hold the skeleton paragraph: the claim that an early skeleton run places every frame at
    the root is gone, and its other claims stay. Three more hold the line's own rule where the
    skill and the prompt state it: each paragraph that leaves a field as found sends that line to
    the prompt's section for it, Step 3 inserts a missing line when that section gives a command and
    points at the paragraph that says why it may add none, and case 1 names what the report says in
    each of its three outcomes.

    Two more pins hold the skeleton paragraph to the launcher: it states the Behave stop before any
    refusal about `Languages:`, and it does not say a card with no SDD meets the no-skeleton-tree
    refusal.
    Two more hold Step 3's paragraph on a field the card does not carry: it does not make the
    documents' silence a reason to add no `Unit-tier command:` line, and it does not say such a
    card never gets the line.
    One more holds case 1 of the prompt's section: its two outcomes that name a derived value are
    named for case 3 or case 5.
    Five more hold what those rules state, not only what they removed: the skeleton paragraph
    states every outcome after the Behave stop for a made call and gives the all-`none` units
    table exit 0, Step 3 gives each kind of field its own add-nothing condition and keeps the
    no-command condition in its sentence on why, and case 1 puts each outcome under its own pair
    of cases.

    The shared readers (`_text`, `_flat`, `_section`, `_frontmatter`) are imported from
    `test_product_fdr_inputs.py` rather than copied. Everything is read from committed files
    through that file's own `REPO`, and nothing else is touched. Prose rules that no short anchor
    can pin (which source wins on a language, whether a sentence holds without a document) stay
    with the diff review.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from test_product_fdr_inputs import REPO, _flat, _frontmatter, _paragraphs, _section, _text

_SKILL_DIR = REPO / "skills" / "interactive-product" / ".claude" / "skills" / "product-card"
_SKILL = _SKILL_DIR / "SKILL.md"
_RICH = _SKILL_DIR / "prompts" / "rich.md"

_FILES_HEADING = "## The two files, and the two repositories"
_INPUTS_HEADING = "## Inputs and where they resolve"
_REPORT_HEADING = "### Step 5"
_PROMPT_INPUTS_HEADING = "## Inputs you work from"
_LANGUAGES_HEADING = "### `Languages:`"
_TEST_COMMAND_HEADING = "### `Test command:`"
_UNIT_TIER_HEADING = "### `Unit-tier command:`"
_BEHAVE_HEADING = "### `Behave:`"
_UNDETERMINED_HEADING = "## When the documents do not determine a field"

_SKILL_KEPT_PHRASES = (
    'seat.py" principal-pm',
    "The argument is a project name, and nothing else",
    "A placeholder or",
    "any output halts the run",
    "Two files, and no third",
    "Every inline comment on the card survives byte for byte",
    "The order is not a preference",
    "Running the skeleton is not this skill's",
)
_PROMPT_KEPT_PHRASES = (
    "Never write a Behave value the NFDR does not carry",
    "Leave the field as you found it, and report it.",
)
_PROMPT_KEPT_HEADINGS = (
    _PROMPT_INPUTS_HEADING,
    "## The card's derived fields",
    _BEHAVE_HEADING,
    _UNDETERMINED_HEADING,
)
_REQUIRE_ALL_PHRASE = "All four must exist"
_EARLY_SKELETON_PHRASE = "places every frame at the product root"
_UNIT_TIER_POINTER = "§ *`Unit-tier command:`*"
_CASE_ONE = "1. **The line already holds a value other than `none`.**"
_CASE_TWO = "2. **"
_SETTLED_SET_PHRASES = ("derived from the settled document set", "have landed")


def test_the_kept_halts_and_rules_stay():
    skill = _flat(_text(_SKILL))
    for phrase in _SKILL_KEPT_PHRASES:
        assert phrase in skill
    prompt = _flat(_text(_RICH))
    for phrase in _PROMPT_KEPT_PHRASES:
        assert phrase in prompt
    prompt_lines = _text(_RICH).splitlines()
    for heading in _PROMPT_KEPT_HEADINGS:
        assert heading in prompt_lines


def test_the_card_names_the_unit_tier_command():
    assert _UNIT_TIER_HEADING in _text(_RICH).splitlines()
    assert "Unit-tier command" in _flat(_section(_text(_SKILL), _FILES_HEADING))


@pytest.mark.parametrize(
    ("path", "heading"),
    (
        (_SKILL, "## Purpose"),
        (_SKILL, _INPUTS_HEADING),
        (_RICH, _UNDETERMINED_HEADING),
    ),
    ids=("skill-purpose", "skill-inputs", "prompt-undetermined"),
)
def test_each_section_that_leaves_a_field_names_the_unit_tier_command(path, heading):
    assert "Unit-tier command" in _flat(_section(_text(path), heading))


def _paragraph_holding(path: Path, anchor: str) -> str:
    """The first paragraph of `path` holding `anchor`; a missing anchor fails as an assertion."""
    found = [paragraph for paragraph in _paragraphs(_text(path)) if anchor in paragraph]
    assert found, f"no paragraph of {path.name} holds {anchor!r}"
    return found[0]


@pytest.mark.parametrize(
    ("path", "anchor"),
    (
        (_SKILL, "is left as it was rather than guessed"),
        (_SKILL, "A field no present document determines is left as the run found it"),
        (_RICH, "Leave the field as you found it, and report it."),
        (_RICH, "A missing document is one way a field goes undetermined"),
        (_RICH, "Do not park it in a companion open-issues file."),
    ),
    ids=("skill-purpose", "skill-inputs", "prompt-opening-rule", "prompt-fill-some",
         "prompt-companion"),
)
def test_each_leave_as_found_paragraph_sends_the_line_to_its_own_section(path, anchor):
    assert _UNIT_TIER_POINTER in _paragraph_holding(path, anchor)


def test_step_three_inserts_a_missing_line_and_points_at_why_it_may_add_none():
    paragraph = _paragraph_holding(_SKILL, "A field the card does not carry at all is added")
    assert f"for `Unit-tier command:`, when the prompt's {_UNIT_TIER_POINTER} gives a command" \
        in paragraph
    assert "insert the whole line" in paragraph
    assert "byte for byte" in paragraph
    assert "*Where the line is written*" in paragraph
    where = _paragraph_holding(_RICH, "**Where the line is written.**")
    assert "treats a card with no line as it treats one holding `none`" in where


_STEP_THREE_ANCHOR = "A field the card does not carry at all is added"


def test_step_three_gives_the_documents_condition_to_no_unit_tier_line():
    paragraph = _paragraph_holding(_SKILL, _STEP_THREE_ANCHOR)
    assert "When the present documents do not determine it, or that section gives" not in paragraph


def test_step_three_never_says_a_card_lacking_the_line_gets_none():
    paragraph = _paragraph_holding(_SKILL, _STEP_THREE_ANCHOR)
    assert "Why a card that lacks `Unit-tier command:` gets no line is stated" not in paragraph
    assert "*Where the line is written*" in paragraph


def test_step_three_gives_each_kind_of_field_its_own_add_nothing_condition():
    paragraph = _paragraph_holding(_SKILL, _STEP_THREE_ANCHOR)
    documents = "For a field other than `Unit-tier command:`, when the present documents do not"
    no_command = (
        "For `Unit-tier command:`, add no line only when the prompt's § *`Unit-tier command:`*"
        " gives no command"
    )
    assert documents in paragraph
    assert no_command in paragraph


def test_step_three_why_sentence_is_about_a_card_the_section_gives_no_command():
    paragraph = _paragraph_holding(_SKILL, _STEP_THREE_ANCHOR)
    why = paragraph[paragraph.index("Why a card that lacks `Unit-tier command:`"):]
    assert why.index("for which the prompt's section gives no command") < why.index("gets no line")


def test_case_one_keeps_the_value_and_names_each_outcome_in_the_report():
    section = _flat(_section(_text(_RICH), _UNIT_TIER_HEADING))
    case_one = section.split(_CASE_ONE, 1)[1].split(_CASE_TWO, 1)[0]
    assert "Leave it byte for byte, and never overwrite it." in case_one
    assert "give the same value" in case_one
    assert "give a different value, `none` included" in case_one
    assert "no derived value to compare it with" in case_one
    assert "case 2 or case 4" in case_one


def test_case_one_names_case_three_or_five_for_its_two_value_outcomes():
    section = _flat(_section(_text(_RICH), _UNIT_TIER_HEADING))
    case_one = section.split(_CASE_ONE, 1)[1].split(_CASE_TWO, 1)[0]
    assert "case 3 or case 5" in case_one


def test_case_one_holds_each_outcome_to_its_own_pair_of_cases():
    section = _flat(_section(_text(_RICH), _UNIT_TIER_HEADING))
    case_one = section.split(_CASE_ONE, 1)[1].split(_CASE_TWO, 1)[0]
    assert "the first of cases 2 to 5 that would apply" in case_one
    no_derived = case_one.index("case 2 or case 4")
    with_derived = case_one.index("case 3 or case 5")
    assert no_derived < case_one.index("no derived value to compare it with") < with_derived
    assert with_derived < case_one.index("give the same value")
    assert with_derived < case_one.index("give a different value, `none` included")


def test_skill_does_not_say_an_early_skeleton_run_places_every_frame_at_the_root():
    assert _EARLY_SKELETON_PHRASE not in _flat(_text(_SKILL))


_SKELETON_PARAGRAPH_ANCHOR = "**It runs before the skeleton.**"
_BEHAVE_STOP_ANCHOR = "has not made its Behave call"
_LAUNCHER_REFUSAL_ANCHORS = (
    "no 'Languages:'",
    "no skeleton tree for language",
    "not a folder",
    "carries no parts table",
    "does not declare",
)


def test_skill_states_the_behave_stop_before_any_launcher_refusal():
    paragraph = _paragraph_holding(_SKILL, _SKELETON_PARAGRAPH_ANCHOR)
    assert _BEHAVE_STOP_ANCHOR in paragraph
    stop = paragraph.index(_BEHAVE_STOP_ANCHOR)
    for refusal in _LAUNCHER_REFUSAL_ANCHORS:
        if refusal in paragraph:
            assert stop < paragraph.index(refusal), refusal


def test_skill_does_not_say_a_card_with_no_sdd_meets_the_no_skeleton_tree_refusal():
    paragraph = _paragraph_holding(_SKILL, _SKELETON_PARAGRAPH_ANCHOR)
    assert "'<blank>'\" where the product has no SDD or its SDD" not in paragraph


_MADE_CALL_ANCHOR = "Every outcome that follows is for a card whose Behave call is made"


def test_skill_states_every_later_skeleton_outcome_for_a_made_behave_call():
    paragraph = _paragraph_holding(_SKILL, _SKELETON_PARAGRAPH_ANCHOR)
    made_call = paragraph.index(_MADE_CALL_ANCHOR)
    assert paragraph.index(_BEHAVE_STOP_ANCHOR) < made_call
    for later in (*_LAUNCHER_REFUSAL_ANCHORS, "filled in by hand"):
        if later in paragraph:
            assert made_call < paragraph.index(later), later


def test_skill_excepts_the_all_none_units_table_from_the_refusals_with_exit_zero():
    paragraph = _paragraph_holding(_SKILL, _SKELETON_PARAGRAPH_ANCHOR)
    start = paragraph.index("A units table whose every unit reads `none`")
    sentence = paragraph[start:paragraph.index(". ", start)]
    assert "exits 0" in sentence
    assert "exits 1" not in sentence


def test_prompt_fills_what_the_present_documents_determine():
    undetermined = _flat(_section(_text(_RICH), _UNDETERMINED_HEADING))
    assert "missing document" in undetermined
    assert "by hand" in undetermined
    assert "the NFDR missing" in _flat(_section(_text(_RICH), _BEHAVE_HEADING))


@pytest.mark.parametrize(
    ("heading", "anchor"),
    (
        (_UNDETERMINED_HEADING, "never a reason to halt"),
        (_UNDETERMINED_HEADING, "is left for missing information when"),
        (_UNDETERMINED_HEADING, "has not failed"),
        (_TEST_COMMAND_HEADING, "A missing document states nothing"),
    ),
    ids=("no-halt", "left-for-missing-information", "not-a-failure", "never-none-for-silence"),
)
def test_prompt_states_each_missing_document_rule(heading, anchor):
    assert anchor in _flat(_section(_text(_RICH), heading))


@pytest.mark.parametrize(
    ("heading", "anchor"),
    (
        (_LANGUAGES_HEADING, "write each language the FDR names"),
        (_LANGUAGES_HEADING, "a language only the FDR names is not added"),
        (_LANGUAGES_HEADING, "the ADR record or the SDD wins"),
        (_PROMPT_INPUTS_HEADING, "an ADR record and the SDD each outrank the FDR"),
        (
            _TEST_COMMAND_HEADING,
            "where the product has no SDD, the card's languages and the ADR's module set",
        ),
    ),
    ids=("fdr-last", "fdr-adds-nothing", "adr-or-sdd-wins", "authority-order", "units-without-sdd"),
)
def test_prompt_ranks_the_sources_of_each_field(heading, anchor):
    assert anchor in _flat(_section(_text(_RICH), heading))


def test_no_line_requires_all_four_documents():
    for path in (_SKILL, _RICH):
        assert _REQUIRE_ALL_PHRASE not in _flat(_text(path))


def test_frontmatter_loads_and_names_the_skill():
    loaded = yaml.safe_load("\n".join(_frontmatter(_SKILL)))
    assert loaded["name"] == "product-card"
    description = _flat(loaded["description"])
    for phrase in (*_SETTLED_SET_PHRASES, ": "):
        assert phrase not in description


def test_inputs_are_read_where_present():
    inputs = _flat(_section(_text(_SKILL), _INPUTS_HEADING))
    assert "where present" in inputs
    assert "no decision record" in inputs


def test_report_names_missing_documents_and_fill_by_hand():
    report = _flat(_section(_text(_SKILL), _REPORT_HEADING))
    assert "not present" in report
    assert "by hand" in report


@pytest.mark.parametrize(
    ("heading", "anchor"),
    (
        ("### Step 2", "A missing document is never a reason this check halts"),
        ("### Step 2", "<the resolved path of each present one>"),
        ("### Step 2", "any output halts the run, naming the file"),
        ("### Step 3", "A field the present documents do not determine keeps the value it had"),
        (_REPORT_HEADING, "or left for missing information"),
        (_REPORT_HEADING, "A missing SDD alone adds no such line"),
        (_REPORT_HEADING, "Where the run left none"),
    ),
    ids=(
        "check-present-only",
        "status-scoped-to-present",
        "output-halts-naming-file",
        "undetermined-kept",
        "left-fields",
        "sdd-alone",
        "none-left",
    ),
)
def test_skill_states_each_missing_document_rule(heading, anchor):
    assert anchor in _flat(_section(_text(_SKILL), heading))


def test_skill_runs_no_status_command_where_no_document_is_present():
    check = _flat(_section(_text(_SKILL), "### Step 2"))
    assert "Where none of the SDD, the FDR, `docs/adr/` and the NFDR is present" in check
    assert "no `git status` command runs" in check
    assert "the check passes" in check
