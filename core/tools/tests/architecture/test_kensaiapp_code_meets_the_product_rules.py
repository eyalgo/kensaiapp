"""The guides hold KensaiApp's own code to the rules a product's code meets, read as committed.

WHY THIS EXISTS
    A rule that is only prose can be deleted, or an exception written back beside it, with every
    suite green. Each statement that holds KensaiApp's code to a product's rules is pinned here
    against the committed file, and so is the absence of each line that carved it out.

    The assertions are derived from `change_spec.md` (CP-2536 to CP-2551) of change
    2026-12-09_kensaiapps-own-code-is-held-to-the-rules-of-any-product, never from the prose they
    read. They read committed files under `core/` and `skills/` only, so a satellite that runs
    `core/` without this instance's projects still passes them.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]


def _flat(text: str) -> str:
    """`text` with every run of whitespace collapsed, so a wrapped sentence matches."""
    return re.sub(r"\s+", " ", text)


def _read(path: Path) -> str:
    return _flat(path.read_text(encoding="utf-8", errors="replace"))


def _files_under(*roots: str) -> Iterator[Path]:
    """Every file on disk under `roots`, without compiled caches and without this file."""
    for root in roots:
        for path in sorted((REPO / root).rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path != Path(__file__):
                yield path


# The words of the 2026-12-08 ruling that the owner replaced on 2026-12-09.
REPLACED_RULING = "obviously tests are beside"


def test_no_live_file_states_the_replaced_ruling():
    scanned = list(_files_under("core", "skills"))

    assert REPO / "core/tools/unmoved_modules.md" in scanned
    assert any(path.name == "SKILL.md" for path in scanned)
    assert [path for path in scanned if REPLACED_RULING in _read(path)] == []


DOCTRINE = REPO / "core/doctrine"


def _section(path: Path, heading: str) -> str:
    """The text under `heading`, to the next heading of its level or higher, flattened."""
    text = path.read_text(encoding="utf-8")
    level = len(heading) - len(heading.lstrip("#"))
    parts = text.split(f"\n{heading}\n", 1)
    assert len(parts) == 2, f"{path.relative_to(REPO)} has no heading {heading!r}"
    return _flat(re.split(rf"\n#{{1,{level}}} ", parts[1], maxsplit=1)[0])


DOCTRINE_STRUCTURE = DOCTRINE / "governance/doctrine_structure.md"
RULING_HEADING = "## An owner's ruling changes every line it contradicts"
RULING_SENTENCE = (
    "The change that applies an owner's ruling changes, in that same change, "
    "every line the ruling contradicts."
)


def test_an_owners_ruling_changes_every_line_it_contradicts():
    section = _section(DOCTRINE_STRUCTURE, RULING_HEADING)

    assert RULING_SENTENCE in section
    assert "every line that states a rule, in `core/doctrine/`" in section
    assert "in a skill's `SKILL.md` or `prompts/`" in section
    assert "No ruling is written beside an older line as an exception to it." in section
    assert (
        "An older ruling, or a line carrying one, that a later ruling contradicts is removed "
        "and not kept beside the later one." in section
    )
    text = DOCTRINE_STRUCTURE.read_text(encoding="utf-8")
    assert text.index(RULING_HEADING) < text.index("## Doctrine change protocol")


def test_the_ruling_rule_is_stated_in_one_file():
    stating = [path for path in _files_under("core/doctrine") if RULING_SENTENCE in _read(path)]

    assert stating == [DOCTRINE_STRUCTURE]


QUEUE = REPO / "core/tools/unmoved_modules.md"


def _way_four() -> str:
    """The queue's fourth way alone, because ways 1 to 3 already hold some of its words."""
    text = QUEUE.read_text(encoding="utf-8")
    parts = text.split("\n4. It is split outright.", 1)
    assert len(parts) == 2, "the queue states no fourth way, a split"
    return _flat(parts[1].split("\nA new module goes under", 1)[0])


def test_the_queue_states_the_split_as_a_way_off_it():
    way = _way_four()

    assert "every piece" in way.lower()
    assert "under `core/tools/kensai/`" in way
    for layer in ("`domain/`", "`ports/`", "`adapters/`", "`entrypoints/`"):
        assert layer in way
    assert "`core/tools/testing/`" in way
    assert "every caller names the new path in the split's own commit" in way.lower()
    assert "nothing is left at the listed path" in way.lower()
    assert "neither a re-export nor a shell file that hands on" in way
    assert "its part's count and the total are each lowered by one" in way
    assert "A split that leaves any of the module at its listed path is not this way." in way
    assert "within the implementer's latitude" in way
    assert "A module leaves it in one of two ways, and the doctor has a third" not in _read(QUEUE)


