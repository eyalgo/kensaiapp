"""What `product-fdr` reads, and when it halts, pinned in the text that says so.

WHY THIS EXISTS
    The FDR skill used to halt unless the PRD, the SRS and the SDD all existed, and every file
    that states its inputs said "the three" or "once the SDD settles". A product whose
    definition stops at the PRD and the finish line has neither of the last two, so the skill,
    its authoring prompt, its README, the setup guide, the Principal PM loader and the agent
    description now say the PRD is the one required input and the rest is read when present.
    A later edit that restores one of the old sentences would contradict the others without
    failing any command, so these tests hold the checkable words of each file. The FDR template
    (`fdr_template.md`) and its open-issues companion (`fdr_open_issues_template.md`) state the
    same inputs, so the words they carry are held here beside the files above.

    Everything is read from committed files through this file's own location, as
    `test_project_template.py` does, and nothing else is touched. Prose rules that no short
    anchor can pin (who wins when two inputs disagree, what a trace tag may name) stay with the
    diff review, and the frontmatter load is not pinned in this module.
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO / "skills" / "principal-pm" / ".claude" / "skills" / "product-fdr"
SKILL = SKILL_DIR / "SKILL.md"
RICH = SKILL_DIR / "prompts" / "rich.md"
README = SKILL_DIR / "README.md"
AGENT = REPO / "skills" / "principal-pm" / ".claude" / "agents" / "principal-pm.md"
SETUP_GUIDE = REPO / "core" / "doctrine" / "setup" / "setting_up_a_project.md"
PM_LOADER = REPO / "core" / "roles" / "loaders" / "principal_pm_global.md"
TEMPLATES = REPO / "core" / "templates" / "product-templates"
FDR_TEMPLATE = TEMPLATES / "fdr_template.md"
COMPANION_TEMPLATE = TEMPLATES / "fdr_open_issues_template.md"

CHANGELOG_NAME = "CHANGELOG.md"
FRONTMATTER_FENCE = "---"
LIST_ITEM_STARTS = ("- ", "* ")


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _flat(text: str) -> str:
    return " ".join(text.split())


def _paragraphs(text: str) -> list[str]:
    """Each paragraph or list item of `text`, its lines joined by single spaces."""
    blocks: list[list[str]] = [[]]
    for line in text.splitlines():
        if not line.strip():
            blocks.append([])
        elif line.startswith(LIST_ITEM_STARTS):
            blocks.append([line])
        else:
            blocks[-1].append(line)
    return [_flat(" ".join(block)) for block in blocks if block]


def _section(text: str, heading: str) -> str:
    """The lines under the first heading that starts with `heading`, up to the next one of
    the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(heading))
    body: list[str] = []
    for line in lines[start + 1 :]:
        marks = len(line) - len(line.lstrip("#"))
        if line.startswith("#") and 0 < marks <= level:
            break
        body.append(line)
    return "\n".join(body)


def _frontmatter(path: Path) -> list[str]:
    lines = _text(path).splitlines()
    assert lines[0] == FRONTMATTER_FENCE
    end = lines.index(FRONTMATTER_FENCE, 1)
    return lines[1:end]


def _frontmatter_value(path: Path, key: str) -> str:
    prefix = f"{key}:"
    line = next(line for line in _frontmatter(path) if line.startswith(prefix))
    return line[len(prefix) :].strip()


# --- SKILL.md --------------------------------------------------------------------------------


def test_skill_folder_carries_no_all_three_must_exist_line():
    offenders = [
        path.relative_to(REPO).as_posix()
        for path in sorted(SKILL_DIR.rglob("*"))
        if path.is_file() and path.name != CHANGELOG_NAME
        if "All three must exist" in _text(path)
    ]
    assert offenders == []


def test_skill_states_it_reads_the_prd_the_finish_line_and_source_material():
    wanted = ("Source material", "PRD", "finish line")
    assert any(
        all(word in paragraph for word in wanted) for paragraph in _paragraphs(_text(SKILL))
    )


