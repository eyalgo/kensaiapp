"""The seats catch a refusal of the branch where it can be fixed, as their files state it.

WHY THIS EXISTS
    A commit is judged on its own files, so growth an earlier commit made is caught only by a seat
    that judges the whole branch, or at the merge into `main`. Each statement that puts that check
    in a seat is pinned here against the committed file.

    The assertions are derived from `change_spec.md` of change
    2026-12-10_the-size-guard-judges-a-commit-by-its-own-files-and-the-seats-plan-the-shrink.
    They read committed files under `core/` and `skills/` only.
"""

from __future__ import annotations

from test_kensaiapp_code_meets_the_product_rules import (
    BUDGET_HEADING,
    DOCTRINE,
    FLOW,
    SKILLS,
    _read,
    _section,
)

SEAL = SKILLS / "pm/.claude/skills/tobiishi-seal/SKILL.md"
SEAL_CHECK_HEADING = "### Step 1c — Judge the branch as its merge will be judged"
CHECKS = ("check_size_guard.py", "check_moved_tests.py")
IMPLEMENTATION = SKILLS / "developer/.claude/skills/development-implementation/prompts"
BUILD = IMPLEMENTATION / "build.md"
CLOSE = IMPLEMENTATION / "close.md"


def _branch_check_command(check: str) -> str:
    return (f'"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/{check}" '
            '--branch <key> --repo "<code worktree>"')


def test_the_seal_runs_both_branch_checks_after_the_advance_and_the_join():
    seal = _read(SEAL)
    step = _section(SEAL, SEAL_CHECK_HEADING)
    order = [seal.index(heading) for heading in (
        "### Step 1a — Take main's advance", "### Step 1b — Join the audit branches",
        SEAL_CHECK_HEADING, "### Step 2 — Prepare the common delivery invocation")]
    assert order == sorted(order)
    for check in CHECKS:
        assert _branch_check_command(check) in step
    assert "Run the second whatever the first answers." in step
    assert "Steps 1/1a/1b/1c must finish before this recipe runs." in seal


def test_the_seals_branch_refusal_halts_before_any_seal_commit():
    step = _section(SEAL, SEAL_CHECK_HEADING)
    assert ("An exit of 1 from either halts the seal `branch-refused`: write `halt_report.md` "
            "with every line both checks wrote, return `status: halt`, and make no seal commit, "
            "no delivery and no merge into `main`.") in step
    assert "The report is not committed" in step
    assert "**Halt Reason:** branch-refused" in step
    assert "No seal commit was made, nothing was delivered and nothing was merged into main." in step
    assert "pre-delivery halts in Steps 1/1a/1b/1c" in _read(SEAL)


def test_the_seals_caller_recipes_are_unchanged():
    recipes = SEAL.read_text(encoding="utf-8").split("\n## Runnable caller recipes\n", 1)[1]
    for check in CHECKS:
        assert check not in recipes
    assert "branch-refused" not in recipes


def _assert_runs_both_checks(text: str) -> None:
    assert _branch_check_command(CHECKS[0]) in text
    assert f"then the same command with `{CHECKS[1]}`." in text


def test_the_developers_split_runs_both_branch_checks_before_its_commit():
    build = _read(BUILD)
    start = build.index("**Check the branch before the split's commit.**")
    end = build.index("3. **Green again**")
    assert build.index("2. **Move** — perform the relocation") < start < end
    step = build[start:end]
    _assert_runs_both_checks(step)
    assert "Fix every line either one lists before the commit." in step
    assert ("A piece the moved-tests check lists has the tests it names moved into the test file "
            "it names, every assertion unchanged.") in step


def test_the_developers_close_runs_both_branch_checks_before_the_closing_commit():
    step = _section(CLOSE, "### Step 3 — Close")
    check = step[step.index("**Check the branch before the closing commit.**"):]
    _assert_runs_both_checks(check)
    assert "Fix every line either one lists, in a commit before the closing commit" in check
    assert ("**Both commit checks pass over the branch before the closing commit, or each line "
            "they list is recorded.**") in _section(CLOSE, "## Critical Rules")


def test_the_developer_records_each_fix_and_each_file_it_may_not_change():
    step = _section(CLOSE, "### Step 3 — Close")
    assert ("record each fix in `Developer Review Notes` as "
            "`Branch check — <the line> — <what was done>`.") in step
    assert ("A listed file or piece the developer may not change is recorded there as "
            "`Branch check — <the line> — left: <why>` and left as it is.") in step
    assert ("A fixed line and a line left are each a `Branch check —` line in "
            "`Developer Review Notes`.") in _section(CLOSE, "## Critical Rules")


DESIGN = SKILLS / "architect/.claude/skills/development-design/prompts/design.md"
PLAN = SKILLS / "tech-lead/.claude/skills/development-plan/prompts/plan.md"
PLAN_TEMPLATE = (
    SKILLS / "tech-lead/.claude/skills/development-plan/references/tl_instruction_template.md"
)
INTEGRITY = SKILLS / "senior-engineer/.claude/skills/development-code-integrity/SKILL.md"
DESIGN_TEMPLATES = tuple(
    SKILLS / f"architect/.claude/skills/development-design/references/{name}"
    for name in ("change_design_template.md", "change_design_template.preserving.md")
)
SHRINK_HEADING = "### 0b. Split every touched file over its budget"


def _flow_stage(opening: str, following: str) -> str:
    section = _section(FLOW, BUDGET_HEADING)
    return section.split(opening, 1)[1].split(following, 1)[0]


