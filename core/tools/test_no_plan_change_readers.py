"""A change with no plan is read from its design, by every reader that read its plan.

WHY THIS EXISTS
    A full-lane change whose `change_design.md` reads `**Needs a plan:** no` has no
    `tl_instruction.md`; its design is read where the plan was. Two readers still took the plan
    alone: `shukuba-refine` (its corrections-owed source, in four places) and the developer's
    posture (the role loader's three lines and `development-implementation`'s description). These
    tests hold the checkable words of every edited place, so a later edit that restores a
    plan-only sentence fails here. The refine's behaviour on a no-plan unit is eval case 6, run as
    an owner-launched eval round and not in this suite.

    The shared readers (`REPO`, `_text`, `_flat`, `_section`, `_frontmatter_value`) are imported
    from `test_product_fdr_inputs.py` rather than copied. Everything is read from committed files
    through that file's own `REPO`, and nothing else is touched. Each assertion anchors on a short
    string, never on a phrase a line wrap can split.
"""

from __future__ import annotations

from test_product_fdr_inputs import (
    REPO,
    _flat,
    _frontmatter,
    _frontmatter_value,
    _section,
    _text,
)

REFINE_DIR = REPO / "skills" / "pm" / ".claude" / "skills" / "shukuba-refine"
REFINE_SKILL = REFINE_DIR / "SKILL.md"
REFINE_README = REFINE_DIR / "README.md"
REFINE_PROMPT = REFINE_DIR / "prompts" / "rich.md"
REPORT_TEMPLATE = (
    REPO / "core" / "templates" / "journey-templates" / "shukuba_refine_report_template.md"
)
DEVELOPER_LOADER = REPO / "core" / "roles" / "loaders" / "developer_global.md"
IMPLEMENTATION_SKILL = (
    REPO / "skills" / "developer" / ".claude" / "skills" / "development-implementation" / "SKILL.md"
)

INPUTS_HEADING = "## Inputs you work from"
READ_HEADING = "## Read the unit before the route"
DESCRIPTION_LIMIT = 1024

THREE_INSTRUCTIONS = ("tl_instruction.md", "change_request.md", "change_design.md")


def _line_starting(path, prefix: str) -> str:
    return next(line for line in _text(path).splitlines() if line.startswith(prefix))


def _corrections_bullet() -> str:
    """The list item of § *Read the unit before the route* whose bold lead names corrections."""
    section = _section(_text(REFINE_PROMPT), READ_HEADING)
    items: list[list[str]] = []
    for line in section.splitlines():
        if line.startswith("- "):
            items.append([line])
        elif items and line.strip() and not line.startswith("#"):
            items[-1].append(line)
    for item in items:
        lead = _flat(" ".join(item))[:80].lower()
        if "corrections owed" in lead:
            return _flat(" ".join(item))
    raise AssertionError("no bullet whose bold lead holds 'corrections owed'")


def _loader_line(prefix: str) -> str:
    return _flat(_line_starting(DEVELOPER_LOADER, prefix))


def _lens_one() -> str:
    lines = _text(DEVELOPER_LOADER).splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("1. **Scaffold coverage"))
    body = [lines[start]]
    for line in lines[start + 1 :]:
        if not line.strip():
            break
        body.append(line)
    return _flat(" ".join(body))


# --- shukuba-refine: the four places that state the source -----------------------------------


def test_refine_source_table_names_the_design_for_a_no_plan_unit():
    row = _flat(_line_starting(REFINE_SKILL, "| Corrections owed |"))
    for words in (
        "change_design.md",
        "Records this change makes false",
        "Needs a plan",
        "tl_instruction.md",
        "off branch",
    ):
        assert words in row


def test_refine_prompt_input_list_names_both_sources():
    inputs = _flat(_section(_text(REFINE_PROMPT), INPUTS_HEADING))
    for words in (
        "Records this change makes false",
        "Needs a plan",
        "Corrections owed while there",
    ):
        assert words in inputs


def test_refine_prompt_corrections_bullet_states_source_and_classes():
    bullet = _corrections_bullet()
    for words in (
        "Needs a plan",
        "edited by the unit",
        "already said",
        "owed outside this change's reach",
        "None — read",
        "tip of",
        "exact `no`",
        "falls back",
        "never discharges an entry",
    ):
        assert words in bullet


def test_refine_prompt_keeps_the_plan_reading():
    bullet = _corrections_bullet()
    assert "already says what the line asks" in bullet
    assert "are not yours" in bullet


def test_refine_description_and_readme_drop_its_plan_owed():
    skill_head = _flat(" ".join(_text(REFINE_SKILL).splitlines()[:20]))
    assert "corrections its plan owed" not in skill_head
    assert "corrections its plan owed" not in _flat(_text(REFINE_README))


# --- the report template's row ---------------------------------------------------------------


def test_report_template_row_names_both_sources_and_three_classes():
    row = _flat(_line_starting(REPORT_TEMPLATE, "| corrections owed |"))
    for words in (
        "`tl_instruction.md` § Corrections owed while there",
        "`change_design.md` § Records this change makes false"
        " — the design reads Needs a plan: no",
        "absent — ",
        "edited by the unit (",
        "already said",
        "owed outside this change's reach",
        "source looked for",
    ):
        assert words in row


# --- the developer's posture and the skill's description ---------------------------------------


def test_developer_loader_names_the_three_instructions():
    places = {
        "behaviour, always": _loader_line("- Implementation work arrives as an instruction"),
        "toolbox entry": _loader_line("- `development-implementation`"),
        "lens 1": _lens_one(),
    }
    for place, line in places.items():
        for instruction in THREE_INSTRUCTIONS:
            assert instruction in line, f"{place} omits {instruction}"


def test_developer_lens_one_walks_one_piece_with_no_tasks():
    lens = _lens_one()
    for words in (
        "### Task <N>",
        "one piece of work",
        "Developer Review Notes",
        "Topology stays binding",
    ):
        assert words in lens


def test_developer_lens_one_implements_without_presuming_tasks():
    # CP-1825: lens 1 does not presume tasks. Its implementing sentence, and not only its
    # walking one, has to hold on a change built as one piece of work.
    lens = _lens_one()
    assert "implement each task from its failing tests" not in lens
    assert "or the one piece of work" in lens


def test_developer_loader_drops_the_plan_only_wording():
    loader = _flat(_text(DEVELOPER_LOADER))
    assert "typically arrives as a" not in loader
    assert "execute a `tl_instruction.md` scaffold" not in loader


def test_implementation_description_names_the_three_instructions():
    value = _frontmatter_value(IMPLEMENTATION_SKILL, "description")
    for instruction in THREE_INSTRUCTIONS:
        assert instruction in value
    assert ": " not in value
    assert len(value) <= DESCRIPTION_LIMIT


def test_implementation_description_stays_one_line():
    # CP-1826: the value is a single frontmatter line, so the line after it opens the next key.
    lines = _frontmatter(IMPLEMENTATION_SKILL)
    at = next(i for i, line in enumerate(lines) if line.startswith("description:"))
    assert lines[at + 1].startswith("license:")
