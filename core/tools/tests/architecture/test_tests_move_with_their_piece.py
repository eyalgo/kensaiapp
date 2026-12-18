"""A piece moved out of a production file takes its tests with it, as the guides state it.

WHY THIS EXISTS
    The mirror rule stood as one line, and the seats narrowed it to tests that name a relocated
    path, so a split left its tests behind. Each statement that closes that gap is pinned here
    against the committed file.

    The assertions are derived from `change_spec.md` (CP-2665 to CP-2670) of change
    2026-12-10_a-pieces-tests-move-with-it-and-a-test-file-keeps-a-budget. They read committed
    files under `core/` and `skills/` only.
"""

from __future__ import annotations

from test_kensaiapp_code_meets_the_product_rules import (
    BUDGET_HEADING,
    CODE_INTEGRITY,
    DESIGN,
    DOCTRINE,
    FLOOR,
    FLOW,
    IMPLEMENTATION,
    PLAN,
    PYTHON_LAYOUT,
    REPO,
    TWO_TREES_HEADING,
    _files_under,
    _floor_budget_group,
    _floor_topology_group,
    _read,
    _section,
)

SPECS = REPO / "skills/product-owner/.claude/skills/development-specs"
DESIGN_PROMPT = DESIGN / "prompts/design.md"
DESIGN_TEMPLATE = DESIGN / "references/change_design_template.preserving.md"
PLAN_PROMPT = PLAN / "prompts/plan.md"
PLAN_TEMPLATE = PLAN / "references/tl_instruction_template.md"
BUILD_PROMPT = IMPLEMENTATION / "prompts/build.md"
REVIEW_PROMPT = IMPLEMENTATION / "prompts/review.md"
SPEC_SKILL = SPECS / "SKILL.md"
SPEC_TEMPLATE = SPECS / "references/change_spec_template.preserving.md"
TESTING_DOCTRINE = DOCTRINE / "engineering/testing_doctrine.md"
STRUCTURE = DOCTRINE / "setup/kensaiapp_structure.md"
LAYERS_HEADING = "## Layers 1–5 — Code-Time (TDD)"
THE_RULE = '"A moved piece\'s tests move with it"'


def test_the_testing_doctrine_moves_a_pieces_tests_with_it():
    layers = _section(TESTING_DOCTRINE, LAYERS_HEADING)
    mirror = layers.index("**Test files mirror production structure.**")
    moved = layers.index("**A moved piece's tests move with it.**")

    assert mirror < moved < layers.index("**Mock what you are not testing;")
    assert (
        "When a change moves a piece out of a production file into another file, the piece's "
        "tests move with it in the same change, into the test file that mirrors the piece's new "
        "file" in layers
    )
    assert "The rule holds whether or not the old file still re-exports the piece." in layers
    assert (
        "The tests of what stayed stay where they are, and a moved test's assertions do not "
        "change." in layers
    )
    assert "The moved-tests check, which both of core's commit hooks run, judges a move" in layers


def test_the_testing_doctrine_says_the_check_judges_only_a_piece_named_at_the_base():
    layers = _section(TESTING_DOCTRINE, LAYERS_HEADING)

    assert (
        "judges a move of a top-level definition out of a production file into a new file only "
        "when the old file's test file named the definition at the base. It refuses that move "
        "when the old file's test file still names the definition in the commit, or when the "
        "commit creates or changes no test file of the new file" in layers
    )


def test_the_testing_doctrine_says_a_commit_is_judged_on_its_own_moves():
    layers = _section(TESTING_DOCTRINE, LAYERS_HEADING)

    assert (
        "A commit is judged on the pieces it moves itself, and a merge into `main` on every "
        "piece the branch moved." in layers
    )
    assert (
        "A refusal names each test to move, by the name its definition gives it, and the test "
        "file it moves into." in layers
    )


def _hook_entry(hook: str) -> str:
    """The structure map's one-line entry for a git hook."""
    opening = f"- `core/githooks/{hook}` — "
    [entry] = [
        line
        for line in STRUCTURE.read_text(encoding="utf-8").splitlines()
        if line.startswith(opening)
    ]
    return entry


