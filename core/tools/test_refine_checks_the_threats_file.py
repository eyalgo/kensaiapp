"""The route review states its threats file check where the skill keeps its rule.

WHY THIS EXISTS
    `shukuba-refine` checks a product's `docs/threats.md` on every run and raises one item on the
    product's NFDR companion when the file leaves a trust boundary or a threat class unstated
    (CP-2536 to CP-2552). It used to read the NFDR's own sections for them, and the security review
    stopped doing that, so the two reviews disagreed about where a product's threats are written.
    Whether a run makes the check is a model's behaviour, proved by a real run after the merge, and
    no suite can hold it. What a suite can hold is where the skill states the rule: its two method
    files each name the threats file (CP-2536), neither sends the reader back to the NFDR's sections
    (CP-2537), the section that carries the rule is listed in the skill's Purpose paragraph and
    names the three places the report records the outcome (CP-2551), and every quote of the security
    review's two lines is word for word (CP-2548). The refine report template's `security report`
    and `Deferred:` rows list the check's outcome among the places a line about the threats file
    goes (CP-2552). Without these, a later edit can put the NFDR back as the source, or reword a
    quote until the two reviews no longer say the same thing, and nothing else fails.

    The shared readers (`REPO`, `_text`, `_flat`, `_section`) are imported from
    `test_product_fdr_inputs.py`, as `test_no_plan_change_readers.py` does. The two quoted lines are
    imported from `test_security_reads_the_threats_file.py`, which pins them against
    `development-security`, so both tests share one source for them (CP-2553). Everything is read
    from committed files through that file's own `REPO`. The stem checks read one physical line at a
    time and fold its case, the way `grep -n -i -F` does, and never read the flattened text, so a
    line wrap that splits a stem fails here as it fails the grep. The four NFDR strings and the two
    reserved quote openers are read on the flattened text, so a wrap cannot hide one.
"""

from __future__ import annotations

import pytest

from test_product_fdr_inputs import REPO, _flat, _section, _text
from test_security_reads_the_threats_file import MISSING_FILE_LINE, PART_LINE

REFINE_DIR = REPO / "skills" / "pm" / ".claude" / "skills" / "shukuba-refine"
REFINE_SKILL = REFINE_DIR / "SKILL.md"
REFINE_PROMPT = REFINE_DIR / "prompts" / "rich.md"
METHOD_FILES = pytest.mark.parametrize(
    "path", [REFINE_SKILL, REFINE_PROMPT], ids=["SKILL.md", "rich.md"]
)
REPORT_TEMPLATE = (
    REPO / "core" / "templates" / "journey-templates" / "shukuba_refine_report_template.md"
)
CARRIER_ROWS = ("| security report |", "| the closing commit's `Deferred:` lines |")

PURPOSE_HEADING = "## Purpose"
STEP_THREE_HEADING = "### Step 3"
SECTION_MARK = "## "
BOUNDARY_STEM = "trust boundar"
CLASS_STEM = "threat class"
THREATS_FILE = "docs/threats.md"
REPORT_PLACES = ("## Absent", "## Considered, not moved", "## Moves")
NFDR_STRINGS = ("§ 2 *Security*", "§ 3 *Authentication", "NFDR's § 2", "NFDR names no trust")
MISSING_FILE_OPENER = "No threats file:"
PART_OPENER = "The threats file states no"
PART_NAMES = ("trust boundaries", "threat classes")


def _lines_holding(path, stem: str) -> list[int]:
    """The numbers of the lines of `path` that hold `stem`, one physical line at a time."""
    return [
        number
        for number, line in enumerate(_text(path).splitlines(), start=1)
        if stem in line.lower()
    ]


def _threat_section_heading() -> str:
    """The one `## ` heading of `rich.md` that is named for the threat classes."""
    headings = [
        line
        for line in _text(REFINE_PROMPT).splitlines()
        if line.startswith(SECTION_MARK) and CLASS_STEM in line.lower()
    ]
    assert len(headings) == 1, f"expected one section named for threat classes, found {headings}"
    return headings[0]


def _occurrences(text: str, opener: str) -> list[int]:
    """The offsets of every occurrence of `opener` in `text`, overlapping ones included."""
    offsets: list[int] = []
    at = text.find(opener)
    while at != -1:
        offsets.append(at)
        at = text.find(opener, at + 1)
    return offsets


def _part_line_forms() -> list[str]:
    """The security review's part line with `<part>` kept, and with each part written in."""
    return [PART_LINE] + [PART_LINE.replace("<part>", part) for part in PART_NAMES]


@pytest.mark.parametrize("stem", [BOUNDARY_STEM, CLASS_STEM])
@METHOD_FILES
def test_each_method_file_holds_each_stem_on_a_line_of_its_own(path, stem):
    assert _lines_holding(path, stem), f"no line of {path.name} holds {stem!r}"


@METHOD_FILES
def test_each_method_file_names_the_threats_file(path):
    assert THREATS_FILE in _text(path), f"{path.name} never names {THREATS_FILE}"


def test_step_three_states_the_read_of_the_threats_file():
    step = _section(_text(REFINE_SKILL), STEP_THREE_HEADING)
    assert THREATS_FILE in step


@pytest.mark.parametrize("string", NFDR_STRINGS)
@METHOD_FILES
def test_no_method_file_sends_the_check_to_the_nfdr_sections(path, string):
    assert string not in _flat(_text(path)), f"{path.name} still holds {string!r}"


def test_the_section_is_named_for_the_threats_file_and_not_the_nfdr():
    heading = _threat_section_heading()
    assert "threats file" in heading
    assert "threat classes" in heading
    assert "NFDR" not in heading


def test_skill_purpose_lists_the_section_that_holds_the_rule():
    name = _threat_section_heading()[len(SECTION_MARK) :]
    purpose = _flat(_section(_text(REFINE_SKILL), PURPOSE_HEADING))
    assert f"§ *{name}*" in purpose


def test_the_section_names_the_three_places_the_report_records_the_outcome():
    section = _flat(_section(_text(REFINE_PROMPT), _threat_section_heading()))
    for place in REPORT_PLACES:
        assert place in section


@METHOD_FILES
def test_every_quote_of_the_security_reviews_lines_is_word_for_word(path):
    text = _flat(_text(path))
    for at in _occurrences(text, MISSING_FILE_OPENER):
        assert text.startswith(MISSING_FILE_LINE, at), f"{path.name}: a quote at offset {at} drifts"
    forms = _part_line_forms()
    for at in _occurrences(text, PART_OPENER):
        assert any(text.startswith(form, at) for form in forms), (
            f"{path.name}: a quote at offset {at} drifts"
        )


def test_the_prompt_quotes_both_of_the_security_reviews_lines():
    text = _flat(_text(REFINE_PROMPT))
    assert MISSING_FILE_LINE in text
    assert any(form in text for form in _part_line_forms())


@pytest.mark.parametrize("row", CARRIER_ROWS, ids=["security report", "Deferred lines"])
def test_the_report_template_lists_the_threats_file_check_as_a_carrier(row):
    rows = [line for line in _text(REPORT_TEMPLATE).splitlines() if line.startswith(row)]
    assert len(rows) == 1, f"expected one {row!r} row in the template, found {len(rows)}"
    assert "threats file" in rows[0], f"the {row!r} row never names the threats file check"