def test_skill_keeps_the_missing_prd_halt():
    assert "halt and report that the PRD is missing" in _flat(_text(SKILL))


def test_skill_states_an_absent_srs_or_sdd_does_not_halt():
    inputs = _flat(_section(_text(SKILL), "## Inputs and where the files land"))
    assert "The absence of either, or of both, does not halt the run." in inputs


def test_files_table_lists_the_decisions_document():
    table = _section(_text(SKILL), "## The files and the loop")
    rows = [line for line in table.splitlines() if line.startswith("|")]
    assert any("docs/fdr_decisions.md" in row for row in rows)


def test_step_three_stages_the_decisions_document_with_fdr():
    stage_list = _flat(_section(_text(SKILL), "### Step 3"))
    assert "`--add <D>/fdr.md`" in stage_list
    assert "`--add <D>/fdr_decisions.md`" in stage_list
    assert "in the same `--add` as `fdr.md`" in stage_list


def test_skill_frontmatter_carries_its_keys_and_no_sdd_precondition():
    keys = [line.split(":", 1)[0] for line in _frontmatter(SKILL) if not line.startswith(" ")]
    description = _frontmatter_value(SKILL, "description")
    assert "name" in keys and "description" in keys
    assert ": " not in description
    assert "settled PRD, SRS and SDD" not in description
    assert "once its SDD settles" not in description


# --- prompts/rich.md -------------------------------------------------------------------------


def test_prompt_states_it_reads_the_prd_the_finish_line_and_source_material():
    wanted = ("Source material", "PRD", "finish line")
    assert any(
        all(word in paragraph for word in wanted) for paragraph in _paragraphs(_text(RICH))
    )


def test_prompt_does_not_report_an_absent_srs_or_sdd():
    inputs = _flat(_section(_text(RICH), "## Inputs you work from"))
    assert "An absent SRS or SDD is not, by itself, an item in the companion." in inputs


def test_prompt_states_the_fdr_is_not_narrowed_to_a_design_without_an_sdd():
    altitude = _flat(_section(_text(RICH), "## The altitude test"))
    assert "Where there is no SDD, the FDR is not narrowed to a design." in altitude


def test_both_trace_sections_trace_every_rule_to_a_document_that_exists():
    for heading in (
        "## The why is the gate — creation provenance",
        "## Every rule cites its relation to the three sources",
    ):
        assert "the decisions document this run writes, which then exists" in _flat(
            _section(_text(RICH), heading)
        )


STATUS_LINE_LEAD = "**Read each input's status line, and read it for one thing only:"


def _status_line_paragraph() -> str:
    return next(p for p in _paragraphs(_text(RICH)) if p.startswith(STATUS_LINE_LEAD))


def test_status_line_paragraph_records_nothing_for_an_input_whose_template_has_none():
    # The passage on what is not raised calls a status line the template lacks housekeeping;
    # this paragraph must agree with it rather than record every input it reads.
    paragraph = _status_line_paragraph()
    assert "An input whose own template has no status line" in paragraph
    assert "is read as having none, and nothing is recorded as an open issue for it." in paragraph


def test_status_line_paragraph_still_records_open_questions_and_a_companion_file():
    assert (
        "Where a status line says open questions remain, or a companion open-issues file still "
        "sits beside an input, record what you found as an open issue."
    ) in _status_line_paragraph()


def test_status_line_paragraph_still_derives_best_effort_and_never_halts():
    paragraph = _status_line_paragraph()
    assert "derive best-effort from what the document holds anyway, and never halt." in paragraph
    assert "Nothing about an input's status stops the run." in paragraph


def test_prompt_no_longer_records_every_input_as_an_open_issue():
    assert "In every case: record what you found" not in _flat(_text(RICH))