def test_the_structure_maps_hook_entries_say_the_check_judges_only_a_piece_named_at_the_base():
    assert (
        "The seventh, the moved-tests check, refuses a piece the commit itself moves out of a "
        "production file, when the old file's test file named the piece at the base and still "
        "names it, or when the commit creates or changes no test file of the piece's new file;"
        in _hook_entry("pre-commit")
    )
    assert (
        "The moved-tests check refuses a piece the branch moved out of a production file, when "
        "the old file's test file named the piece at the base and still names it, or when the "
        "merge creates or changes no test file of the piece's new file."
        in _hook_entry("pre-merge-commit")
    )


def test_the_floor_holds_a_test_file_to_its_budget():
    group = _floor_budget_group()

    assert "which files are production files and which are test files." in group
    assert (
        "A test file has a budget of its own, which the same section states. No line of test code "
        "counts toward a production file's size." in group
    )
    assert (
        "A change that touches a test file over its budget, at the change's base or once the "
        "change has landed, ends the change with fewer counted lines in that test file than at "
        "the base. A test file the change creates is created within its budget." in group
    )
    assert (
        "refuses each commit that leaves a production file or a test file whose content it "
        "changes itself over its budget and no smaller than at the base." in group
    )


def test_the_floor_points_at_the_testing_doctrine_for_a_moved_pieces_tests():
    assert (
        "A moved piece's tests move with it, in the same change, into the test file that mirrors "
        "the piece's new file (`<CORE>/doctrine/engineering/testing_doctrine.md` § *Layers 1–5 — "
        f"Code-Time (TDD)*, {THE_RULE})." in _floor_topology_group()
    )


def test_the_python_layout_names_the_moved_pieces_test_file():
    two_trees = _section(PYTHON_LAYOUT, TWO_TREES_HEADING)

    assert "**A moved piece's tests go to its new module's test file" in two_trees
    assert "`tests/<layer folder>/test_<new module's basename>.py`" in two_trees
    assert "`test_<folder>_<new module's basename>.py` where that name is taken" in two_trees
    assert "whether or not the old module still re-exports the piece" in two_trees


def _stage(number: int) -> str:
    """One stage's bullet in the flow's budget section."""
    section = _section(FLOW, BUDGET_HEADING)
    bullet = section.split(f"**Stage {number}, ", 1)[1]
    return bullet.split(" - **Stage ", 1)[0].split("**What no stage does.**", 1)[0]


def test_each_flow_stage_moves_a_moved_pieces_tests():
    assert (
        "For each piece that moves out, the design names the test file the piece's tests move "
        "into, the one that mirrors the piece's new file" in _stage(2)
    )
    assert (
        "The task that moves a piece out moves the piece's tests with it, into the piece's own "
        "test file." in _stage(3)
    )
    assert (
        "In a split it makes, it moves each moved piece's tests into that piece's own test file "
        "in the same commit, every assertion unchanged." in _stage(5)
    )
    assert (
        "Each moved piece's tests move with it into that piece's own test file, in the split's "
        "commit, every assertion unchanged." in _stage(7)
    )


def test_the_flow_names_the_moved_tests_check_beside_the_size_guard():
    section = _section(FLOW, BUDGET_HEADING)
    closing = section.split("**What no stage does.**", 1)[1]

    assert "The size guard, which both of core's commit hooks run" in closing
    assert "it fails on a production file or a test file the change touched" in closing
    assert (
        "One thing fails for where tests sit. The moved-tests check, which both commit hooks run, "
        "refuses a commit that moves a piece out of a production file and leaves its tests behind"
        in closing
    )