FLOOR = DOCTRINE / "engineering/languages/developer_standards.md"
FLOW = DOCTRINE / "flow/development_flow.md"
BUDGET_HEADING = (
    "## Every file a change touches ends within its budget or smaller than at the change's base"
)


def _floor_topology_group() -> str:
    text = FLOOR.read_text(encoding="utf-8")
    return _flat(text.split("\n**Topology and layout**\n", 1)[1].split("\n**", 1)[0])


def test_the_floor_names_both_places_a_splits_pieces_go():
    """Three places: beside the split file's package, under `kensai/`, and a queued piece's."""
    group = _floor_topology_group()

    assert "The new files sit in the package that holds the split file." in group
    assert (
        "For a file already under `core/tools/kensai/`, one piece moved into a new module beside "
        "it counts as the split." in group
    )
    assert (
        "A piece of a module listed on KensaiApp's queue of unmoved modules "
        "(`<CORE>/tools/unmoved_modules.md`) goes under `core/tools/kensai/` instead: its domain "
        "logic in `domain/`, and what it needs from the old code through a port in `ports/`, with "
        "an adapter in `adapters/` that wraps the old code." in group
    )
    assert "The module stays at its listed path and on the queue" in group
    assert "that queue's fourth way" not in group
    assert "The five conditions above bind the split of every file not on the queue." in group
    assert "They do not reach a queued module's piece" in group
    assert "Moving one piece out counts as the split." in _floor_budget_group()
    assert _read(FLOOR).count("no part is added or removed") == 1


def _floor_budget_group() -> str:
    text = FLOOR.read_text(encoding="utf-8")
    return _flat(text.split("\n**One job, within a budget**\n", 1)[1].split("\n**", 1)[0])


def test_the_floor_says_a_touched_big_file_ends_the_change_smaller():
    group = _floor_budget_group()

    assert (
        "A change that touches a production file over its budget, at the change's base or once "
        "the change has landed, moves at least one piece out of it or splits it, so that the file "
        "ends the change with fewer counted lines than at the base." in group
    )
    assert "The file need not end within its budget." in group
    assert "a file the base does not hold counts as 0 lines there" in group
    assert "The size guard, which both of core's commit hooks run" in group
    assert "The guard binds whatever a product's `size_budget` setting reads." in group


def test_a_queued_modules_split_stays_within_the_implementers_latitude():
    group = _floor_topology_group()

    assert "Moving a queued module's piece is within the implementer's latitude all the same." in group


def test_the_queue_points_at_the_floor_for_a_lift():
    way = _way_four()

    assert (
        "A change that lifts one piece of a listed module out, leaving the rest at its listed "
        "path, keeps the module on the queue." in way
    )
    assert (
        "`<CORE>/doctrine/engineering/languages/developer_standards.md` § *One job, within a "
        "budget* and § *Topology and layout*." in way
    )
    queue = _read(QUEUE)
    assert "A listed module may be changed where it stands, by any commit." not in queue
    assert "A listed module over its budget is held by the size guard" in queue


def test_report_still_splits_a_touched_file():
    section = _section(FLOW, BUDGET_HEADING)

    assert (
        "where it reads `report`, a production file or a test file over budget still ends the "
        "change that touches it smaller" in section
    )


def test_the_flows_implementation_stage_names_the_queued_split():
    section = _section(FLOW, BUDGET_HEADING)
    stage_five = section.split("**Stage 5, `development-implementation`,**", 1)[1]
    stage_five = stage_five.split("**Stage 7,", 1)[0]

    assert "`developer_standards.md` § *Topology and layout* lets it" in stage_five
    assert "fourth way" not in stage_five


def test_the_flow_names_the_size_guard_beside_the_quality_step():
    section = _section(FLOW, BUDGET_HEADING)

    assert "Two things fail for size. The size guard, which both of core's commit hooks run" in section
    assert "The `code-quality` step (Stage 7q) judges by the same rule" in section
    assert "Only the `code-quality` step fails for size" not in section