def test_rich_keeps_the_two_trace_headings():
    # fdr_template.md points at both by name, so a rewrite of their bodies keeps the headings.
    headings = [line for line in _text(RICH).splitlines() if line.startswith("#")]
    assert "## The why is the gate — creation provenance" in headings
    assert "## Every rule cites its relation to the three sources" in headings


# --- README.md -------------------------------------------------------------------------------


def test_readme_does_not_claim_a_missing_input_halts_the_run():
    assert "halts rather than guessing" not in _flat(_text(README))


def test_readme_names_the_prd_as_the_one_halt():
    assert "Only a missing PRD halts it" in _flat(_text(README))


# --- setting_up_a_project.md -----------------------------------------------------------------

SDD_WAIT_LEAD = "**Why it waits for the SDD.**"
FOUNDATION_STEP_HEADING = "### The foundation step"


def _foundation_step() -> str:
    return _section(_text(SETUP_GUIDE), FOUNDATION_STEP_HEADING)


def _written_from(record_path: str) -> str:
    """The *Written from* cell of the records table row for `record_path`."""
    row = next(
        line
        for line in _foundation_step().splitlines()
        if line.startswith(f"| `{record_path}")
    )
    return [cell.strip() for cell in row.strip().strip("|").split("|")][-1]


def test_foundation_step_keeps_the_sdd_wait_lead_once():
    leads = [line for line in _foundation_step().splitlines() if line.startswith(SDD_WAIT_LEAD)]
    assert len(leads) == 1


def test_sdd_wait_paragraph_names_the_new_inputs_and_the_conversation():
    paragraph = next(p for p in _paragraphs(_foundation_step()) if p.startswith(SDD_WAIT_LEAD))
    for anchor in ("finish line", "Source material", "in conversation"):
        assert anchor in paragraph


def test_sdd_wait_paragraph_ties_the_wait_to_a_full_definition():
    paragraph = _flat(
        next(p for p in _paragraphs(_foundation_step()) if p.startswith(SDD_WAIT_LEAD))
    )
    assert "the FDR's wait for the SDD does not apply" not in paragraph
    for anchor in ("not narrowed to a design", "Definition:", "full", "decisions document"):
        assert anchor in paragraph
    assert "applies only where the card's `Definition:` is `full`" in paragraph
    assert "none of the FDR, the ADR and the NFDR waits for the SDD" in paragraph


def test_fdr_row_names_every_input():
    cell = _written_from("<product>/docs/fdr.md")
    for anchor in ("PRD", "finish line", "Source material", "SRS", "SDD"):
        assert anchor in cell


def test_adr_and_nfdr_rows_name_every_input():
    adr = _written_from("<product>/docs/adr/")
    nfdr = _written_from("<product>/docs/nfdr.md")
    for cell in (adr, nfdr):
        for anchor in ("PRD", "finish line", "Source material", "SRS", "SDD"):
            assert anchor in cell
        assert "the SRS and the SDD where present" in cell
    for anchor in ("FDR", "ADR"):
        assert anchor in nfdr


def test_setup_seed_end_is_limited_to_a_product_with_an_sdd():
    assert "on the setup seed, which ends at the SDD" not in _flat(_foundation_step())


# --- principal_pm_global.md ------------------------------------------------------------------


def test_loader_does_not_say_the_fdr_is_written_from_all_three():
    assert "the FDR is written from all three" not in _flat(_text(PM_LOADER))


# --- the Principal PM agent description ------------------------------------------------------


def test_agent_frontmatter_carries_its_keys():
    keys = [line.split(":", 1)[0] for line in _frontmatter(AGENT) if not line.startswith(" ")]
    for key in ("name", "description", "tools"):
        assert key in keys


def test_agent_description_holds_no_colon_space_and_no_unlimited_sdd_wait():
    description = _frontmatter_value(AGENT, "description")
    assert ": " not in description
    assert "once its SDD settles" not in description


# --- the two FDR templates: what an edit around the inputs must keep -------------------------

