"""The language guides and the engineering floor state the file budget, read as committed.

WHY THIS EXISTS
    The pipeline acts on file size only because the guides say what the size is and the floor says
    what to do about it. A rule that is only prose can be deleted with every suite green, so each
    rule is pinned here against the committed file, with a parametrize id that names the guide a
    deleted sentence belonged to.

    The assertions are derived from `change_spec.md` (CP-2280 to CP-2288, CP-2300, CP-2301) of
    change 2026-12-08_the-design-splits-each-part-into-files-under-a-size-budget, never from the
    prose they read. They read committed files only, so a satellite that runs `core/` without this
    instance's projects still passes them.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[4]
LANGUAGES = REPO / "core/doctrine/engineering/languages"
FLOOR = LANGUAGES / "developer_standards.md"

GUIDES = ("python", "javascript", "typescript", "rust", "swift", "shell")

FLOOR_GROUP_ONE_JOB = "**One job, within a budget**"
FLOOR_GROUP_TOPOLOGY = "**Topology and layout**"


def _read(path: Path) -> str:
    """The committed file with every run of whitespace collapsed, so a wrapped sentence matches."""
    return re.sub(r"\s+", " ", path.read_text(encoding="utf-8"))


def _group(group_name: str) -> str:
    """The floor's text from one bold group name to the next bold group name."""
    floor = _read(FLOOR)
    assert group_name in floor, f"developer_standards.md states no group {group_name}"
    after = floor.split(group_name, 1)[1]
    return re.split(r" \*\*[A-Z][^*]+\*\* ", after, maxsplit=1)[0]


def test_the_floor_states_one_job_and_the_split_before_an_addition():
    one_job = _group(FLOOR_GROUP_ONE_JOB)

    assert "a module, a file or a package in the language's own word" in one_job
    assert "one reason to change" in one_job
    assert 'in one sentence without "and"' in one_job
    assert "over its language's budget is split" in one_job
    assert "the split comes first in the same change" in one_job
    assert "before a change adds to a production file already over budget" in one_job.lower()


def test_the_floor_separates_topology_from_layout_in_every_registered_language():
    topology = _group(FLOOR_GROUP_TOPOLOGY)

    assert "Topology is the parts, layers and packages and the edges between them" in topology
    assert "stays binding on the implementer" in topology
    assert "layout is the files inside a part" in topology
    for language in ("Python", "JavaScript", "TypeScript", "Rust", "Swift", "Shell"):
        assert language in topology, f"the latitude names no {language}"
    assert "within the implementer's latitude" in topology
    floor = _read(FLOOR)
    assert "`__init__.py` is for package initialization and public re-exports only" in floor
    assert "composition edge" in floor
    assert "one case of the latitude" in floor


def test_the_floor_states_each_of_the_five_conditions_of_a_split_that_stays_layout():
    topology = _group(FLOOR_GROUP_TOPOLOGY)

    assert "code moves only among files of one part" in topology
    assert "no import edge is added between two parts" in topology
    assert "no part is added or removed" in topology
    assert "no package is added or removed" in topology
    for package in ("Python package folder", "Cargo package", "Swift package", "npm package"):
        assert package in topology, f"the package condition names no {package}"
    assert "is still importable from where that part imports it today" in topology
    assert "A new package counts as topology" in topology
    assert "a Rust module folder counts as layout" in topology


def test_a_guide_page_reads_through_the_one_place_where_the_conditions_live():
    floor = _read(FLOOR)
    developer_standards = floor.split("## Developer Standards", 1)[1]

    assert FLOOR_GROUP_ONE_JOB in developer_standards
    assert FLOOR_GROUP_TOPOLOGY in developer_standards
    assert floor.count("no part is added or removed") == 1, "the five conditions are stated once"


BUDGET_HEADING = "## File and function budget"

# The collector each guide's own "Measured, not gated" page names for a function, and the words that
# say what that collector counts as the function's size.
FUNCTION_COLLECTOR = {
    "python": ("rust-code-analysis", "inclusive span of physical lines"),
    "javascript": ("rust-code-analysis", "inclusive span of physical lines"),
    "typescript": ("rust-code-analysis", "inclusive span of physical lines"),
    "rust": ("rust-code-analysis", "inclusive span of physical lines"),
    "swift": ("Lizard", "non-comment source lines"),
    "shell": ("ShellMetrics", "logical lines"),
}

# The path patterns each guide's test-file condition must name: the union of the locations its
# `testing.md` and `layout.md` give test code and its support files.
TEST_FILE_PATHS = {
    "python": ("`tests/`", "`test_*.py`", "`conftest.py`"),
    "javascript": ("`tests/`", "`*.test.js`"),
    "typescript": ("`tests/`", "`*.test.ts`", "`*.spec.ts`"),
    "rust": ("`tests/`", "`tests.rs`"),
    "swift": ("`Tests/`",),
    "shell": ("`tests/`",),
}