PYTHON = DOCTRINE / "engineering/languages/python"
PYTHON_LAYOUT = PYTHON / "layout.md"
TWO_TREES_HEADING = "## Two trees, one set of rules"
LAYER_FOLDERS = ("`tests/unit/`", "`tests/integration/`", "`tests/e2e/`", "`tests/architecture/`")


def test_python_layout_files_kensaiapps_tests_as_a_products():
    two_trees = _section(PYTHON_LAYOUT, TWO_TREES_HEADING)

    assert "KensaiApp's own Python meets the same rules" in two_trees
    for tests_folder in (
        "`core/tools/tests/`",
        "`core/launchers/tests/`",
        "`core/mcp/tests/`",
        "`.claude/hooks/tests/`",
        "`.claude/tests/`",
    ):
        assert tests_folder in two_trees
    for layer_folder in LAYER_FOLDERS:
        assert layer_folder in two_trees
    assert "whatever language its subject is written in" in two_trees
    assert "is not filed in `tests/unit/`" in two_trees
    layout = _read(PYTHON_LAYOUT)
    for carve_out in (
        "own Python is not a product",
        "A test sits beside its subject",
        "in the same directory",
    ):
        assert carve_out not in layout


def test_python_layout_says_when_an_existing_test_moves():
    two_trees = _section(PYTHON_LAYOUT, TWO_TREES_HEADING)

    assert "in the change that alters its own file" in two_trees
    assert "alters, moves, splits or deletes its subject module" in two_trees
    assert "the production file it is named for" in two_trees
    assert "A test named for no one production file moves when its own file is altered" in two_trees
    assert (
        "A test a change neither alters nor reaches through its subject stays where it is"
        in two_trees
    )


def test_python_layout_says_what_the_moving_change_owes_a_test():
    two_trees = _section(PYTHON_LAYOUT, TWO_TREES_HEADING)

    assert "still collected by the command that collected it before the move" in two_trees
    assert "each case the change does not alter gives the result it gave before" in two_trees


def _new_file_rows() -> list[str]:
    text = PYTHON_LAYOUT.read_text(encoding="utf-8")
    section = text.split("\n## Where a new file goes\n", 1)[1].split("\n## ", 1)[0]
    rows = [line for line in section.splitlines() if line.startswith("|")]
    assert rows, "layout.md has no table of where a new file goes"
    return rows


def test_a_new_module_goes_where_the_queue_sends_it():
    rows = " ".join(_new_file_rows())

    assert "`core/tools/kensai/`" in rows
    assert "`core/tools/testing/`" in rows
    assert "`core/tools/unmoved_modules.md`" in rows
    assert "`.claude/settings.json`" in rows
    split_row = next(row for row in _new_file_rows() if row.startswith("| A file split"))
    assert "goes where `developer_standards.md` § *Topology and layout* sends it" in split_row
    assert "fourth way" not in split_row
    old_places = ("`core/tools/<module>.py`", "`core/tools/<package>/`", ".claude/hooks/<hook>")
    for forbidden in old_places:
        assert forbidden not in rows


def test_a_test_file_whose_name_is_taken_adds_its_subjects_folder():
    naming = _section(PYTHON_LAYOUT, "## Naming")

    assert "`test_<folder>_<subject-basename>.py`" in naming


def test_a_test_not_yet_moved_is_still_a_test_file():
    budget = _section(PYTHON / "conventions.md", "## File and function budget")

    for name in ("`tests/`", "`test_*.py`", "`conftest.py`"):
        assert name in budget
    assert "not yet moved there from beside its module" in budget
    assert "beside its subject" not in budget


def test_the_python_port_rule_is_not_kensaiapps_own():
    conventions = _read(PYTHON / "conventions.md")

    for carve_out in (
        "House code, which no gate type-checks",
        "what this corpus states, outside that scope",
        "which is not a product's entity layer",
    ):
        assert carve_out not in conventions
    assert "**A port is a plain class, never `typing.Protocol`.**" in conventions


SHELL_TESTING = DOCTRINE / "engineering/languages/shell/testing.md"
STRUCTURE_MAP = DOCTRINE / "setup/kensaiapp_structure.md"


def test_the_shell_tiers_follow_the_folders():
    text = SHELL_TESTING.read_text(encoding="utf-8")
    tier_lines = [line for line in text.splitlines() if line.startswith("Tier folders:")]

    assert len(tier_lines) == 1, tier_lines
    for folder in ("`tests/integration/`", "`tests/e2e/`", "`tests/architecture/`"):
        assert folder in tier_lines[0]
    assert "none of the three tiers follows the folders" not in _read(SHELL_TESTING)


