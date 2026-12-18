"""The architecture run writes a product's threats file, stated where each file keeps the rule.

WHY THIS EXISTS
    `product-architecture` writes `<Product path>/docs/threats.md` on the run that writes `nfdr.md`
    and finds none, leaves an existing one byte for byte as it found it, and points the NFDR's
    § 2 at it (CP-2520 to CP-2535). What a real run does with the file is a model's behaviour,
    proved by a run after the merge, and no suite can hold it. What a suite can hold is where the
    NFDR template, `SKILL.md` and `rich.md` each state the rule, so a later edit cannot drop one
    unseen.

    The shared readers (`REPO`, `_text`, `_flat`, `_paragraphs`, `_section`) are imported from
    `test_product_fdr_inputs`, as `test_security_reads_the_threats_file` does. Counts read one
    physical line at a time, the way `grep -c -F` does.
"""

from __future__ import annotations

import pytest

from test_product_fdr_inputs import REPO, _flat, _paragraphs, _section, _text

SKILL_DIR = REPO / "skills" / "principal-architect" / ".claude" / "skills" / "product-architecture"
SKILL = SKILL_DIR / "SKILL.md"
RICH = SKILL_DIR / "prompts" / "rich.md"
NFDR_TEMPLATE = REPO / "core" / "templates" / "product-templates" / "nfdr_template.md"

BOTH_FILES = pytest.mark.parametrize("path", [SKILL, RICH], ids=["SKILL.md", "rich.md"])

THREATS_PATH = "docs/threats.md"
THREATS_TEMPLATE = "threats_template.md"
POINTER_LABEL = "**Threats file:**"
BYTE_FOR_BYTE = "byte for byte"
OLD_GUIDANCE_LEAD = "Name the trust boundaries first"
WEB_LIST = "not the web list"
QC_LINE = "- **QC-<n>:** <obligation> — *verified by:* <check | gate> *(traces to: …)*"
ADVISORY_LINE = (
    "- **Advisory exception record:** <path where an exception for a dependency advisory the "
    "product does not reach is kept — read by the dependency audit — with the window an entry "
    "stands under (days from the advisory's publication, by severity) and how one is renewed. "
    "With no line here, `development-security` writes `checks/deps/advisory_exceptions.toml`.>"
)
STAGE_FLAG = "--add"
STAGE_PATH = "threats.md"
OLD_SKILL_CLOSE = "authoring these two records is this skill's whole job"
OLD_RICH_OWNERSHIP = (
    "You own the decision log and the constraint set, and nothing else in the chain."
)
NO_CHANGE_SENTENCE = "A run that changes nothing builds no commit — and touches no disk."
THREATS_SECTION = "## The threats file"
RICH_SECTION_ANCHORS = (
    THREATS_PATH,
    "§ 2",
    POINTER_LABEL,
    WEB_LIST,
    "`None.`",
    "companion",
    BYTE_FOR_BYTE,
)
OLD_GUIDANCE_LIST_HEAD = "Trust boundaries, secrets handling"
DOES_NOT_COPY = "does not copy"
STAGES_NOTHING = "stages nothing"
FINISH_WALK = "## The finish walk"
RICH_CONTENT_ANCHORS = (
    "Derive both sections from the inputs",
    "not assumed",
    "injection through read content",
    "exfiltration",
    "excessive agency",
    "carries each one",
    "adds that line to § 2",
)


def _count_lines(text: str, literal: str) -> int:
    return sum(1 for line in text.splitlines() if literal in line)


def _security_section() -> str:
    """The template's § 2: from `## 2. Security` up to, not including, the first `## 3.` line."""
    lines = _text(NFDR_TEMPLATE).splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("## 2. Security"))
    end = next(i for i, line in enumerate(lines) if i > start and line.startswith("## 3."))
    return "\n".join(lines[start:end])


def test_template_security_section_points_at_the_threats_file_and_drops_the_old_guidance():
    section = _security_section()
    assert _count_lines(section, THREATS_PATH) >= 1
    assert _count_lines(section, OLD_GUIDANCE_LEAD) == 0
    assert WEB_LIST not in section


