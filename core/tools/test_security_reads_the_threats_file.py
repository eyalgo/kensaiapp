"""The security review reads a product's threats from its threats file, stated where the skill keeps it.

WHY THIS EXISTS
    `development-security` takes a product's trust boundaries and threat classes from
    `<Product path>/docs/threats.md`. What a real run does with the file is a model's behaviour,
    proved by a run after the merge, and no suite can hold it. What a suite can hold is where the
    skill's two files and the file's template state each rule (CP-2506 to CP-2517, CP-2519), so a
    later edit cannot drop a rule, or put the NFDR back as the threats' source, with nothing failing.

    The shared readers (`REPO`, `_text`, `_flat`, `_section`) are imported from
    `test_product_fdr_inputs`, as `test_refine_checks_the_threats_file` does. Counts and the NFDR
    checks read one physical line at a time, case folded the way `grep -i` does.
"""

from __future__ import annotations

import re

import pytest

from test_product_fdr_inputs import REPO, _flat, _section, _text

SKILL_DIR = REPO / "skills" / "senior-engineer" / ".claude" / "skills" / "development-security"
SKILL = SKILL_DIR / "SKILL.md"
RICH = SKILL_DIR / "prompts" / "rich.md"
TEMPLATE = REPO / "core" / "templates" / "product-templates" / "threats_template.md"

BOTH_FILES = pytest.mark.parametrize("path", [SKILL, RICH], ids=["SKILL.md", "rich.md"])

BOUNDARIES = "## Trust boundaries"
CLASSES = "## Threat classes"
NONE_LINE = "`None.`"
THREATS_PATH = "<Product path>/docs/threats.md"
THREATS_FILE = "threats file"
BRANCH_SENTENCE = "The threats file is read as it stands on the change's branch."
NOT_STATED_SENTENCE = (
    "A part is not stated where the file is missing, its heading is absent, its section holds "
    "nothing, or the file cannot be read as text."
)
FALLBACK_SENTENCE = (
    "A part stated as `None.`, and a part not stated, are both read off the product's artifact class."
)
NO_NFDR_SENTENCE = (
    "A product with no NFDR is read as one that names no dependency audit and no advisory window."
)
MISSING_FILE_LINE = (
    "No threats file: the product has no `docs/threats.md`, so the review read its threats off "
    "its artifact class."
)
PART_LINE = (
    "The threats file states no <part> and does not say it has none, so the review read them off "
    "the product's artifact class."
)
BEFORE_LINES = "<tool> did not run: <why>."
AFTER_LINES = "every hole and advisory left unfixed"
NFDR_THREAT = re.compile(r"nfdr.*(threat|trust boundar)|(threat|trust boundar).*nfdr")
NFDR_BANNED = ("NFDR § 2", "NFDR § 3", "the NFDR's boundaries")
NFDR_OWNS = (
    "Find the audit command the NFDR names",
    "the record the NFDR's *Advisory exception record* line names",
    "under the NFDR's window or a stated default",
)


def _count_lines(text: str, literal: str) -> int:
    return sum(1 for line in text.splitlines() if literal in line)


def _paragraph_starting(path, start: str) -> str:
    paragraphs = re.split(r"\n\s*\n", _text(path))
    found = [_flat(p) for p in paragraphs if _flat(p).startswith(start)]
    assert len(found) == 1, f"expected one paragraph of {path.name} starting {start!r}"
    return found[0]


def _report_block() -> str:
    blocks = re.findall(r"```markdown\n(.*?)```", _text(SKILL), flags=re.DOTALL)
    assert len(blocks) == 1, "expected one fenced markdown block in SKILL.md"
    return blocks[0]


def _one_row(value: str) -> str:
    rows = [line for line in _text(SKILL).splitlines() if line.startswith(f"| `{value}` |")]
    assert len(rows) == 1, f"expected one `{value}` row in SKILL.md"
    return rows[0]


def test_template_holds_each_heading_once_and_boundaries_first():
    text = _text(TEMPLATE)
    assert _count_lines(text, BOUNDARIES) == 1
    assert _count_lines(text, CLASSES) == 1
    assert text.index(BOUNDARIES) < text.index(CLASSES)


def test_template_states_the_none_form_once_for_both_sections():
    text = _text(TEMPLATE)
    assert text.count(NONE_LINE) == 1
    paragraph = next(p for p in re.split(r"\n\s*\n", text) if NONE_LINE in p).lower()
    assert "trust boundar" in paragraph and "threat class" in paragraph


@BOTH_FILES
def test_each_file_names_the_threats_file_path(path):
    assert THREATS_PATH in _text(path)


def test_skill_states_which_branch_the_file_is_read_on():
    assert BRANCH_SENTENCE in _flat(_text(SKILL))


@BOTH_FILES
def test_each_file_names_both_sections(path):
    text = _text(path)
    assert BOUNDARIES in text and CLASSES in text


def test_the_code_step_and_the_context_phase_name_both_sections():
    code = _section(_text(SKILL), "### 3.")
    context = _paragraph_starting(RICH, "1. **Context.**").split("2. **Comparison.**", 1)[0]
    for place in (code, context):
        assert BOUNDARIES in place and CLASSES in place


def test_skill_states_the_three_states_word_for_word():
    flat = _flat(_text(SKILL))
    assert NOT_STATED_SENTENCE in flat
    assert FALLBACK_SENTENCE in flat


def test_report_block_gives_both_lines_between_the_scanner_line_and_the_holes():
    left = _report_block().split("## Left for the PM", 1)[1].split("## Dependency audit", 1)[0]
    flat = _flat(left)
    for line in (MISSING_FILE_LINE, PART_LINE):
        assert flat.index(BEFORE_LINES) < flat.index(line) < flat.index(AFTER_LINES)


@BOTH_FILES
def test_each_file_holds_the_none_literal(path):
    assert NONE_LINE in _text(path)


def test_a_missing_or_unstated_file_is_not_a_stop():
    stop = _section(_text(SKILL), "## When to stop")
    paragraphs = re.split(r"\n\s*\n", stop)
    at = next(i for i, p in enumerate(paragraphs) if "**not** stops" in _flat(p))
    assert THREATS_FILE in _flat(paragraphs[at])
    assert "threat" not in " ".join(paragraphs[:at]).lower()
    assert "threat" not in _one_row("stopped").lower()


def test_the_reported_row_names_the_threats_file():
    assert THREATS_FILE in _one_row("reported")


def test_each_pm_list_names_the_threats_file():
    assert THREATS_FILE in _paragraph_starting(SKILL, "**The PM reads what is left**")
    assert THREATS_FILE in _paragraph_starting(RICH, "**What is left is the PM's.**")


@BOTH_FILES
def test_no_line_names_the_nfdr_as_where_the_threats_are_read(path):
    text = _text(path)
    for banned in NFDR_BANNED:
        assert banned not in text
    for line in text.splitlines():
        if NFDR_THREAT.search(line.lower()):
            assert THREATS_FILE in line or "docs/threats.md" in line, line


def test_a_product_with_no_nfdr_loses_only_the_audit_and_the_window():
    assert NO_NFDR_SENTENCE in _flat(_text(SKILL))


@pytest.mark.parametrize("anchor", NFDR_OWNS)
def test_the_nfdr_stays_the_source_of_what_it_still_owns(anchor):
    assert anchor in _flat(_text(SKILL))