def test_a_sourced_librarys_suite_is_layer_two_because_it_starts_bash():
    layers = _section(SHELL_TESTING, "## The layers, and where shell actually lands")

    layer_one = layers.split("| 1 — Unit |", 1)[1].split("| 2 — Integration |", 1)[0]
    layer_two = layers.split("| 2 — Integration |", 1)[1].split("| 3 — Application |", 1)[0]
    assert "None on this host" in layer_one
    assert "a real process" in layer_one
    assert "sourced library" in layer_two
    assert "`core/tools/test_detach_watcher.py`" in layer_two
    assert "a shell file has no layer 2" not in _read(SHELL_TESTING)


def test_the_structure_map_files_a_launcher_suite_by_layer():
    heading = "### Owner-run launcher folder — `core/launchers/`, sibling of `core/tools/`"
    section = _section(STRUCTURE_MAP, heading)

    assert "`core/launchers/tests/`" in section
    assert "contract-test suite flat beside it" not in section


SKILLS = REPO / "skills"
CODE_INTEGRITY = SKILLS / "senior-engineer/.claude/skills/development-code-integrity"
IMPLEMENTATION = SKILLS / "developer/.claude/skills/development-implementation"
DESIGN = SKILLS / "architect/.claude/skills/development-design"
PLAN = SKILLS / "tech-lead/.claude/skills/development-plan"
SPLIT_SEATS = (
    CODE_INTEGRITY / "SKILL.md",
    IMPLEMENTATION / "prompts/review.md",
    DESIGN / "prompts/design.md",
)
SPLIT_STEP_HEADING = "### 0b. Split every touched file over its budget"


def test_each_seat_sends_a_queued_modules_pieces_where_the_queue_does():
    """The floor says where a moved piece goes, and each seat points there."""
    for seat in SPLIT_SEATS:
        text = _read(seat)
        assert "developer_standards.md` § *Topology and layout* sends it" in text, seat
        assert "fourth way" not in text, seat
        assert "as sibling files" not in text, seat


def test_code_integrity_never_stops_on_a_queued_modules_split():
    step = _section(CODE_INTEGRITY / "SKILL.md", SPLIT_STEP_HEADING)

    assert "A piece moved out of a queued module is not judged by them and is never a STOP" in step
    assert "every caller of the piece names its new path in the split's own commit" in step
    assert "A split of a file not on the queue of unmoved modules meets the five conditions" in step


def test_code_integrity_moves_a_splits_tests_to_their_layer_folder():
    step = _section(CODE_INTEGRITY / "SKILL.md", SPLIT_STEP_HEADING)

    assert (
        "A test the split alters, or whose subject module it splits, moves to its layer's folder "
        "in the same commit" in step
    )
    assert (
        "A test changes only by moving: each moved piece's tests move into the test file that "
        "mirrors the piece's new file, in the split's commit, with every assertion unchanged" in step
    )


def test_boundaries_does_not_read_a_queued_split_as_adding_a_module():
    review = (IMPLEMENTATION / "prompts/review.md").read_text(encoding="utf-8")
    boundaries = next(
        line for line in review.splitlines() if line.startswith("**Boundaries (")
    )

    assert (
        "Nor is a queued module's split, which places each moved piece where "
        "`developer_standards.md` § *Topology and layout* sends it and renames every caller of the "
        "piece." in boundaries
    )


def test_the_developer_never_hands_a_queued_split_to_the_architect():
    review = (IMPLEMENTATION / "prompts/review.md").read_text(encoding="utf-8")
    split_row = next(
        line for line in review.splitlines() if line.startswith("| A file split in any")
    )

    assert "**A split of a file not on the queue that breaks a condition" in split_row
    assert "A queued module's split is never logged as a case for the architect" in split_row
    assert "never deferred" in split_row


# Each phrase sits only in a line that held KensaiApp's code to a rule no product has.
EXCEPTION_PHRASES = (
    "beside its subject",
    "beside the split file",
    "on this host, none of the three tiers",
    "own Python is not a product",
)


