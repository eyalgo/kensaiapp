"""What `product-architecture` reads, and when it halts, pinned in the text that says so.

WHY THIS EXISTS
    The architecture skill used to halt unless the SRS, the SDD and the FDR all existed, and
    the setup doctrine and four timing sentences said the foundation step's records wait for
    the SDD whatever the card's `Definition:` reads. A product whose definition stops at the
    PRD and the finish line has no SRS and no SDD, so the skill, its authoring prompt, its
    README, the setup guide and the four timing sentences now say the FDR is the one required
    input and the rest is read when present. A later edit that restores one of the old
    sentences would contradict the others without failing any command, so these tests hold the
    checkable words of each file.

    The FDR skill's own words are `test_product_fdr_inputs.py`'s, and the shared readers
    (`_text`, `_flat`, `_paragraphs`, `_section`, `_frontmatter_value`) are imported from it
    rather than copied, as `test_build_idea.py` imports from `test_chain_development.py`.
    Everything is read from committed files through that file's own `REPO`, and nothing else
    is touched. Prose rules that no short anchor can pin (which sentences CP-533 sets, who wins
    when two inputs disagree) stay with the diff review, and the frontmatter load is not pinned
    in this module.
"""

from __future__ import annotations

import json
import re

from test_product_fdr_inputs import (
    REPO,
    SETUP_GUIDE,
    _flat,
    _frontmatter_value,
    _paragraphs,
    _section,
    _text,
)

SKILL_DIR = REPO / "skills" / "principal-architect" / ".claude" / "skills" / "product-architecture"
SKILL = SKILL_DIR / "SKILL.md"
RICH = SKILL_DIR / "prompts" / "rich.md"
README = SKILL_DIR / "README.md"
EVALS = SKILL_DIR / "evals" / "evals.json"

EVAL_ASSERTION_NAME = "constraint-entries-carry-all-three-tails"

DEVELOPMENT_FLOW = REPO / "core" / "doctrine" / "flow" / "development_flow.md"
KENSAIAPP_STRUCTURE = REPO / "core" / "doctrine" / "setup" / "kensaiapp_structure.md"
MICHI_AGARI = REPO / "core" / "docs" / "michi_agari.md"
PM_LOADER = REPO / "core" / "roles" / "loaders" / "pm_global.md"

DECISIONS_DOCUMENT = "architecture_decisions.md"

INPUTS_HEADING = "## Inputs and where the files land"
FILES_HEADING = "## The files and the loop"
STEP_ONE_HEADING = "### Step 1"
STEP_THREE_HEADING = "### Step 3"
PROMPT_INPUTS_HEADING = "## Inputs you work from"
PROPOSING_HEADING = "## With no SDD, you ask the owner"
DECISIONS_HEADING = "## The decisions document"
FAITHFUL_HEADING = "## Faithful recording"
FULL_DEFINITION = "the card's `Definition:` is `full`"
BAD_ENTRY_REPORT_PHRASE = "is named in the Step 4 close report"

TEMPLATES = REPO / "core" / "templates" / "product-templates"
LOADER = REPO / "core" / "roles" / "loaders" / "principal_architect_global.md"
FILES_THAT_SAY_WHO_CONFIRMS = (
    RICH,
    SKILL,
    README,
    LOADER,
    TEMPLATES / "architecture_open_issues_template.md",
    TEMPLATES / "adr_index_template.md",
    TEMPLATES / "nfdr_template.md",
    TEMPLATES / "adr_record_template.md",
)
# The phrases the request's `git grep -nE` pattern lists, each a literal except the `.` in the
# last, which the grep reads as any one character.
OWNER_CONFIRMS_EVERY_DECISION = (
    "confirms each",
    "on your own authority",
    "you propose and the",
    "you propose, and the",
    "Each proposed decision is a choice",
    "Every entry is also a choice",
    "also a choice to confirm",
    "still a choice to confirm",
    "also a choice for the owner",
    "a choice the owner confirms",
    "proposal the owner confirms",
    "drafts the owner confirms",
    "what the owner confirmed is what you record",
)
OWNER_CONFIRMS_EVERY_DECISION_PATTERN = re.compile(
    "|".join(
        [re.escape(phrase) for phrase in OWNER_CONFIRMS_EVERY_DECISION]
        + ["You never set .Accepted. on a record you proposed"]
    )
)


