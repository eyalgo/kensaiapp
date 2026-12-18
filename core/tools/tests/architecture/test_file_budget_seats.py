"""Each seat of the pipeline states its rule on file size, and the tests read the committed files.

WHY THIS EXISTS
    The seats are model runs, and what a seat does about an over-budget file shows in the skill,
    prompt and doctrine files it reads. A rule that exists only in one of them can be deleted with
    every suite green, so each rule is pinned here against the file that states it.

    The assertions are derived from `change_spec.md` (CP-2290 to CP-2302) of change
    2026-12-08_the-design-splits-each-part-into-files-under-a-size-budget, never from the prose
    they read. They read committed files under `core/` and `skills/` only, because a satellite runs
    those without this instance's projects.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
FLOW = REPO / "core/doctrine/flow/development_flow.md"
DESIGN_SKILL = REPO / "skills/architect/.claude/skills/development-design"

FLOW_HEADING = (
    "## Every file a change touches ends within its budget or smaller than at the change's base"
)
PLACEMENT_HEADING = "## Code goes where the parts table puts it"
NEXT_HEADING = "## Where it's going"


def _squash(text: str) -> str:
    """A text with every run of whitespace collapsed, so a wrapped sentence still matches."""
    return re.sub(r"\s+", " ", text)


def _flow_section() -> str:
    text = FLOW.read_text(encoding="utf-8")
    assert FLOW_HEADING in text, f"development_flow.md states no `{FLOW_HEADING}`"
    return _squash(text.split(FLOW_HEADING, 1)[1].split("\n## ", 1)[0])


def test_the_flow_doctrine_has_the_budget_section_after_the_placement_section():
    text = FLOW.read_text(encoding="utf-8")

    assert FLOW_HEADING in text
    assert text.index(PLACEMENT_HEADING) < text.index(FLOW_HEADING) < text.index(NEXT_HEADING)


SEAT_SKILLS = (
    "development-design",
    "development-plan",
    "development-implementation",
    "development-code-integrity",
)


def test_the_section_states_each_seats_rule():
    section = _flow_section()

    for skill in SEAT_SKILLS:
        assert f"`{skill}`" in section, f"the section names no {skill} rule"
    assert "every production file and every test file the change creates or touches" in section
    assert "names its shrink before the work" in section
    assert (
        "no task touches a production file or a test file over its budget unless an earlier task "
        "shrinks it" in section
    )
    assert "may split files in any registered language" in section
    assert (
        "shrinks every touched production file and every touched test file that ends the "
        "developer's work over its budget and no smaller than at the change's base"
        in section
    )


def test_the_section_states_each_seats_record_of_a_split_and_code_integritys_proof():
    # CP-2302 puts each seat's whole rule in the doctrine it reads: the plan's logged split
    # (CP-2295), the implementation's logged split (CP-2296), and code integrity's commit, test
    # runs and report entry (CP-2298, CP-2299), not only the split itself (CP-2297).
    section = _flow_section()

    assert "logs the addition in `## TL Review Notes`" in section
    assert "logs each split in its Developer Review Notes" in section
    assert "a function longer than the file budget is split with it" in section
    assert "in a commit of its own" in section
    assert "The tests that reach the moved code run before and after" in section
    assert "the card's whole `Test command:` runs in their place" in section
    assert "The report's split entry records each split" in section
    assert "reads **none** when no touched file needed one" in section


def test_the_section_says_a_file_is_split_only_when_a_change_touches_it_and_two_things_fail_for_size():
    section = _flow_section()

    assert "A file is split only when a change touches it" in section
    assert "Two things fail for size." in section
    assert "The `code-quality` step (Stage 7q) judges by the same rule" in section
    assert "`\"size_budget\": \"fail\"`" in section
    assert "every file over its budget where the setting is `\"report\"`" in section
    assert "gates nothing" not in section
    assert "A file of no registered language has no budget" in section


def test_the_section_cites_the_floor_and_the_guides_section_rather_than_restating_them():
    section = _flow_section()

    assert "`developer_standards.md`" in section
    assert "File and function budget" in section
    assert "400" not in section, "the numbers live in each guide's section, not here"


# --- the design skill takes the skill-and-prompt shape (CP-2290, CP-2291) -------------------------

DESIGN_SKILL_FILE = DESIGN_SKILL / "SKILL.md"
DESIGN_PROMPT = DESIGN_SKILL / "prompts/design.md"

# The step headings today's `SKILL.md` carries, in order; Steps 1 to 7 move to the prompt.
STEP_HEADINGS = (
    "### Step 1 — Read and understand",
    "### Step 2 — Blast-radius analysis",
    "### Step 3 — Sub-job decomposition",
    "### Step 4 — Code strategy",
    "### Step 5 — Test additions",
    "### Step 6 — Write change_design.md",
    "### Step 7 — Cold-read pass",
)

TEMPLATE_HEADINGS = {
    "change_design_template.md": (
        "# Change Design — <title>",
        "## 1. Change Summary",
        "## 2. Blast Radius",
        "## 3. Sub-jobs",
        "### Sub-job A — `<module>`",
        "### Sub-job B — `<module>`",
        "## 4. Code Strategy",
        "## 5. Test Additions",
        "## Testing the change from outside the code",
        "## Records this change makes false",
        "## Architect Review Notes",
    ),
    "change_design_template.preserving.md": (
        "# Change Design — <title>",
        "## 1. Change Summary",
        "## 2. Blast Radius",
        "## 3. Layout Plan",
        "### `pkg/<layer>/`",
        "### `pkg/<layer2>/`",
        "## 4. Code Strategy",
        "## 5. Test Continuity",
        "## Records this change makes false",
        "## Architect Review Notes",
    ),
    "change_design_template.preserving_docs.md": (
        "# Change Design — <title>",
        "## 1. Change Summary",
        "## 2. Blast Radius",
        "## 3. Layout Plan",
        "## 4. Code Strategy",
        "## 5. Test Continuity",
        "## Records this change makes false",
        "## Architect Review Notes",
    ),
}


def _headings(text: str) -> list[str]:
    in_fence = False
    found = []
    for line in text.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
        elif not in_fence and re.match(r"#{1,6} ", line):
            found.append(line.rstrip())
    return found


def test_the_design_skill_folder_holds_a_skill_file_and_a_prompt_body():
    assert DESIGN_SKILL_FILE.is_file()
    assert DESIGN_PROMPT.is_file()
    assert DESIGN_PROMPT.read_text(encoding="utf-8").startswith("---\nversion: ")


def test_the_design_skill_file_keeps_the_run_headings():
    headings = _headings(DESIGN_SKILL_FILE.read_text(encoding="utf-8"))

    for heading in (
        "## When to Use",
        "## Enter the worktree",
        "## Workflow",
        "### Step 8 — Commit outputs",
        "### Asking QA to change its scenarios",
        "### How this skill halts",
        "## Output",
    ):
        assert heading in headings, heading


def test_the_design_prompt_holds_pre_flight_and_steps_one_to_seven():
    headings = _headings(DESIGN_PROMPT.read_text(encoding="utf-8"))

    assert "## Pre-flight" in headings
    for heading in STEP_HEADINGS:
        assert heading in headings, heading
    assert headings.index("## Pre-flight") < headings.index(STEP_HEADINGS[0])


def test_no_step_heading_from_one_to_seven_carries_its_body_in_both_files():
    skill_text = DESIGN_SKILL_FILE.read_text(encoding="utf-8")
    skill_headings = _headings(skill_text)
    prompt_headings = _headings(DESIGN_PROMPT.read_text(encoding="utf-8"))

    for heading in STEP_HEADINGS:
        step_name = heading.removeprefix("### ")
        assert heading not in skill_headings, f"{step_name} has its body in SKILL.md"
        pointer = f"`prompts/design.md` § *{step_name}*"
        assert pointer in skill_text, f"SKILL.md points at no {step_name}"
    assert "### Step 8 — Commit outputs" not in prompt_headings
    assert "## Pre-flight" not in skill_headings
    assert "`prompts/design.md` § *Pre-flight*" in skill_text


def test_the_design_skill_file_still_states_what_the_chain_reads():
    text = _squash(DESIGN_SKILL_FILE.read_text(encoding="utf-8"))
    output = text.split("## Output", 1)[1]

    for artifact in (
        "`change_design.md`",
        "`deferred_decisions.md`",
        "`halt_report.md`",
        "An ask of QA's step",
    ):
        assert artifact in output, artifact
    for reason in (
        "invalid-behaviour-classification",
        "path-unresolved",
        "behaviour-delta-detected",
        "spec-conflict",
        "records-owed",
    ):
        assert f"`{reason}`" in text, reason
    for signal in (
        "change_design: clean.",
        "change_design: halted — halt_report.md",
        "change_design: asked QA to change its scenarios.",
    ):
        assert signal in text, signal
    for header_line in ("`Publishes text:`", "`Needs a plan:`"):
        assert header_line in text
    assert "exactly `yes` or `no`" in text


def test_the_three_templates_keep_their_headings():
    for name, expected in TEMPLATE_HEADINGS.items():
        text = (DESIGN_SKILL / "references" / name).read_text(encoding="utf-8")
        assert tuple(_headings(text)) == expected, name


# --- the design names the files inside each part (CP-2292, CP-2293, CP-2302) ---------------------

FILES_LABEL = "**Files inside each part**"
FILES_COLUMNS = '| Part | File | Job (one sentence, no "and") | Budget |'


def _between(text: str, start: str, end: str) -> str:
    assert start in text, start
    return _squash(text.split(start, 1)[1].split(end, 1)[0])


def _design_prompt() -> str:
    return DESIGN_PROMPT.read_text(encoding="utf-8")


def test_the_design_prompt_states_the_file_naming_rule_for_a_changing_and_a_preserving_design():
    step_two = _between(_design_prompt(), "### Step 2 — Blast-radius analysis", "### Step 3 — ")

    assert "**Name the files inside each part.**" in step_two
    assert (
        "every production file and every test file inside that part the change creates or touches"
        in step_two
    )
    assert "its path, its one job in one sentence without \"and\"" in step_two
    assert "or a test file's language's test file budget (the resolved guide's" in step_two
    assert (
        "with its size once the change has landed meeting `developer_standards.md` § *One job, "
        "within a budget*"
        in step_two
    )
    assert (
        "A file of no registered language that the change creates or touches is named with its job "
        "and no budget"
        in step_two
    )
    assert "on either `Behaviour`" in step_two
    assert "A product with no code names no files" in step_two


def test_the_design_prompt_names_the_split_before_the_work_on_an_over_budget_file():
    step_two = _between(_design_prompt(), "### Step 2 — Blast-radius analysis", "### Step 3 — ")

    assert "over its language's budget at the change's base" in step_two
    assert "names its split before any work that touches it" in step_two
    assert (
        "at least one piece that moves out of it, and the file each moved piece goes to, with its "
        "path, its one job in one sentence without \"and\", and that it is within budget"
        in step_two
    )
    assert "Moving one piece out counts as the split." in step_two
    assert "`developer_standards.md` § *Topology and layout*" in step_two


def test_the_design_prompt_reads_the_flow_section_and_the_guides_budget_section():
    pre_flight = _between(_design_prompt(), "## Pre-flight", "## Workflow")

    assert (
        "development_flow.md` § *Every file a change touches ends within its budget or smaller than at the change's base*"
        in pre_flight
    )
    assert "`conventions.md` § *File and function budget*" in pre_flight


def test_the_design_skill_description_says_it_names_files_with_their_budget():
    frontmatter = DESIGN_SKILL_FILE.read_text(encoding="utf-8").split("---", 2)[1]

    assert (
        "names the files inside each part it touches, each with one job and its language's budget"
        in _squash(frontmatter)
    )


def test_the_two_code_templates_carry_the_files_table_inside_blast_radius():
    for name in ("change_design_template.md", "change_design_template.preserving.md"):
        text = (DESIGN_SKILL / "references" / name).read_text(encoding="utf-8")
        blast_radius = text.split("## 2. Blast Radius", 1)[1].split("\n## ", 1)[0]

        assert FILES_LABEL in blast_radius, name
        assert FILES_COLUMNS in blast_radius, name
        assert tuple(_headings(text)) == TEMPLATE_HEADINGS[name], f"{name} gained a heading"
    docs_template = DESIGN_SKILL / "references/change_design_template.preserving_docs.md"
    docs = docs_template.read_text(encoding="utf-8")
    assert FILES_LABEL not in docs


def test_the_critical_rule_is_in_the_prompt_and_not_in_the_skill_file():
    rule = "**Every touched part's files are named, each with one job and its budget.**"

    assert rule in _design_prompt()
    assert rule not in DESIGN_SKILL_FILE.read_text(encoding="utf-8")


# --- the plan targets named files and splits first (CP-2294, CP-2295, CP-2302) --------------------

PLAN_SKILL = REPO / "skills/tech-lead/.claude/skills/development-plan"
PLAN_PROMPT = PLAN_SKILL / "prompts/plan.md"
PLAN_TEMPLATE = PLAN_SKILL / "references/tl_instruction_template.md"


def _plan_prompt() -> str:
    return _squash(PLAN_PROMPT.read_text(encoding="utf-8"))


def test_the_plan_prompt_requires_each_task_to_name_files_the_design_names_or_a_split_creates():
    prompt = _plan_prompt()

    assert "**Every task names its target files.**" in prompt
    assert (
        "each is a file `change_design.md` names or a file an earlier split task creates"
        in prompt
    )
    assert "A task that targets any other file is not written" in prompt


def test_the_plan_prompt_adds_and_logs_a_missing_split_task_before_an_over_budget_target():
    prompt = _plan_prompt()

    assert (
        "no task touches an over-budget production file or test file unless an earlier task "
        "shrinks it" in prompt
    )
    assert (
        "the plan adds the split task before it and logs the addition in `## TL Review Notes`"
        in prompt
    )
    assert "over its language's budget at that point in the plan" in prompt


def test_the_plan_prompt_says_ad_hoc_plan_follows_the_same_rule_through_the_shared_body():
    prompt = _plan_prompt()

    assert "`ad-hoc-plan` shares this body, so it follows the same rule" in prompt


def test_the_plan_prompt_routes_a_split_task_through_the_preserving_relocation_block():
    prompt = _plan_prompt()

    assert "A split task is the template's preserving relocation block" in prompt
    assert "ends in `No new tests — TDD under green`" in prompt
    assert "on either `Behaviour`" in prompt
    assert "*What to move* names the split's target files from `change_design.md` §2" in prompt


def test_the_plan_prompt_names_the_flow_section_as_a_read():
    pre_flight = _between(
        PLAN_PROMPT.read_text(encoding="utf-8"), "## Pre-flight", "## A records defect is raised"
    )

    assert (
        "`development_flow.md` § *Every file a change touches ends within its budget or smaller than at the change's base*"
        in pre_flight
    )


def test_the_plan_prompt_cites_the_design_prompt_for_code_strategy():
    prompt = _plan_prompt()

    assert "`development-design` § *Step 4 — Code strategy*" not in prompt
    assert "`development-design`'s `prompts/design.md` § *Step 4 — Code strategy*" in prompt


def test_the_task_template_path_note_no_longer_offers_a_subpackage_directory():
    template = _squash(PLAN_TEMPLATE.read_text(encoding="utf-8"))

    assert "a subpackage directory" not in template
    assert (
        "`<path>` is a single file, or a comma-separated list of files, each a file "
        "`change_design.md` names or one an earlier split or shrink task creates"
        in template
    )


# --- ad-hoc-plan fills the files table (CP-2294, CP-2295) ----------------------------------------

AD_HOC_SKILL = REPO / "skills/tech-lead/.claude/skills/ad-hoc-plan/SKILL.md"


def test_the_ad_hoc_stub_design_fills_the_files_table():
    text = AD_HOC_SKILL.read_text(encoding="utf-8")
    stub_design = _between(text, "#### The stub design", "\n### ")

    assert "**Files inside each part**" in stub_design
    assert (
        "a task may target only a file this table names or an earlier split task creates"
        in stub_design
    )


def test_the_ad_hoc_skill_cites_the_design_prompt_for_step_six_and_pre_flight():
    text = _squash(AD_HOC_SKILL.read_text(encoding="utf-8"))

    assert "`development-design`'s Step 6" not in text
    assert "`development-design`'s Pre-flight" not in text
    assert (
        "`development-design`'s `prompts/design.md` § *Step 6 — Write change_design.md*" in text
    )
    assert "`development-design`'s `prompts/design.md` § *Pre-flight*" in text


# --- development-implementation splits in every registered language (CP-2285, CP-2296, CP-2302) ---

IMPLEMENTATION_SKILL = REPO / "skills/developer/.claude/skills/development-implementation"
FLOOR_SPLIT_GROUP = "`developer_standards.md` § *Topology and layout*"


def _implementation_file(relative: str) -> str:
    return _squash((IMPLEMENTATION_SKILL / relative).read_text(encoding="utf-8"))


def test_review_states_the_split_latitude_for_every_registered_language_bounded_by_the_floor():
    review = _implementation_file("prompts/review.md")

    assert "A file split in any registered language" in review
    for language in ("Python", "JavaScript", "TypeScript", "Rust", "Swift", "Shell"):
        split_row = review.split("A file split in any registered language", 1)[1]
        assert language in split_row.split("|", 2)[1], language
    assert FLOOR_SPLIT_GROUP in review
    assert "files inside a part are layout, and layout is the developer's latitude" in review


def test_boundaries_no_longer_reads_a_conforming_split_as_adding_a_module():
    review = _implementation_file("prompts/review.md")
    boundaries = review.split("**Boundaries (", 1)[1].split("**Record every divergence", 1)[0]

    assert "Do not add or rename modules" in boundaries
    assert (
        "a split that meets the five conditions of `developer_standards.md` § *Topology and "
        "layout* is not adding or renaming a module"
        in boundaries
    )


def test_build_lane_a_moves_a_split_task_per_the_design_or_the_plan():
    build = _implementation_file("prompts/build.md")

    assert "for a split task, per the split `change_design.md` §2 or the plan names" in build
    assert "A split task is this lane on either `Behaviour`" in build


def test_the_closing_commit_template_carries_the_split_line():
    skill = IMPLEMENTATION_SKILL.joinpath("prompts/closing_commit.md").read_text(encoding="utf-8")
    notes = skill.split("Developer Review Notes (vs tl_instruction.md):", 1)[1]
    template = notes.split("Skills run this session:", 1)[0]

    assert (
        "- Split — <the file split> → <the files it became>, each new file's one job: <one "
        "sentence, no \"and\">"
        in template
    )


def test_the_implementation_prompts_name_the_floor_as_a_read():
    build = _implementation_file("prompts/build.md")
    review = _implementation_file("prompts/review.md")

    assert (
        "`<CORE>/doctrine/engineering/languages/developer_standards.md` § *Developer Standards*"
        in build
    )
    assert "Read it when the build begins" in build
    assert FLOOR_SPLIT_GROUP in review


# --- development-code-integrity splits every touched over-budget file (CP-2297 to CP-2299, CP-2302)

INTEGRITY_SKILL = REPO / "skills/senior-engineer/.claude/skills/development-code-integrity/SKILL.md"
SPLIT_HEADING = "### 0b. Split every touched file over its budget"


def _integrity() -> str:
    return INTEGRITY_SKILL.read_text(encoding="utf-8")


def _split_step() -> str:
    return _between(_integrity(), SPLIT_HEADING, "\n### 1. Make the tests match the intent")


def _integrity_report_section() -> str:
    return _between(
        _integrity(), "## Always write the `code-integrity-report`", "\n## When to STOP"
    )


def test_code_integrity_moves_a_piece_out_of_every_touched_big_file_with_one_job_per_new_file():
    text = _integrity()
    step = _split_step()

    assert (
        text.index("### 0. Put new logic")
        < text.index(SPLIT_HEADING)
        < text.index("### 1. Make the tests")
    )
    flat = _squash(step)
    assert (
        "shrinks every production file and every test file the change touched that ends the "
        "developer's work over its budget and no smaller than at the change's base"
        in flat
    )
    assert "moving one piece out counts as the split." in flat
    assert (
        "shrinks the file until it is within its budget or smaller than at the base, and every "
        "file a moved piece or a moved test goes to is within budget and has one job stated in "
        "one sentence without \"and\""
        in flat
    )
    assert "Finding an over-budget file and only reporting it does not meet this rule" in step
    assert "A file of no registered language has no budget and is not split" in step


def test_code_integrity_splits_a_function_longer_than_the_file_budget():
    step = _split_step()

    assert (
        "Where one function alone is longer than its language's file budget, that function is "
        "split as part of the split"
        in step
    )
    assert "named helpers in the same part" in step


def test_the_split_holds_in_both_modes_and_both_lanes():
    step = _split_step()

    assert "**Workflow mode.**" in step
    assert "**Interactive mode.**" in step
    assert "on the full lane and the small lane" in step
    assert "plus those the run's own commits altered" in step
    assert "the rest of a named folder is not swept" in step


def test_the_split_is_a_commit_of_its_own_with_the_tests_run_before_and_after():
    step = _split_step()
    workflow_bullet = _between(
        _integrity(),
        "- **Workflow mode:** never run the card's whole `Test command:`",
        "- **Interactive mode:** infer",
    )

    assert "Commit the split as one commit, `… — split`, holding the split and nothing else" in step
    assert "the tests that reach the moved code, by their ids" in step
    assert "Every case is red or green exactly as in the first run" in step
    assert "Where no existing test reaches the moved code, the split is still made" in step
    assert "uses the card's whole `Test command:` before and after in their place" in step
    assert "writes no new test for the split" in step
    assert (
        "A test changes only by moving: each moved piece's tests move into the test file that "
        "mirrors the piece's new file, in the split's commit, with every assertion unchanged"
    ) in step
    assert "the one exception is a Step 0b split that no test reaches" in workflow_bullet


def test_a_split_that_changes_a_case_is_undone_and_stops_as_a_redesign():
    step = _split_step()

    assert (
        "Where any case changes, undo the split and treat it as a redesign (§ *When to STOP*)"
        in step
    )
    assert "meets the five conditions of that section" in _squash(step)


def test_the_report_carries_a_split_entry_and_none_when_nothing_was_over_budget():
    report = _integrity_report_section()

    assert "- **Split** (Step 0b)" in report
    assert "its language's budget, its size before the split" in report
    assert "the files it became with each one's size and one-sentence job" in report
    assert "the split commit" in report
    assert (
        "the tests run before and after the split — the command, and the passed and failed counts "
        "of each run"
        in report
    )
    assert (
        "that no existing test reaches the moved code, and the whole-suite runs used in their place"
        in report
    )
    assert "**none** when no touched file needed a split" in report


def test_the_finding_counts_each_split_and_commit_gains_the_split_form():
    text = _integrity()
    report = _integrity_report_section()
    commit = _squash(text.split("\n## Commit", 1)[1])

    assert "bugs found and fixed, misplacements moved and files split" in report
    assert "A Step 0b split adds one commit, `… — split`" in commit
    assert (
        "A Step 3 code fix that leaves a touched file over its budget and no smaller than at the "
        "change's base is split by the same rule, in a `… — split` commit after the green commit"
        in _squash(text)
    )


def test_the_skill_names_the_flow_section_as_a_read_and_its_description_says_it_splits():
    text = _integrity()
    description = _squash(text.split("---", 2)[1])
    step = _split_step()

    assert (
        "it splits every touched file over its language's budget and no smaller than at the "
        "change's base"
        in description
    )
    assert (
        "development_flow.md` § *Every file a change touches ends within its budget or smaller "
        "than at the change's base*"
        in _squash(step)
    )
    assert "`conventions.md` § *File and function budget*" in step


UNSPLITTABLE_REASONS = (
    "because a new file may not sit beside a queued module, because a split would move a launcher "
    "out of its folder, or because getting the file within its budget would move a whole embedded "
    "program."
)


def test_no_seat_hands_on_a_touched_big_file_as_unsplittable():
    # CP-2644: each of the four seats rules out the same three reasons for not splitting.
    review = IMPLEMENTATION_SKILL / "prompts/review.md"
    seats = {
        DESIGN_PROMPT: "A touched file over its budget is never handed on as unsplittable ",
        PLAN_PROMPT: "A touched file over its budget is never handed on as unsplittable ",
        review: "A touched file over its budget is never deferred as unsplittable ",
        INTEGRITY_SKILL: "A touched file over its budget is never handed on as unsplittable ",
    }

    for seat, opening in seats.items():
        expected = opening + UNSPLITTABLE_REASONS
        # The review prompt's sentence ends a table cell, which carries no closing full stop.
        if seat == review:
            expected = expected.removesuffix(".")
        assert expected in _squash(seat.read_text(encoding="utf-8")), seat


LIVE_ROOTS = ("core", "skills", ".claude")
# A dated record stays as written (CP-2291); a dependency or build folder is not a live file.
EXCLUDED_PARTS = ("trail", "journey", "docs", "node_modules", ".venv", "__pycache__", "target")
# CP-2291's live files are skills, prompts, agents, loaders, launchers, intelligence files,
# doctrine, and code with its comments, so the scan reads code as well as prose.
LIVE_SUFFIXES = (".md", ".py", ".sh", ".js", ".ts", ".json", ".toml", ".yml", ".yaml")
# The skill named in any of the spellings a citation uses: bare, backticked, by its `SKILL.md`
# path, or possessive with its `SKILL.md` named after it. The section must follow at once, so a
# line that names the skill and, later, another skill's step is not a citation of the design.
DESIGN_CITED = r"development-design(?:/SKILL\.md)?`?(?:'s)?(?: `?SKILL\.md`?)?,?\s*(?:§\s*)?\*?"
STRUCTURE = REPO / "core/doctrine/setup/kensaiapp_structure.md"


def _moved_design_headings() -> set[str]:
    """The headings `prompts/design.md` holds and `SKILL.md` no longer does."""
    prompt = (DESIGN_SKILL / "prompts/design.md").read_text(encoding="utf-8")
    skill = (DESIGN_SKILL / "SKILL.md").read_text(encoding="utf-8")
    heading = re.compile(r"^#{2,3} (.+)$", re.MULTILINE)
    return set(heading.findall(prompt)) - set(heading.findall(skill))


def _stale_citation_pattern(moved: set[str]) -> re.Pattern[str]:
    """A citation of the design skill naming a moved section, by its step number or its name."""
    names = ["(?i:cold-read pass)"]
    for heading in moved:
        step = re.match(r"Step (\d+)\b", heading)
        names.append(rf"Step {step.group(1)}\b" if step else re.escape(heading))
    return re.compile(DESIGN_CITED + "(?:" + "|".join(names) + ")")


def _live_files() -> list[Path]:
    paths = []
    for root in LIVE_ROOTS:
        for path in (REPO / root).rglob("*"):
            parts = path.relative_to(REPO).parts
            if (
                path.suffix in LIVE_SUFFIXES
                and path.is_file()
                and not any(part in EXCLUDED_PARTS for part in parts)
                and path.name != "CHANGELOG.md"
            ):
                paths.append(path)
    return paths


def test_no_live_file_cites_a_design_section_that_moved_without_naming_the_prompt():
    moved = _moved_design_headings()
    assert "Pre-flight" in moved, "the cut moved no sections"
    assert "Step 7 — Cold-read pass" in moved
    stale_citation = _stale_citation_pattern(moved)
    # The two files of the cut are pinned by the tests above, and this file's own strings are
    # the absence probes of the citation tests, not citations.
    skipped = {DESIGN_SKILL_FILE, DESIGN_PROMPT, Path(__file__).resolve()}

    stale = []
    for path in _live_files():
        if path.resolve() in skipped:
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if stale_citation.search(line) or "development-design/SKILL.md` walks" in line:
                stale.append(f"{path.relative_to(REPO)}:{number}")
    assert not stale, "cites a moved section without prompts/design.md:\n" + "\n".join(stale)


def test_the_stale_citation_scan_catches_every_spelling_a_citation_takes():
    stale_citation = _stale_citation_pattern(_moved_design_headings())

    for stale in (
        "`development-design/SKILL.md` § *Step 7 — Cold-read pass*",
        "`development-design` § *Step 4 — Code strategy*",
        "`development-design`'s Step 6",
        "`development-design`'s `SKILL.md` § *Pre-flight*",
        "(development-design, Step 7)",
        "(development-design Pre-flight, development-plan Step 2)",
        "development-design's cold-read pass",
    ):
        assert stale_citation.search(stale), stale
    for repointed in (
        "`development-design`'s `prompts/design.md` § *Step 7 — Cold-read pass*",
        "`development-design/SKILL.md` § Output",
        "development-design computes in §2 — it is not a Behaviour (Step 4 hasn't run)",
        "identical convention to development-specs Step 4, development-design, and `ad-hoc-plan`",
    ):
        assert not stale_citation.search(repointed), repointed


def test_the_structure_map_names_the_design_prompt_as_the_citer_of_plan_md():
    text = _squash(STRUCTURE.read_text(encoding="utf-8"))
    citer = "`development-design`'s `prompts/design.md` and `development-implementation`'s"

    assert citer in text


def test_the_sections_that_stayed_are_still_citable_in_the_skill_file():
    skill = (DESIGN_SKILL / "SKILL.md").read_text(encoding="utf-8")
    chain = (REPO / "core/tools/chain_development.py").read_text(encoding="utf-8")
    launcher = (DESIGN_SKILL / "launcher.md").read_text(encoding="utf-8")

    assert "development-design/SKILL.md` § Output" in chain
    assert "## Output" in skill
    assert "`SKILL.md` § *When to Use*" in launcher
    assert "## When to Use" in skill
