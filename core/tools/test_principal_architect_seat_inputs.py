"""What the Principal Architect seat reads, pinned in the three files that describe the seat.

WHY THIS EXISTS
    The `product-architecture` skill requires only the FDR and reads the SRS and the SDD where the
    product has them, but the seat's global loader, this instance's overlay and its agent file said
    the SRS and the SDD were the seat's primary inputs and that the SDD reaches it settled. Those
    three files now say what the skill does. A later edit that restores one of the old sentences
    would contradict the skill without failing any command, so these tests hold the checkable
    words of each file, as `test_product_architecture_inputs.py` holds the skill's.

    The shared readers (`_text`, `_flat`, `_paragraphs`, `_section`, `_frontmatter_value`) are
    imported from `test_product_fdr_inputs.py` rather than copied. Everything is read from
    committed files through that file's own `REPO`, and nothing else is touched. Prose rules that no
    short anchor can pin (a sentence of the three files stating, with no condition, that an SRS or
    an SDD exists) stay with the diff review, and the frontmatter load is not pinned in this
    module.
"""

from __future__ import annotations

import pytest
from test_product_fdr_inputs import (
    REPO,
    _flat,
    _frontmatter_value,
    _paragraphs,
    _section,
    _text,
)

GLOBAL_LOADER = REPO / "core" / "roles" / "loaders" / "principal_architect_global.md"
OVERLAY = REPO / "system" / "loaders" / "principal_architect.md"
AGENT = REPO / "skills" / "principal-architect" / ".claude" / "agents" / "principal-architect.md"

ON_INVOCATION_HEADING = "## On invocation"
KEY_FILES_HEADING = "## Key files"
INPUTS_HEADING = "## Inputs you expect"
RESPONSIBILITIES_HEADING = "## Responsibilities"
BOUNDARIES_HEADING = "## Non-responsibilities (boundaries)"
SDD_HALF_OF_DESIGN_BOUNDARY = (
    "Design the system — that is the **CTO**'s, in the SDD, with the **CPO**'s and the "
    "**CDO**'s calls folded in, where the product has an SDD."
)

GLOBAL_HEADINGS = [
    "# Principal Architect role loader",
    "## The lens — what you ask of everything you read",
    "## What you own",
    "## Inputs you expect",
    "## Responsibilities",
    "## Non-responsibilities (boundaries)",
    "## Who you are most easily confused with — the delivery-tier Architect",
    "## Three seams — the CTO, the Principal PM, and the delivery tier",
    "## Output: the decision log and the constraint set",
    "## Skills toolbox (reminder)",
    "## Hand-off triggers",
]

OVERLAY_HEADINGS = [
    "# Principal Architect loader — kensaiapp overlay",
    "## On invocation",
    "## Key files",
    "## The domain",
    "## Project-specific rules / overrides",
]

# The overlay is this instance's own file under `system/`, which a copy of `core/` and `skills/`
# carries without; there the overlay's tests have nothing to read. The guard keys on the folder,
# not the file, so a deleted overlay in an instance still fails.
NEEDS_SYSTEM = pytest.mark.skipif(
    not (REPO / "system").is_dir(),
    reason="this clone carries no system/, so there is no instance overlay to check",
)

# A YAML plain scalar may not open with one of these (a backtick is among them).
YAML_INDICATORS = "-?:,[]{}#&*!|>'\"%@`"
KEPT_TOOLS = ["Read", "Grep", "Glob", "Write", "Bash", "Skill", "WebSearch", "WebFetch"]


def _heading_lines(path) -> list[str]:
    return [line for line in _text(path).splitlines() if line.startswith("#")]


def _responsibility(number: int) -> str:
    """One numbered item of the flattened `## Responsibilities` section: from its lead to the
    next item's lead (`_paragraphs` splits only on `- ` and `* ` items, so the numbered
    responsibilities come back as one block)."""
    section = _flat(_section(_text(GLOBAL_LOADER), RESPONSIBILITIES_HEADING))
    start = section.index(f"{number}. **")
    return section[start : section.index(f"{number + 1}. **", start)]