# --- SKILL.md --------------------------------------------------------------------------------


def test_skill_reads_the_prd_the_finish_line_and_source_material():
    inputs = _flat(_section(_text(SKILL), INPUTS_HEADING))
    for anchor in ("PRD", "finish_line.md", "Source material"):
        assert anchor in inputs


def test_skill_keeps_the_missing_fdr_halt():
    inputs = _flat(_section(_text(SKILL), INPUTS_HEADING))
    assert "halt and report that the FDR is missing" in inputs
    assert "No other missing document halts the run." in inputs


def test_skill_states_an_absent_srs_or_sdd_does_not_halt():
    inputs = _flat(_section(_text(SKILL), INPUTS_HEADING))
    assert "The absence of either, or of both, does not halt the run." in inputs


def test_skill_turns_a_bad_source_material_entry_into_a_companion_item():
    inputs = _flat(_section(_text(SKILL), INPUTS_HEADING))
    assert "naming the entry as the card writes it" not in _text(SKILL)
    assert BAD_ENTRY_REPORT_PHRASE in inputs
    assert sum(BAD_ENTRY_REPORT_PHRASE in line for line in _text(SKILL).splitlines()) == 1
    assert "`<blank>` adds no input" in inputs
    assert "None of these halts the run." in inputs


def test_uncommitted_source_gate_names_the_srs_and_sdd_where_present():
    step_one = _section(_text(SKILL), STEP_ONE_HEADING)
    gate = next(p for p in _paragraphs(step_one) if "status --porcelain" in p)
    assert "FDR" in gate
    assert "where present" in gate
    assert "SRS" in gate and "SDD" in gate


def test_files_table_lists_the_decisions_document():
    table = _section(_text(SKILL), FILES_HEADING)
    rows = [line for line in table.splitlines() if line.startswith("|")]
    assert any(f"docs/{DECISIONS_DOCUMENT}" in row for row in rows)


def test_step_three_stages_the_decisions_document():
    stage_list = _flat(_section(_text(SKILL), STEP_THREE_HEADING))
    assert f"`--add <D>/{DECISIONS_DOCUMENT}`" in stage_list


def test_description_holds_no_colon_space_and_no_sdd_precondition():
    description = _frontmatter_value(SKILL, "description")
    assert ": " not in description
    assert "settled SRS, SDD and FDR" not in description


# --- prompts/rich.md -------------------------------------------------------------------------


def test_prompt_ranks_the_prd_and_source_material_below_the_fdr():
    inputs = _flat(_section(_text(RICH), PROMPT_INPUTS_HEADING))
    assert "PRD" in inputs
    assert "Source material" in inputs
    assert "never outranks the PRD" in inputs


def test_prompt_orders_the_inputs_with_the_new_ranks_below_the_fdr():
    inputs = _flat(_section(_text(RICH), PROMPT_INPUTS_HEADING))
    ranks = [
        "1. **The owner's authorized decisions**",
        "2. **The SDD**",
        "3. **The SRS**",
        "4. **The FDR**",
        "5. **The PRD**",
        "6. **The documents the card's `Source material:` line names**",
        "7. **The project's doctrine**",
    ]
    positions = [inputs.index(rank) for rank in ranks]
    assert positions == sorted(positions)
    assert "skipped, never waited for" in inputs
    assert "holds no rank in this list" in inputs


def test_prompt_never_renumbers_an_entry_and_never_writes_an_empty_document():
    decisions = _flat(_section(_text(RICH), DECISIONS_HEADING))
    assert "never renumbered, removed or reused" in decisions
    assert "never as an empty file" in decisions