def _guides() -> list[Path]:
    """The guides CP-2536 names: `core/doctrine/`, the queue and four delivery skills."""
    guides = [*sorted(DOCTRINE.rglob("*.md")), QUEUE]
    for skill in (DESIGN, PLAN, IMPLEMENTATION, CODE_INTEGRITY):
        guides.append(skill / "SKILL.md")
        guides.extend(sorted((skill / "prompts").rglob("*.md")))
    return guides


def test_no_guide_line_keeps_kensaiapps_exception():
    guides = _guides()

    assert PYTHON_LAYOUT in guides
    assert QUEUE in guides
    assert all(seat in guides for seat in SPLIT_SEATS)
    assert [
        (str(guide.relative_to(REPO)), phrase)
        for guide in guides
        for phrase in EXCEPTION_PHRASES
        if phrase in _read(guide)
    ] == []


# The lines below were added by code integrity: each pins a line this change corrected that no
# test above reads (`tl_instruction.md`, its corrections owed and Task 8; `change_design.md` §2).


def test_the_exception_base_rule_is_not_kensaiapps_own():
    errors = _read(PYTHON / "errors_logging.md")

    assert "The base class is the narrowest one that is still true." in errors
    assert "Code whose records chose a single named base follows that record" in errors
    for carve_out in ("for the house's own tools — not a product", "does not get that choice"):
        assert carve_out not in errors


QUEUED_SPLIT_KEEPS_NO_RE_EXPORT = (
    "A queued module's split keeps no re-export: every caller names the new path "
    "(`<CORE>/tools/unmoved_modules.md`)."
)


def test_the_plan_and_the_relocation_lane_send_a_queued_split_where_the_queue_does():
    plan = _read(PLAN / "prompts/plan.md")
    build = _read(IMPLEMENTATION / "prompts/build.md")
    template = _read(PLAN / "references/tl_instruction_template.md")

    assert (
        "Each moved piece goes where "
        "`<CORE>/doctrine/engineering/languages/developer_standards.md` § *Topology and layout* "
        "sends it." in plan
    )
    assert "fourth way" not in plan
    assert QUEUED_SPLIT_KEEPS_NO_RE_EXPORT in build
    assert QUEUED_SPLIT_KEEPS_NO_RE_EXPORT in template


def test_the_plan_template_files_a_test_in_its_layer_folder():
    template = _read(PLAN / "references/tl_instruction_template.md")

    assert "tests/ unit/ test_<module>.py" in template
    assert "`tests/unit/test_<module>.py`" in template
    assert "`tests/test_<module>.py`" not in template
    assert "tests/ __init__.py" not in template


SKELETON_README = REPO / "core/templates/skeleton-templates/python/README.md"


def test_the_python_skeleton_readme_rests_on_no_carve_out():
    readme = _read(SKELETON_README)
    layout = _read(PYTHON_LAYOUT).replace("**", "")
    quoted = (
        "A managed product gets its package shape from `arch_defaults.md` § Package Structure — "
        "which is language-agnostic, so it is the body and not the Python overlay"
    )

    for carve_out in ("tests beside their subject", "not a product", "`layout.md:"):
        assert carve_out not in readme
    assert f"*\"{quoted}\"*" in readme
    assert quoted in layout


def _unquoted(path: Path) -> str:
    """`path` flattened, with each line's blockquote marker dropped so a quoted note matches."""
    return _flat(re.sub(r"(?m)^> ?", "", path.read_text(encoding="utf-8")))


def test_the_structure_map_places_a_hook_and_a_tools_test_as_a_products():
    structure = _unquoted(STRUCTURE_MAP)

    assert (
        "A hook added from now on has its module where the Python packet's `layout.md` "
        "§ *Where a new file goes* puts a new hook's" in structure
    )
    assert "not in the tool's own suite under `core/`" in structure
    assert "The test of the tool stays in that suite, in its layer's folder" in structure
    for carve_out in ("not beside the tool it exercises", "The test of the tool stays beside it"):
        assert carve_out not in structure


LANGUAGES = DOCTRINE / "engineering/languages"
REGISTERED_LANGUAGES = {"javascript", "python", "rust", "shell", "swift", "typescript"}
BUDGET_SECTION_HEADING = "## File and function budget"
SIZE_SETTING = (
    'Where the product\'s `code-quality.json` sets `"size_budget": "fail"`,'
)
TOUCHED_FAILS = (
    "fails the step when the change touched it and left it with no fewer counted lines than at "
    "the change's base."
)


