"""Layer 6 — the committed doctrine holds the import-cycle rule and the words that carry it.

WHY THIS EXISTS: the rule that the modules inside one unit form no import cycle is stated in five
doctrine files and six language guides. A rule stated once and never read again is lost the first
time a later edit deletes the sentence that carries it. These tests read the committed files and
fail, naming the file, when an anchor of the rule is missing from it.

Each anchor is a short string — a heading, a few words of a sentence, a command token — and never a
wrapped sentence, so a reflow of the prose does not fail a test and a deleted rule does. The six
language guides are found by walking the registry's folders, never from a list of six names, so a
seventh language is held to the same section the day its row lands.
"""

from __future__ import annotations

import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ENGINEERING = REPO / "core" / "doctrine" / "engineering"
LANGUAGES = ENGINEERING / "languages"
ARCH_DEFAULTS = ENGINEERING / "arch_defaults.md"
TESTING_DOCTRINE = ENGINEERING / "testing_doctrine.md"
DEVELOPER_STANDARDS = LANGUAGES / "developer_standards.md"
REGISTRY = LANGUAGES / "README.md"

CYCLE_HEADING = "## The cycle rule (layer 6)"
REQUIRED_TEST_HEADING = "### The required architecture test"

ARCH_DEFAULTS_ANCHORS = (
    "## The modules inside one unit form no import cycle",
    "## Wire and DTO types",
    "## A part is not a file",
    "form no import cycle, in every registered language",
    "This rule binds without being chosen",
    "KensaiApp's own code",
    "does not cover this rule",
    "`ports` imports nothing of `domain`",
    "named `wire`",
    "`wire` imports none of the four layers",
    "may not",
    "How a part's code is spread across its files is layout",
)

REQUIRED_TEST_ANCHORS = (
    "the test is required",
    "It is not drawn on",
    "Every forbidden edge the product's `docs/nfdr.md` § 1.2 states",
    "No import cycle among the unit's modules",
    "The list of the unit's public items",
    "The design names the test",
    "The plan carries it as a task",
    "The developer writes it",
    "The QA role does not write the required test",
    "whenever the product's `Test command:` runs",
    "naming every module of the cycle",
    "each import that closes it",
    "naming the importing module",
    "and the module it imports",
    "A file's or a function's size is not one of the three",
)

DEVELOPER_STANDARDS_ANCHORS = (
    "Breaking an import cycle inside one part is layout in every registered language",
    "whenever the cycle check fails",
    "whether or not `change_design.md` or `tl_instruction.md` says to",
    "the modules of the cycle, each import removed or moved, and where any code moved to",
    "An import cycle whose modules lie in two or more parts is topology",
    "not the implementer's to break",
    "an ask of the architect",
)

# What a guide's section is about, in every language: the words of CP-2471.
GUIDE_WORDS = ("unit", "module", "import edge", "public items", "command", "`Test command:`")

# The tool each language's guide names for the rule, keyed by its registry folder. The keys are
# checked against the registry, so a language added there fails until its tool is named here.
GUIDE_TOOLS = {
    "python": ("acyclic_siblings", "lint-imports"),
    "javascript": ("madge --circular",),
    "typescript": ("madge --circular",),
    "rust": ("cargo modules dependencies --lib --acyclic",),
    "swift": ("cyclic dependency declaration found",),
    "shell": ("tsort",),
}

SIZE_CLAUSE = re.compile(r"\b\d{3,}[- ]lines?\b|\b900\b|line limit|line budget", re.IGNORECASE)


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def section(text: str, heading: str) -> str:
    """The text under `heading`, up to the next heading of the same or a higher level."""
    level = len(heading) - len(heading.lstrip("#"))
    lines = text.splitlines()
    try:
        start = lines.index(heading)
    except ValueError:
        return ""
    body: list[str] = []
    for line in lines[start + 1:]:
        hashes = len(line) - len(line.lstrip("#"))
        if line.startswith("#") and hashes <= level and line[hashes:hashes + 1] == " ":
            break
        body.append(line)
    return "\n".join(body)


def missing_anchors(path: Path, anchors: tuple[str, ...], text: str | None = None) -> list[str]:
    """One line per anchor `path` lacks, each naming the file."""
    held = flat(path.read_text("utf-8") if text is None else text)
    return [f"{path.name}: missing {anchor!r}" for anchor in anchors if anchor not in held]