def test_the_design_names_every_production_file_and_test_file_with_its_budget():
    design = _read(DESIGN)
    assert ("every production file and every test file inside that part the change creates or "
            "touches.") in design
    assert ("its budget: a production file's language's file budget, or a test file's language's "
            "test file budget") in design
    assert ("Step 2 names, for each part the change touches, every production file and every test "
            "file it creates or touches") in design
    for template in DESIGN_TEMPLATES:
        assert "One row per production file and per test file the change creates" in _read(template)


def test_the_design_names_a_test_files_shrink_before_the_work():
    design = _read(DESIGN)
    assert ("**A test file over its budget at the change's base is named with its shrink before "
            "any work touches it:** the test files it splits into by topic") in design
    assert "or the production pieces whose tests leave with them" in design
    assert "An over-budget test file is named with its shrink" in design
    for template in DESIGN_TEMPLATES:
        assert "A file over its budget at the base carries its shrink" in _read(template)


def test_the_plan_touches_no_over_budget_test_file_before_a_task_shrinks_it():
    plan = _read(PLAN)
    assert "A task would touch a production file or a test file that `change_design.md §2`" in plan
    assert ("no task touches an over-budget production file or test file unless an earlier task "
            "shrinks it.") in plan
    assert "the plan adds the shrink task before it" in plan


def test_the_plan_template_shrinks_a_test_file_as_a_preserving_relocation():
    assert ("A test file's shrink is a task of the same preserving relocation block. It moves "
            "tests between test files, by topic or with the production piece they test, every "
            "assertion unchanged") in _read(PLAN)
    assert "or one an earlier split or shrink task creates." in _read(PLAN_TEMPLATE)


def test_code_integrity_shrinks_a_touched_test_file_over_its_budget():
    step = _section(INTEGRITY, SHRINK_HEADING)
    assert "A production file or a test file over its language's budget is shrunk" in step
    assert ("This skill shrinks every production file and every test file the change touched that "
            "ends the developer's work over its budget and no smaller than at the change's "
            "base.") in step
    assert "or as it is split by topic into test files of its own, every assertion unchanged" in step


def test_code_integrity_runs_both_branch_checks_before_its_split_commit():
    step = _section(INTEGRITY, SHRINK_HEADING)
    check = step.index("**Check the branch before the split's commit.**")
    assert check < step.index("Commit the split as one commit")
    for part in (
        '"<CORE>/tools/kensai/entrypoints/check_size_guard.py" --branch <key> '
        '--repo "<code_worktree>"',
        "then the same command with `check_moved_tests.py`.",
        "Fix every line either one lists in the split's own commit.",
    ):
        assert part in step[check:]


def test_the_flow_doctrines_stages_two_three_and_seven_name_test_files():
    design = _flow_stage("**Stage 2, `development-design`,**", "**Stage 3,")
    assert "every production file and every test file the change creates or touches" in design
    assert "A test file's shrink is the test files it splits into by topic" in design
    plan = _flow_stage("**Stage 3, `development-plan`,**", "**Stage 5,")
    assert ("no task touches a production file or a test file over its budget unless an earlier "
            "task shrinks it") in plan
    developer = _flow_stage("**Stage 5, `development-implementation`,**", "**Stage 7,")
    assert "Before a split's commit, and before its closing commit" in developer
    integrity = _flow_stage("**Stage 7, `development-code-integrity`,**", "**What no stage does.**")
    assert "shrinks every touched production file and every touched test file" in integrity
    assert "Before the commit, it runs the size guard and the moved-tests check" in integrity


STANDARDS = DOCTRINE / "engineering/languages/developer_standards.md"
LANGUAGE_GUIDES = tuple(
    sorted((DOCTRINE / "engineering/languages").glob("*/conventions.md"))
    + sorted((DOCTRINE / "engineering/languages").glob("*/quality_gates.md"))
)


def test_the_flow_doctrine_says_fail_judges_a_touched_file_by_the_guards_rule():
    flow = _read(FLOW)
    assert ("fails the step when the change touched it and left it with no fewer counted lines "
            "than at the change's base, the merge base of `main` and the change branch") in flow
    assert "That is the size guard's rule, and the step and the guard call one judgment" in flow
    assert ("The `code-quality` step (Stage 7q) judges by the same rule"
            in _section(FLOW, BUDGET_HEADING))


def test_the_flow_doctrine_says_an_untouched_file_over_budget_is_listed():
    assert ("A file over its budget that the change did not touch is listed without failing"
            in _read(FLOW))
    assert ("It lists without failing a file over its budget that the change did not touch"
            in _section(FLOW, BUDGET_HEADING))


def test_the_developer_standards_say_a_commit_answers_for_its_own_files():
    standards = _read(STANDARDS)
    assert ("refuses each commit that leaves a production file or a test file whose content it "
            "changes itself over its budget and no smaller than at the base.") in standards
    assert ("A file that only an earlier commit on the branch changed is not judged at a commit, "
            "and a merge into `main` is judged on every file the branch changed.") in standards


def test_no_language_guide_says_every_file_over_budget_fails_the_step():
    assert len(LANGUAGE_GUIDES) == 12
    for guide in LANGUAGE_GUIDES:
        text = _read(guide)
        where = str(guide.relative_to(DOCTRINE))
        assert 'fails the step where the product\'s `code-quality.json`' not in text, where
        assert "fails the step when the change touched it" in text, where
        assert "that the change did not touch is listed without failing" in text, where