# For each seat file, the sentences by which it moves a moved piece's tests into its test file.
SEAT_SENTENCES = {
    DESIGN_PROMPT: (
        "For each piece that moves out, the design names the test file the piece's tests move "
        "into: the name the language gives a test file for the piece's new file, at its mirror "
        "path",
        "**Test file of each named module:** the test file the tests of the symbols mapped to that "
        "module move into, the one that mirrors the named module. They move whether or not the "
        "`__init__.py` still re-exports the symbols, and their assertions do not change",
        "An over-budget production file is named with its split, at least one piece moved out of "
        "it, and the test file each moved piece's tests move into, before the work.",
    ),
    DESIGN_TEMPLATE: (
        "**Test file(s):** `<the test file that mirrors each new named module>` — the tests of the "
        "symbols mapped to that module move here, assertions unchanged.",
    ),
    PLAN_PROMPT: (
        "and its *What to move* names the split's target files from `change_design.md` §2, and the "
        "test file each moved piece's tests move into. The split task moves those tests with the "
        "piece, in the same task.",
        "they move into the test file that mirrors the symbol's named module, whether or not the "
        "`__init__.py` still re-exports the symbol.",
        "production and its moved tests move **together**",
        "a moved symbol's tests move with it into its named module's test file, whether or not a "
        "re-export keeps the old path",
    ),
    PLAN_TEMPLATE: (
        "`__init__.py`, `tests/<the test file that mirrors each named module>`)",
        "The tests of each moved symbol move into the test file that mirrors its target module, "
        "whether or not `__init__.py` still re-exports the symbol, and their assertions never "
        "change.",
        "move each moved symbol's tests into the test file that mirrors its target module "
        "(production and its moved tests move together).",
    ),
    BUILD_PROMPT: (
        "production and each moved piece's tests move together",
        "Move each moved piece's tests into the test file that mirrors the piece's new module, "
        "whether or not `__init__.py` still re-exports the piece, and change none of their "
        "assertions.",
        "It must pass with every assertion **unchanged**, each moved piece's tests in that piece's "
        "own test file",
        "A moved piece's tests move with it into its new module's test file, whether or not a "
        "re-export keeps the old path",
    ),
    REVIEW_PROMPT: (
        "Move each moved piece's tests into the test file that mirrors the piece's new file, in "
        "the same commit, with every assertion unchanged",
    ),
    CODE_INTEGRITY / "SKILL.md": (
        "A test changes only by moving: each moved piece's tests move into the test file that "
        "mirrors the piece's new file, in the split's commit, with every assertion unchanged",
    ),
}


def test_each_seat_moves_a_moved_pieces_tests_into_its_own_test_file():
    missing = [
        f"{path.relative_to(REPO)}: {sentence}"
        for path, sentences in SEAT_SENTENCES.items()
        for sentence in sentences
        if sentence not in _read(path)
    ]

    assert missing == []


NARROWING_PHRASES = (
    "only where they reference",
    "only where the relocation changes",
    "reference a relocated path",
    "references a relocated path",
    "matching tests move only",
)


def _seat_files_holding(phrases: tuple[str, ...]) -> list[str]:
    """Each file under `skills/` that holds one of `phrases`, in either letter case."""
    scanned = list(_files_under("skills"))
    assert BUILD_PROMPT in scanned
    return [
        f"{path.relative_to(REPO)}: {phrase}"
        for path in scanned
        for phrase in phrases
        if phrase in _read(path).lower()
    ]


def test_no_seat_moves_a_test_only_where_it_references_a_relocated_path():
    assert _seat_files_holding(NARROWING_PHRASES) == []


def test_no_seat_points_at_a_layout_rule_for_a_split_pieces_tests():
    assert _seat_files_holding(("`layout.md` moves",)) == []


def test_the_preserving_suite_passes_with_every_assertion_unchanged():
    suite = (
        "passes with every assertion unchanged, each moved piece's tests in that piece's own test "
        "file"
    )
    for path in (DESIGN_PROMPT, DESIGN_TEMPLATE, SPEC_SKILL, SPEC_TEMPLATE):
        text = _read(path)
        assert suite in text, path.name
        assert "suite passes unchanged" not in text, path.name


def test_the_preserving_verification_gate_passes_with_every_assertion_unchanged():
    # CP-2668: the plan template's preserving gate, on either card, says what it passes on.
    template = _read(PLAN_TEMPLATE)
    task = template.split("### Task N: Relocate `<unit>`", 1)[1]
    gate = task.split("#### Verification gate", 1)[1].split("<!-- The preserving shape on", 1)[0]

    assert "pass unchanged" not in gate
    assert "passes unchanged" not in gate
    assert gate.count(
        "with every assertion unchanged, each moved piece's tests in that piece's own test file"
    ) == 2


def test_the_preserving_implement_body_still_ends_in_its_marker():
    template = _read(PLAN_TEMPLATE)
    task = template.split("### Task N: Relocate `<unit>`", 1)[1]
    body = task.split("#### Implement", 1)[1].split("#### Verification gate", 1)[0].strip()

    assert body.endswith(
        "**No new tests — TDD under green** (baseline green, or red on exactly the `Red at "
        "baseline:` tests → restructure → green; no red phase)."
    )