SECTION_HEADING_START = "## "
FDR_TEMPLATE_HEADINGS = [
    "## Description",
    "## Rules",
    "## Product decisions",
    "## Out of scope",
    "## Examples",
    "## FDR Review Notes",
]
COMPANION_HEADINGS = [
    "## 1. Open issues — behavioural questions with no answer yet",
    "## 2. Choices to confirm — the Principal PM drafted a best-effort answer; confirm or override",
    "## 3. Raised from downstream — an item raised against the FDR after it settled",
]
# `core/tools/reporters.py` and `core/tools/test_reporters.py` cite these lines by number.
STATUS_LINE_NUMBER = 70
STATUS_LINE_START = "**Status:** Draft | Settled | Locked"
STATUS_COMMENT_ANCHORS = ("Draft =", "Settled =", "Locked =")
RICH_HEADING_CITATION = "relation to the three sources"


def _lines(path: Path) -> list[str]:
    return _text(path).splitlines()


def _section_headings(path: Path) -> list[str]:
    return [line for line in _lines(path) if line.startswith(SECTION_HEADING_START)]


def test_fdr_template_headings_are_unchanged():
    assert _section_headings(FDR_TEMPLATE) == FDR_TEMPLATE_HEADINGS


def test_fdr_open_issues_template_headings_are_unchanged():
    assert _section_headings(COMPANION_TEMPLATE) == COMPANION_HEADINGS


def test_fdr_template_status_lines_stay_where_the_reporters_cite_them():
    lines = _lines(FDR_TEMPLATE)
    status_index = STATUS_LINE_NUMBER - 1
    assert lines[status_index].startswith(STATUS_LINE_START)
    for offset, anchor in enumerate(STATUS_COMMENT_ANCHORS, start=1):
        assert anchor in lines[status_index + offset]


def test_fdr_template_cites_the_rich_heading_on_exactly_one_line():
    cited = [line for line in _lines(FDR_TEMPLATE) if RICH_HEADING_CITATION in line]
    assert len(cited) == 1


RICH_TRACE_HEADING = "Every rule cites its relation to the three sources"


def test_fdr_template_citation_names_a_heading_rich_carries_word_for_word():
    assert f"## {RICH_TRACE_HEADING}" in _lines(RICH)
    cited = [line for line in _lines(FDR_TEMPLATE) if RICH_HEADING_CITATION in line]
    assert cited
    assert all(f"§ {RICH_TRACE_HEADING}" in line for line in cited)


# --- fdr_template.md: the inputs it names ----------------------------------------------------

INPUTS_READ_START = "**Inputs read:**"
INPUT_ENTRY_SEPARATOR = " · "
BLOCKQUOTE_MARK = ">"
OLD_WHOLE_SET_PHRASES = ("the PRD, the SRS and the SDD", "PRD / SRS / SDD")
KEPT_THREE_PHRASES = (
    "three `Status:` values",
    "Three of the six",
    RICH_HEADING_CITATION,
)
FDR_INPUT_ENTRY_NAMES = ("Source material", "SRS", "SDD", "fdr_decisions.md")
FDR_LEAD_ANCHORS = (
    "once per product",
    "finish line",
    "Source material",
    "fdr_decisions.md",
    "Principal Architect",
    "the PM",
    "Product Owner",
    "QA seat",
    "SRS § 3.1 FR-2",
    "PRD § Core Features",
    "SDD § 4",
    "*(traces to: fdr_decisions.md D-<n>)*",
)


def _first_blockquote_after(lines: list[str], start: int) -> str:
    """The first run of consecutive `>` lines after line index `start`, each with its marker
    stripped, joined by single spaces."""
    run: list[str] = []
    for line in lines[start + 1 :]:
        if line.startswith(BLOCKQUOTE_MARK):
            run.append(line[len(BLOCKQUOTE_MARK) :].strip())
        elif run:
            break
    return _flat(" ".join(run))