# A guide's quality-gates page keeps its measurement paragraph, and one phrase in it says what the
# step never fails on: a function's size, its complexity and a duplicated block. A production file
# over its budget is the one size that can fail it, where the product's setting says so (CP-2534).
# Shell's paragraph words it as "Neither is a gate".
MEASURED_NOT_GATED_PHRASE = {
    "python": "a duplicated block never fail a build",
    "javascript": "a duplicated block never fail a build",
    "typescript": "a duplicated block never fail a build",
    "rust": "a duplicated block never fail a build",
    "swift": "a duplicated block never fail a build",
    "shell": "Neither is a gate",
}


def _budget_section(guide: str) -> str:
    text = (LANGUAGES / guide / "conventions.md").read_text(encoding="utf-8")
    assert BUDGET_HEADING in text, f"{guide}/conventions.md states no `{BUDGET_HEADING}`"
    section = text.split(BUDGET_HEADING, 1)[1]
    return re.sub(r"\s+", " ", re.split(r"\n## ", section, maxsplit=1)[0])


@pytest.mark.parametrize("guide", GUIDES)
def test_every_guide_has_a_file_and_function_budget_section(guide):
    assert BUDGET_HEADING in (LANGUAGES / guide / "conventions.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("guide", GUIDES)
def test_every_guide_states_both_ceilings_with_the_number_itself_within_budget(guide):
    section = _budget_section(guide)

    assert "400 counted lines" in section
    assert "50 lines" in section
    assert (
        "a file or a function at the number is within budget, and one line more is over"
        in section
    )


@pytest.mark.parametrize("guide", GUIDES)
def test_every_guide_names_the_counted_line_the_function_and_the_test_file_condition(guide):
    section = _budget_section(guide)

    assert "A counted line is" in section
    assert "A function is" in section
    assert "A test file is a file whose path" in section
    assert "its content never decides" in section


@pytest.mark.parametrize("guide", GUIDES)
def test_every_guide_states_the_test_budget_and_that_test_lines_never_count_toward_production(
    guide,
):
    section = _budget_section(guide)

    assert (
        "A test file is at most 800 counted lines, counted as a production file's are, and a "
        "test file at 800 is within its budget." in section
    )
    assert "No line of test code counts toward a production file's size." in section


@pytest.mark.parametrize("guide", GUIDES)
def test_no_guide_says_a_test_file_has_no_budget(guide):
    section = _budget_section(guide)

    assert "A test file has no budget" not in section
    assert "Test lines never count" not in section


@pytest.mark.parametrize("page", ("conventions.md", "quality_gates.md"))
@pytest.mark.parametrize("guide", GUIDES)
def test_each_guides_size_guard_sentence_names_test_files(guide, page):
    text = _read(LANGUAGES / guide / page)
    files = (
        "a production Shell file or a Shell test file"
        if (guide, page) == ("shell", "quality_gates.md")
        else "a production file or a test file"
    )

    sentence = (
        f"refuses a commit that changes {files} and leaves it over its budget"
        if page == "conventions.md"
        else f"refuses a commit that touches {files} over its budget"
    )
    assert sentence in text


def test_the_quality_template_gives_the_test_budget():
    template = _read(REPO / "core/templates/code-quality/instructions.md")

    assert "Test files have no budget" not in template
    assert (
        "The command also judges each production file and each test file against its language's "
        "size budget for that kind of file." in template
    )
    assert (
        '`"size_budget": "fail"` — a production file or a test file over its size budget fails '
        "the measurement, and so does a production file whose size was not measured." in template
    )
    assert (
        '`"size_budget": "report"` — a production file or a test file over its size budget is '
        "listed in the summary and does not fail the measurement." in template
    )
    assert (
        "A test file has a size budget of its own, and the test patterns in `code-quality.json` "
        "decide which files are test files. The summary's Size budget section states each "
        "language's production file budget and test file budget, and how a file's lines are "
        "counted." in template
    )
    assert (
        'a production file or a test file is over its size budget where the setting is `"fail"`'
        in template
    )


@pytest.mark.parametrize("guide", GUIDES)
def test_every_guide_binds_a_products_files_and_kensaiapps_own_and_exempts_unregistered_languages(guide):
    section = _budget_section(guide)

    assert "every production file of this language in a product KensaiApp manages" in section
    assert "KensaiApp's own tree" in section
    assert "A file of no registered language has no budget" in section
    assert "developer_standards.md" in section


@pytest.mark.parametrize("guide", GUIDES)
def test_each_guides_counted_line_is_the_physical_line_and_its_function_is_its_collectors(guide):
    section = _budget_section(guide)
    collector, counted = FUNCTION_COLLECTOR[guide]

    assert "one physical line of the file, the count scc reports as `Lines`" in section
    assert "code, comment and blank lines alike" in section
    assert collector in section
    assert counted in section


@pytest.mark.parametrize("guide", GUIDES)
def test_each_guides_test_file_condition_names_the_paths_its_testing_and_layout_pages_give(guide):
    section = _budget_section(guide)

    for path in TEST_FILE_PATHS[guide]:
        assert path in section, f"{guide}'s test-file condition names no {path}"


@pytest.mark.parametrize("guide", GUIDES)
def test_deleting_one_guides_budget_sentence_fails_naming_that_guide(guide):
    # The failure message of every test above carries `guide` through its parametrize id, so a
    # deleted sentence is reported against the guide it was deleted from.
    section = _budget_section(guide)

    assert "400 counted lines" in section, guide


@pytest.mark.parametrize("guide", GUIDES)
def test_a_guides_measured_not_gated_paragraph_still_says_what_never_fails(guide):
    text = (LANGUAGES / guide / "quality_gates.md").read_text(encoding="utf-8")

    assert "## Measured, not gated" in text
    assert MEASURED_NOT_GATED_PHRASE[guide] in text


def _rust_testing() -> str:
    return re.sub(r"\s+", " ", (LANGUAGES / "rust/testing.md").read_text(encoding="utf-8"))


def test_rust_layer_one_is_the_child_file_declared_from_the_module():
    testing = _rust_testing()

    assert "`<module>/tests.rs`" in testing
    assert "`#[cfg(test)] mod tests;`" in testing
    assert "as a child module" in testing
    assert "private items" in testing


def test_no_line_of_the_rust_guide_places_layer_one_in_the_modules_own_file():
    testing = _rust_testing()

    assert not re.search(r"mod tests\s*\{", testing)
    assert "inside the module's own file" not in testing
    assert "inside a module file" not in testing
    assert "in the module files" not in testing


def test_the_rust_unit_command_is_still_stated():
    assert "`cargo test --locked --workspace --lib`" in _rust_testing()


def test_the_rust_guide_names_the_tests_file_among_its_test_file_paths():
    assert "`tests.rs`" in _budget_section("rust")
    assert "layer 1's child file `<module>/tests.rs`" in _budget_section("rust")


def _python_layout() -> str:
    return re.sub(r"\s+", " ", (LANGUAGES / "python/layout.md").read_text(encoding="utf-8"))


def test_python_layout_names_the_sibling_file_split_below_the_architect():
    layout = _python_layout()

    assert "A file split below the architect" in layout
    assert "`<module>_<job>.py`" in layout
    assert "in the package that holds the split file" in layout
    assert "`core/tools/unmoved_modules.md`" in layout
    assert "still importable from the module" in layout


def test_python_layout_keeps_a_new_package_a_design_decision():
    layout = _python_layout()

    assert "turning a tool into a `<package>/` is a design decision, not a split" in layout


def test_python_layout_files_a_test_in_its_layer_folder():
    layout = _python_layout()

    assert "`tests/unit/`" in layout
    assert "`tests/<layer folder>/test_<subject-basename>.py`" in layout
    assert "in the same directory" not in layout


LAYER_ONE_LOCATIONS = {
    "python": "`tests/unit/`",
    "javascript": "`tests/unit/<module>.test.js`",
    "typescript": "`tests/unit/<module>.test.ts`",
    "shell": "`tests/unit/`",
    "swift": "`Tests/<Target>UnitTests/`",
}


def _layer_one_row(guide: str) -> str:
    text = (LANGUAGES / guide / "testing.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if re.match(r"\|\s*1\s*[—-]\s*Unit", line)]
    assert rows, f"{guide}/testing.md has no layer-1 row"
    return rows[0]


def test_python_layer_one_is_tests_unit():
    assert LAYER_ONE_LOCATIONS["python"] in _layer_one_row("python")


def test_javascript_layer_one_is_tests_unit_module_test_js():
    assert LAYER_ONE_LOCATIONS["javascript"] in _layer_one_row("javascript")


def test_typescript_layer_one_is_tests_unit_module_test_ts():
    assert LAYER_ONE_LOCATIONS["typescript"] in _layer_one_row("typescript")


def test_shell_layer_one_is_tests_unit():
    text = (LANGUAGES / "shell/testing.md").read_text(encoding="utf-8")

    assert "**Layer 1 lives in `tests/unit/`" in text


def test_swift_layer_one_is_the_target_unit_tests_folder():
    assert LAYER_ONE_LOCATIONS["swift"] in _layer_one_row("swift")