def _listed(file: str) -> str:
    return (
        f"A {file} over its budget that the change did not touch is listed without failing, and "
        f'so is every {file} over its budget where the setting is `"report"`.'
    )


def _each_guide(name: str) -> dict[str, Path]:
    """Every language's `name`, found on disk and checked against the six registered."""
    guides = {path.parent.name: path for path in sorted(LANGUAGES.glob(f"*/{name}"))}
    assert set(guides) == REGISTERED_LANGUAGES
    return guides


def _size_guard_sentence(files: str) -> str:
    return (
        "Whatever the setting reads, the size guard, which both of core's commit hooks run, "
        f"refuses a commit that touches {files} over its budget and does not leave it with "
        "fewer counted lines than at its base"
    )


def test_each_language_budget_section_names_the_size_guard_beside_the_setting():
    expected = (
        f"{SIZE_SETTING} a production file over its file budget, or a test file over its test "
        f"file budget, {TOUCHED_FAILS} {_listed('file')} Whatever the setting reads, the size "
        "guard, which both of core's commit hooks run, refuses a commit that changes a "
        "production file or a test file and leaves it over its budget with no fewer counted "
        "lines than at its base. The rule it holds a commit to, and what the "
        "base is, are `developer_standards.md` § *One job, within a budget*. A function over its "
        "budget fails nothing."
    )

    for language, path in _each_guide("conventions.md").items():
        assert expected in _section(path, BUDGET_SECTION_HEADING), language


def test_each_measured_not_gated_section_names_the_size_guard_beside_the_setting():
    for language, path in _each_guide("quality_gates.md").items():
        text = path.read_text(encoding="utf-8")
        heading = re.search(r"^## Measured, not gated.*$", text, re.MULTILINE)
        assert heading, language
        shell = language == "shell"
        file = "production Shell file" if shell else "production file"
        test_file = "Shell test file" if shell else "test file"
        expected = (
            f"{SIZE_SETTING} a {file} over its file budget, or a {test_file} over its test "
            "file budget (`conventions.md` § *File and function budget*), "
            f"{TOUCHED_FAILS} {_listed('Shell file' if shell else 'file')} "
            f"{_size_guard_sentence(f'a {file} or a {test_file}')} "
            "(`<CORE>/doctrine/engineering/languages/developer_standards.md` § *One job, within a "
            "budget*)."
        )

        assert expected in _section(path, heading.group(0)), language


def test_no_language_guide_says_a_conventions_rule_fails_no_command():
    guides = {language: _read(path) for language, path in _each_guide("quality_gates.md").items()}

    assert [language for language, text in guides.items() if "fails no command" in text] == []
    assert (
        "**So every rule in `conventions.md` except the two file budgets is reader-applied.** "
        "None of the others is a gate, and no command refuses a change for breaking one of them. "
        "The two file budgets, a production file's and a test file's, can each fail the "
        "`code-quality` step and refuse a commit through the size guard, as § *Measured, not "
        "gated* says." in guides["python"]
    )
    assert (
        "**So every style rule in `conventions.md` is reader-applied.** None of them is a gate, "
        "and no command refuses a change for breaking one of them. The two file budgets in the "
        "same file, a production file's and a test file's, are held by more than a reader: each "
        "can fail the `code-quality` step and refuse a commit through the size guard, as § "
        "*Measured, not gated* says." in guides["javascript"]
    )
    assert (
        "Every rule in `conventions.md` except the two file budgets, a production file's and a "
        "test file's, remains reader-applied. Either budget fails a build through the "
        '`code-quality` step where the product\'s `code-quality.json` sets `"size_budget": '
        '"fail"` and the change left the file over it with no fewer counted lines than at the '
        "change's base, and refuses a commit through the size guard whatever the setting reads "
        "(§ *Measured, not gated — ShellCheck and ShellMetrics*)." in guides["shell"]
    )


def test_no_conventions_opening_says_no_tool_holds_the_file_budget():
    openings = {
        language: _flat(path.read_text(encoding="utf-8").split("\n## ", 1)[0])
        for language, path in _each_guide("conventions.md").items()
    }

    for language in ("javascript", "python", "shell"):
        assert (
            "Nothing in this file but the file budget (§ *File and function budget*) is enforced "
            "by a tool" in openings[language]
        ), language
    assert (
        "Every rule here but the file budget (§ *File and function budget*) is one a reader "
        "applies" in openings["rust"]
    )