def _joined_without_quote_marks(path: Path) -> str:
    """The file's lines joined by single spaces, a leading `>` of a line dropped, so a phrase
    that wraps inside a blockquote reads whole."""
    return _flat(" ".join(line.removeprefix(BLOCKQUOTE_MARK) for line in _lines(path)))


def _fdr_inputs_read_entries() -> list[str]:
    lines = [line for line in _lines(FDR_TEMPLATE) if line.startswith(INPUTS_READ_START)]
    assert len(lines) == 1
    return lines[0][len(INPUTS_READ_START) :].strip().split(INPUT_ENTRY_SEPARATOR)


def _fdr_lead_blockquote() -> str:
    lines = _lines(FDR_TEMPLATE)
    inputs_read = next(i for i, line in enumerate(lines) if line.startswith(INPUTS_READ_START))
    return _first_blockquote_after(lines, inputs_read)


def test_fdr_template_names_no_three_upstream_documents():
    assert "three upstream" not in _joined_without_quote_marks(FDR_TEMPLATE)


def test_fdr_template_does_not_name_the_old_three_as_the_whole_set():
    template = _joined_without_quote_marks(FDR_TEMPLATE)
    for phrase in OLD_WHOLE_SET_PHRASES:
        assert phrase not in template


def test_every_line_with_three_in_the_fdr_template_is_a_kept_phrase():
    offenders = [
        line
        for line in _lines(FDR_TEMPLATE)
        if "three" in line.lower() and not any(phrase in line for phrase in KEPT_THREE_PHRASES)
    ]
    assert offenders == []


def test_fdr_template_inputs_read_line_lists_every_input_kind():
    entries = _fdr_inputs_read_entries()
    assert entries[0].startswith("PRD")
    assert any("finish line" in entry.lower() for entry in entries)
    for name in FDR_INPUT_ENTRY_NAMES:
        assert any(name in entry for entry in entries)


def test_fdr_template_lead_names_the_inputs_the_readers_and_the_trace_forms():
    lead = _fdr_lead_blockquote()
    for anchor in FDR_LEAD_ANCHORS:
        assert anchor in lead


# --- fdr_open_issues_template.md: the inputs it names ----------------------------------------

COMPANION_TITLE_START = "# FDR open issues"
RATIONALE_ITEM_START = "- **Rationale:**"
ITEM_START = "- **"
COMPANION_INPUT_ANCHORS = ("finish line", "Source material")


def _companion_blockquote() -> str:
    lines = _lines(COMPANION_TEMPLATE)
    title = next(i for i, line in enumerate(lines) if line.startswith(COMPANION_TITLE_START))
    return _first_blockquote_after(lines, title)


def _companion_rationale_item() -> str:
    """The `- **Rationale:**` item with the continuation lines up to the next item."""
    lines = _lines(COMPANION_TEMPLATE)
    start = next(i for i, line in enumerate(lines) if line.startswith(RATIONALE_ITEM_START))
    item = [lines[start]]
    for line in lines[start + 1 :]:
        if line.startswith(ITEM_START):
            break
        item.append(line)
    return _flat(" ".join(item))


def test_fdr_open_issues_template_does_not_name_the_old_three_as_the_whole_set():
    template = _joined_without_quote_marks(COMPANION_TEMPLATE)
    for phrase in OLD_WHOLE_SET_PHRASES:
        assert phrase not in template


def test_fdr_open_issues_blockquote_names_the_finish_line_and_source_material():
    blockquote = _companion_blockquote()
    for anchor in COMPANION_INPUT_ANCHORS:
        assert anchor in blockquote


def test_fdr_open_issues_rationale_hint_names_the_inputs_and_the_decisions_document():
    hint = _companion_rationale_item()
    for anchor in (*COMPANION_INPUT_ANCHORS, "fdr_decisions.md"):
        assert anchor in hint