def test_prompt_gives_each_decisions_entry_its_basis_and_status_by_kind():
    decisions = _flat(_section(_text(RICH), DECISIONS_HEADING))
    assert "Every entry is also a choice to confirm in the companion" not in decisions
    assert "You ask nothing mid-run." in decisions
    assert "**Status:**" in decisions
    for basis in (
        "the derivation or your reason",
        "the companion item it is confirmed through",
        "the owner's words and where they gave them",
    ):
        assert basis in decisions


def test_prompt_names_the_status_of_each_record_with_no_sdd():
    proposing = _flat(_section(_text(RICH), PROPOSING_HEADING))
    assert "never set `Accepted` on a record you proposed without an SDD" not in proposing
    for status in (
        "The record of a choice you decided reads `Accepted`",
        "The record of a choice you put to the owner reads `Status: Proposed`",
        "The record of a choice the owner already made reads `Accepted`",
    ):
        assert status in proposing
    assert "Only a run that folds the owner's confirming answer" in proposing


def test_prompt_sorts_a_decision_a_document_states_too():
    """With no SDD a decision one of the other documents states is sorted by the two kinds of
    choice like any other, and its record traces to that document, not recorded on its own."""
    proposing = _flat(_section(_text(RICH), PROPOSING_HEADING))
    assert "is recorded as the sections above say" not in proposing
    assert "A decision one of them states is proposed too" not in proposing
    assert "is sorted by the rule below like any other" in proposing


def test_prompt_puts_alternatives_with_no_sdd_in_the_record():
    """A record with no SDD may trace to the PRD and have no decisions-document entry, so its
    weighing cannot live in one."""
    faithful = _flat(_section(_text(RICH), FAITHFUL_HEADING))
    assert "in the decisions document entry the record traces to" not in faithful
    assert "with no SDD the weighing is yours, written in the record" in faithful


def test_prompt_names_the_decisions_document_and_its_trace_tag():
    assert f"{DECISIONS_DOCUMENT} D-" in _flat(_text(RICH))


def test_prompt_limits_the_decisions_document_to_a_product_missing_a_document():
    prompt = _flat(_text(RICH))
    assert "only for a product missing the SRS, the SDD or both" in prompt
    assert "never for one that has both" in prompt


def test_prompt_holds_a_proposed_record_until_the_owner_confirms():
    proposing = _flat(_section(_text(RICH), PROPOSING_HEADING))
    assert "Status: Proposed" in proposing
    assert "choice to confirm" in proposing


def test_prompt_puts_to_the_owner_only_the_choices_that_are_theirs():
    """With no SDD the prompt states the owner's rule of 2026-11-25 once: the two kinds of
    choice that are the owner's, the rest the architect's, an already-made choice never asked
    again, and the "If overridden" line as the test that sorts them."""
    proposing = _flat(_section(_text(RICH), PROPOSING_HEADING))
    for anchor in (
        "A technical choice is the owner's only when it does one of two things.",
        "It sets the product's shape",
        "what it runs on",
        "which outside systems it depends on",
        "Or it carries a cost, a risk or a limit the owner would feel",
        "what goes untested",
        "There is no third kind.",
        "you decide it and record it without asking",
        "the language within the house defaults",
        "whether or not this list names it",
        "You raise no companion item for it.",
        "A choice the owner already made is recorded with the owner's words",
        "never put to them again",
        "Its record cites where they gave it.",
        "the `**If overridden:**` slot",
        "would change nothing the owner would see, pay or risk, it is not the owner's question",
    ):
        assert anchor in proposing


def test_prompt_keeps_the_set_aside_paragraph_as_written():
    """The request holds the set-aside rule for a technical choice another step owns exactly as
    it read before the owner's rule of 2026-11-25 was written into the prompt."""
    set_aside = next(
        block
        for block in _paragraphs(_text(RICH))
        if block.startswith("Three kinds of item are not raised")
    )
    assert set_aside == _flat(
        "Three kinds of item are not raised on the companion as a decision for the owner: file"
        " housekeeping, such as a card path that does not resolve or a status line the file's"
        " template does not have; kensaiapp's own rules; and a technical choice another step"
        " owns. An item of any of these kinds is not the owner's to decide, so you do not put it"
        " to them as one. A question about what the product does for its user is still raised,"
        " and it goes where this file already routes it."
    )