def _item(text: str, lead: str) -> str:
    """The list item of `text` that starts with `- {lead}`."""
    return next(block for block in _paragraphs(text) if block.startswith(f"- {lead}"))


def _boundary(lead: str) -> str:
    """The boundary line of `## Non-responsibilities (boundaries)` that starts with `lead`."""
    section = _section(_text(GLOBAL_LOADER), BOUNDARIES_HEADING)
    return next(block for block in _paragraphs(section) if block.startswith(f"- {lead}"))


# --- principal_architect_global.md -----------------------------------------------------------


def test_global_inputs_list_requires_only_the_fdr():
    inputs = _flat(_section(_text(GLOBAL_LOADER), INPUTS_HEADING))
    for anchor in ("FDR", "required", "SRS", "SDD", "where present"):
        assert anchor in inputs
    assert "your primary inputs" not in inputs
    assert "reaches you settled" not in inputs


def test_global_inputs_list_puts_required_on_the_fdr_and_where_present_on_srs_and_sdd():
    section = _section(_text(GLOBAL_LOADER), INPUTS_HEADING)
    fdr = _item(section, "**The FDR**")
    for anchor in ("**required**", "the one missing document that stops you"):
        assert anchor in fdr
    srs_and_sdd = _item(section, "**The SRS**")
    for anchor in ("**the SDD**", "**where present**", "neither required", "does not stop you"):
        assert anchor in srs_and_sdd


def test_global_inputs_list_reads_the_prd_the_finish_line_and_source_material():
    inputs = _flat(_section(_text(GLOBAL_LOADER), INPUTS_HEADING))
    for anchor in ("PRD", "finish line", "Source material"):
        assert anchor in inputs


def test_global_inputs_list_keeps_its_trail_existing_records_and_unsettled_items():
    inputs = _flat(_section(_text(GLOBAL_LOADER), INPUTS_HEADING))
    for anchor in ("docs/trail/", "an existing log and constraint set", "unsettled_inputs.md"):
        assert anchor in inputs


def test_find_the_decisions_states_both_cases():
    item = _responsibility(1)
    for anchor in (
        "shape-and-alternatives",
        "reconstructed",
        "no SDD",
        "put to the owner only the choices that are theirs",
        "decisions document",
        "traces to",
    ):
        assert anchor in item


def test_design_the_system_boundary_holds_without_an_sdd():
    line = _boundary("Design the system")
    for anchor in (
        "CTO",
        "no SDD",
        SDD_HALF_OF_DESIGN_BOUNDARY,
        "you decide how the product is built inside",
    ):
        assert anchor in line
    assert "on your own authority" not in line


def test_invent_a_requirement_boundary_keeps_the_finding_in_both_cases():
    line = _boundary("Invent a requirement")
    for anchor in (
        "finding",
        "CTO",
        "SRS",
        "decisions document",
        "open choice",
        "owner's confirmation",
        "expertise",
    ):
        assert anchor in line
    assert "A quality floor originates in the SRS;" not in line


def test_global_drops_the_unconditional_settled_sentences():
    text = _flat(_text(GLOBAL_LOADER))
    for old in (
        "hands you a settled design",
        "the design reaches you settled",
        "from the settled definition set",
    ):
        assert old not in text


def test_opening_and_fidelity_lens_hold_without_an_sdd():
    paragraphs = _paragraphs(_text(GLOBAL_LOADER))
    opening = next(
        block for block in paragraphs if block.startswith("You are the Principal Architect")
    )
    assert "you put to the owner only the choices that are theirs" in opening
    fidelity = next(block for block in paragraphs if block.startswith("- **Fidelity.**"))
    for anchor in ("no SDD", "a choice the owner made is recorded in their words"):
        assert anchor in fidelity


def test_module_set_and_cto_seam_hold_without_an_sdd():
    seam = next(
        block
        for block in _paragraphs(_text(GLOBAL_LOADER))
        if block.startswith("**The CTO — decide versus record.**")
    )
    assert "no SDD" in _responsibility(4)
    assert "no SDD" in seam