def check_arch_defaults(path: Path) -> list[str]:
    problems = missing_anchors(path, ARCH_DEFAULTS_ANCHORS)
    if "import each other" in flat(path.read_text("utf-8")):
        problems.append(f"{path.name}: still says 'import each other'")
    return problems


def registry_folders() -> list[str]:
    """The Folder column of the registry's table, read from the README."""
    table = section(REGISTRY.read_text("utf-8"), "## The language registry")
    folders = []
    for line in table.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) == 3 and re.fullmatch(r"[a-z]+", cells[1]) and cells[1] != "folder":
            folders.append(cells[1])
    return folders


def guide_section(folder: str) -> str:
    return section((LANGUAGES / folder / "testing.md").read_text("utf-8"), CYCLE_HEADING)


def guide_text(folder: str) -> str:
    """The guide's own section, and the section it points at when it says its words are another
    language's with differences (`../<folder>/testing.md`), one hop."""
    own = guide_section(folder)
    pointed = re.findall(r"\.\./([a-z]+)/testing\.md", own)
    return flat(" ".join([own, *(guide_section(other) for other in pointed)]))


def test_arch_defaults_holds_the_three_headings_and_the_binding_words():
    assert check_arch_defaults(ARCH_DEFAULTS) == []


def test_arch_defaults_no_longer_says_domain_and_ports_import_each_other():
    assert "import each other" not in flat(ARCH_DEFAULTS.read_text("utf-8"))


def test_testing_doctrine_holds_the_required_test_section():
    text = TESTING_DOCTRINE.read_text("utf-8")
    body = section(text, REQUIRED_TEST_HEADING)

    assert body, f"{TESTING_DOCTRINE.name}: no {REQUIRED_TEST_HEADING!r}"
    assert missing_anchors(TESTING_DOCTRINE, REQUIRED_TEST_ANCHORS, body) == []


def test_the_required_test_section_states_no_size_clause():
    body = section(TESTING_DOCTRINE.read_text("utf-8"), REQUIRED_TEST_HEADING)

    assert body
    assert SIZE_CLAUSE.findall(flat(body)) == []


def test_each_language_guide_holds_the_cycle_rule_section():
    problems = []
    folders = registry_folders()
    assert folders, "the registry names no language folder"
    for folder in folders:
        guide = LANGUAGES / folder / "testing.md"
        text = guide.read_text("utf-8")
        if text.splitlines().count(CYCLE_HEADING) != 1:
            problems.append(f"{folder}/{guide.name}: no single {CYCLE_HEADING!r}")
            continue
        held = guide_text(folder).lower()
        problems += [f"{folder}/{guide.name}: section lacks {word!r}"
                     for word in GUIDE_WORDS if word.lower() not in held]

    assert problems == []


def test_each_guide_names_its_tool():
    folders = registry_folders()
    assert sorted(GUIDE_TOOLS) == sorted(folders), "a registry language has no tool named here"
    problems = []
    for folder in folders:
        held = guide_text(folder)
        problems += [f"{folder}/testing.md: section lacks {tool!r}"
                     for tool in GUIDE_TOOLS[folder] if tool not in held]

    assert problems == []


def test_developer_standards_holds_both_new_bullets():
    text = DEVELOPER_STANDARDS.read_text("utf-8")
    group = text.split("**Topology and layout**", 1)

    assert len(group) == 2, f"{DEVELOPER_STANDARDS.name}: no Topology and layout group"
    assert missing_anchors(DEVELOPER_STANDARDS, DEVELOPER_STANDARDS_ANCHORS, group[1]) == []


def test_deleting_one_rule_sentence_fails_naming_the_file(tmp_path):
    text = ARCH_DEFAULTS.read_text("utf-8")
    sentence = "This rule binds without being chosen."
    assert text.count(sentence) == 1
    copy = tmp_path / ARCH_DEFAULTS.name
    copy.write_text(text.replace(sentence, ""), "utf-8")

    problems = check_arch_defaults(copy)

    assert problems and all(line.startswith("arch_defaults.md:") for line in problems)
    assert check_arch_defaults(ARCH_DEFAULTS) == []