# --- the eight files ----------------------------------------------------------------------------


def _flat_without_quote_marks(path) -> str:
    """The file's text on one line, a blockquote's `> ` line prefix dropped, so a phrase that
    wraps across lines, inside a blockquote or not, reads as one."""
    return _flat(re.sub(r"(?m)^\s*> ?", "", _text(path)))


def test_no_file_says_the_owner_confirms_every_decision():
    found = {
        str(path.relative_to(REPO)): OWNER_CONFIRMS_EVERY_DECISION_PATTERN.findall(
            _flat_without_quote_marks(path)
        )
        for path in FILES_THAT_SAY_WHO_CONFIRMS
    }
    assert {name: hits for name, hits in found.items() if hits} == {}


# --- README.md -------------------------------------------------------------------------------


def test_readme_does_not_claim_a_missing_srs_or_sdd_halts():
    readme = _flat(_text(README))
    assert "Reads all three upstream documents" not in readme
    assert "and halts naming the file when one is missing" not in readme


def test_readme_names_the_fdr_as_the_one_halt():
    assert "Only a missing FDR halts it" in _flat(_text(README))


# --- evals/evals.json ------------------------------------------------------------------------


def _assertion_texts(node) -> list[str]:
    """Every string under the assertion named `EVAL_ASSERTION_NAME`, wherever it sits."""
    found: list[str] = []
    if isinstance(node, dict):
        if node.get("name") == EVAL_ASSERTION_NAME:
            found.extend(v for v in node.values() if isinstance(v, str))
        for value in node.values():
            found.extend(_assertion_texts(value))
    elif isinstance(node, list):
        for item in node:
            found.extend(_assertion_texts(item))
    return found


def test_skill_folder_carries_no_all_three_must_line():
    holders = [
        str(path.relative_to(SKILL_DIR))
        for path in sorted(SKILL_DIR.rglob("*"))
        if path.is_file() and "All three must" in path.read_text(encoding="utf-8")
    ]
    assert holders == []


def test_eval_description_keeps_what_it_checks():
    evals = json.loads(_text(EVALS))
    description = " ".join(_assertion_texts(evals))
    assert description, "the constraint-entries-carry-all-three-tails assertion is gone"
    for anchor in ("**QC-<n>:**", "verified by:", "(traces to:", "SAME entry"):
        assert anchor in description


def _block_starting(path, lead: str) -> str:
    """The paragraph or list item of `path` that starts with `lead`, its lines joined."""
    return next(block for block in _paragraphs(_text(path)) if block.startswith(lead))


# --- setting_up_a_project.md -----------------------------------------------------------------


def test_built_on_both_halves_does_not_say_architecture_reads_all_three():
    assert "reads the SRS, the SDD and the FDR" not in _flat(_text(SETUP_GUIDE))


# --- the four timing sentences ---------------------------------------------------------------


def test_development_flow_ties_the_wait_to_a_full_definition():
    block = _block_starting(DEVELOPMENT_FLOW, "The `fdr.md`, `adr/` and `nfdr.md`")
    assert FULL_DEFINITION in block
    assert "SDD" in block


def test_kensaiapp_structure_ties_the_wait_to_a_full_definition():
    block = _block_starting(KENSAIAPP_STRUCTURE, "The foundation family")
    assert FULL_DEFINITION in block
    assert "SDD" in block
    assert "(2)" in block


def test_michi_agari_fdr_row_ties_the_wait_to_a_full_definition():
    row = next(
        line
        for line in _text(MICHI_AGARI).splitlines()
        if line.startswith("| Lock the product's behaviour")
    )
    assert FULL_DEFINITION in row
    assert "after the SDD settles" in row


def test_pm_loader_ties_the_wait_to_a_full_definition():
    block = _block_starting(PM_LOADER, "- **`<product>/docs/fdr.md`")
    assert FULL_DEFINITION in block
    assert "SDD" in block