def test_global_keeps_its_headings_rules_and_other_boundaries():
    assert _heading_lines(GLOBAL_LOADER) == GLOBAL_HEADINGS
    text = _flat(_text(GLOBAL_LOADER))
    for kept in (
        "**An accepted record you edit is a record you have destroyed.**",
        "**Append-only**",
        "**Revised in place under provenance**",
        "**Trace every constraint** to the requirement, condition, record or product decision"
        " it realizes.",
        "- Set the instance's **Michi** — that is the owner's (you serve it).",
        "- Design a change — that is the delivery-tier **Architect**'s, inside the change"
        " pipeline.",
        "- Write behaviour — that is the **Principal PM**'s, in the FDR.",
        "- Ratify. **Locked** is the owner's stamp, as it is for every document in the chain.",
        "- Schedule or route — slices are the SDD's, seeds and route order the **Principal PM**'s,"
        " stations the **PM**'s.",
    ):
        assert kept in text


# --- system/loaders/principal_architect.md ---------------------------------------------------


@NEEDS_SYSTEM
def test_overlay_live_state_names_the_inputs_that_exist():
    invocation = _flat(_section(_text(OVERLAY), ON_INVOCATION_HEADING))
    for anchor in (
        "FDR",
        "required",
        "where present",
        "PRD",
        "finish line",
        "Source material",
        "deliberately",
        "ask which project",
    ):
        assert anchor in invocation
    assert "FDR, which is required" in invocation
    assert "live state is the settled SDD" not in invocation


@NEEDS_SYSTEM
def test_overlay_key_files_list_the_inputs_that_exist():
    key_files = _flat(_section(_text(OVERLAY), KEY_FILES_HEADING))
    for anchor in (
        "SDD.md",
        "SRS.md",
        "where present",
        "fdr.md",
        "required",
        "finish_line.md",
        "Source material",
        "project.md",
        "docs/adr/",
        "docs/nfdr.md",
    ):
        assert anchor in key_files
    assert "your primary inputs" not in key_files


@NEEDS_SYSTEM
def test_overlay_key_files_put_required_on_the_fdr_and_where_present_on_srs_and_sdd():
    section = _section(_text(OVERLAY), KEY_FILES_HEADING)
    fdr = _item(section, "`<product>/docs/fdr.md`")
    assert "required" in fdr
    assert "where present" not in fdr
    srs_and_sdd = _item(section, "`<product>/docs/SDD.md`")
    for anchor in ("SRS.md", "where present", "neither required"):
        assert anchor in srs_and_sdd


@NEEDS_SYSTEM
def test_overlay_keeps_its_headings():
    """The domain heading is read up to its name only: what follows it is the instance's own
    statement of its domain, which a release's neutral overlay leaves undeclared."""
    headings = [
        "## The domain" if line.startswith("## The domain") else line
        for line in _heading_lines(OVERLAY)
    ]
    assert headings == OVERLAY_HEADINGS


# --- skills/principal-architect/.claude/agents/principal-architect.md ------------------------


def test_agent_description_works_from_what_exists():
    description = _frontmatter_value(AGENT, "description")
    for anchor in (
        "FDR",
        "SRS",
        "SDD",
        "where present",
        "append-only",
        "constraint",
        "CTO",
        "delivery-tier Architect",
    ):
        assert anchor in description
    assert "downstream of the settled SDD" not in description
    assert "decides the architecture where this seat records it" not in description
    assert ": " not in description


def test_agent_description_is_a_plain_yaml_scalar():
    description = _frontmatter_value(AGENT, "description")
    assert " #" not in description
    assert description[0] not in YAML_INDICATORS


def test_agent_keeps_its_tools_and_read_first_block():
    tools = _frontmatter_value(AGENT, "tools").split(", ")
    assert len(tools) == 9
    assert tools[:8] == KEPT_TOOLS
    assert tools[8].startswith("mcp__")
    body = _text(AGENT)
    for read_first in (
        "principal_architect_global.md",
        "system/loaders/principal_architect.md",
        "CROSS_ROLE.md",
    ):
        assert read_first in body