def test_template_security_section_has_one_pointer_line_naming_the_file():
    pointers = [line for line in _security_section().splitlines() if line.startswith(POINTER_LABEL)]
    assert len(pointers) == 1
    assert THREATS_PATH in pointers[0]


def test_template_security_section_keeps_its_two_obligation_lines():
    lines = _security_section().splitlines()
    assert QC_LINE in lines
    assert ADVISORY_LINE in lines


@BOTH_FILES
def test_each_file_names_the_threats_template(path):
    assert _count_lines(_text(path), THREATS_TEMPLATE) >= 1


def test_skill_names_the_threats_template_in_purpose_and_step_two():
    text = _text(SKILL)
    assert THREATS_TEMPLATE in _section(text, "## Purpose")
    assert THREATS_TEMPLATE in _section(text, "### Step 2")


def test_skill_stages_the_threats_file_in_step_three():
    text = _text(SKILL)
    assert any(STAGE_FLAG in line and STAGE_PATH in line for line in text.splitlines())
    step_three = _section(text, "### Step 3")
    assert any(STAGE_FLAG in line and STAGE_PATH in line for line in step_three.splitlines())


@BOTH_FILES
def test_each_file_states_a_found_threats_file_is_left_byte_for_byte(path):
    paragraphs = _paragraphs(_text(path))
    assert any(STAGE_PATH in p and BYTE_FOR_BYTE in p for p in paragraphs)


def test_skill_file_table_has_a_threats_row_with_its_lifecycle():
    table = _section(_text(SKILL), "## The files and the loop")
    rows = [
        line
        for line in table.splitlines()
        if line.startswith("|") and THREATS_PATH in line and BYTE_FOR_BYTE in line
    ]
    assert rows


def test_skill_close_report_names_the_threats_file():
    assert THREATS_PATH in _section(_text(SKILL), "### Step 4")


def test_rich_has_a_threats_file_section_stating_the_rule():
    section = _flat(_section(_text(RICH), THREATS_SECTION))
    for anchor in RICH_SECTION_ANCHORS:
        assert anchor in section, anchor


def test_the_two_sentences_that_excluded_the_threats_file_are_restated():
    assert OLD_SKILL_CLOSE not in _flat(_text(SKILL))
    assert OLD_RICH_OWNERSHIP not in _flat(_text(RICH))


def test_a_run_that_changes_nothing_still_touches_no_disk():
    assert NO_CHANGE_SENTENCE in _text(SKILL)


def test_template_security_guidance_drops_trust_boundaries_and_says_it_does_not_copy():
    # CP-2521: no line of § 2 asks for a boundary, and § 2 says it does not copy the file.
    section = _flat(_security_section())
    assert OLD_GUIDANCE_LIST_HEAD not in section
    assert DOES_NOT_COPY in section


def test_skill_stage_entry_stages_nothing_for_a_found_threats_file():
    # CP-2527: the entry that stages the file also says a found file is not staged.
    step_three = _paragraphs(_section(_text(SKILL), "### Step 3"))
    entries = [p for p in step_three if STAGE_FLAG in p and STAGE_PATH in p]
    assert entries
    assert any(STAGES_NOTHING in entry for entry in entries)


def test_skill_step_two_puts_the_pointer_line_in_every_nfdr_it_writes():
    # CP-2535, on the orchestrator's side.
    assert POINTER_LABEL in _flat(_section(_text(SKILL), "### Step 2"))


@pytest.mark.parametrize("anchor", RICH_CONTENT_ANCHORS)
def test_rich_threats_section_states_how_the_content_is_reached(anchor):
    # CP-2529 (agent classes, derived not assumed), CP-2530 (carried across),
    # CP-2535 (an existing NFDR gains the line).
    assert anchor in _flat(_section(_text(RICH), THREATS_SECTION))


def test_rich_finish_walk_checks_the_threats_file():
    # Design C3: the finish walk reads the new output.
    walk = _flat(_section(_text(RICH), FINISH_WALK))
    assert "threats file" in walk
    assert POINTER_LABEL in walk
