"""The spec's two tables as data, and the skill's printed text over its own committed files.

PIECES is the CP-2808 table: each piece of the closing commit's section by the opening words of one
of its lines, the phases whose output carries it, and the name it is kept under in `SKILL.md`.
ROWS is the CP-2814 table: each pointer by the words it has after the move and the file that holds
them, with the phase whose output (or `SKILL.md`) holds the text it leads to.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.phase_prompts import Phase
from kensai.entrypoints.phase_prompt import Printed, printed_text, read_prompt_bytes

REPO = Path(__file__).resolve().parents[3]
CORE = REPO / "core"
SKILL_DIR = REPO / "skills" / "developer" / ".claude" / "skills" / "development-implementation"
SKILL_MD = SKILL_DIR / "SKILL.md"
SOURCE = SKILL_DIR / "prompts" / "closing_commit.md"
BASE_SECTION = CORE / "tools" / "tests" / "fixtures" / "closing_commit" / "base_section.md"
ALL_PHASES = tuple(phase.value for phase in Phase)

# (number, the opening words of one of the piece's lines, the phases that carry it, kept name)
PIECES = [
    (1, "1. Make the closing commit.", ("close",), None),
    (2, "**One language block.**", ("pause", "close"), None),
    (3, "**Which `Language resolution:` line stands** in a pause",
     ("review", "pause", "close"), None),
    (4, "**The seal refuses a branch that does not carry it.**", ("close",), None),
    (5, "Commit it through the shared builder", ("pause", "close"), None),
    (6, "- **Subject:** `developer: <key> — implementation complete`", ("close",), None),
    (7, "Deferred: task <N> — <the blocked case>", ("deferral", "pause", "close"), None),
    (8, "Run: <name>", ("pause", "close"), None),
    (9, "- <concern> → no saved clause", ("review", "pause", "close"), None),
    (10, "- Cases added beyond the instruction: <n>", ("review", "pause", "close"), None),
    (11, "- Rule discrimination (task N)", ("review", "build", "pause", "close"), None),
    (12, "- Task N blocked — command:", ("review", "deferral", "build", "pause", "close"), None),
    (13, "Skills run this session:", ("close",), None),
    (14, "The builder derives `Role:` from `--actor`", ("review", "close"), "directional"),
    (15, "The `Deferred:` lines are bare lines", ("deferral", "pause", "close"), None),
    (16, "The `Developer Review Notes` block is the developer's analog", ("close",), None),
    (17, "**Before the builder call, ask the chain the verdict", ("build", "close"), None),
    (18, "`<instance-repo>` is the main checkout — the `instance_repo`",
     ("ask-qa", "ask-architect", "build", "close"), "instance-repo"),
    (19, "**Read the marker back where the chain will look for it", ("close",), None),
    (20, "**A halt reads back its report instead of a marker.**", ("review", "close"),
     "halt-read-back"),
    (21, "Then run `git -C", ("close",), "tree-check"),
    (22, "**No routing.**", ("close",), "no-routing"),
]
RECORD_KEYS = [key for number, key, _, _ in PIECES if 7 <= number <= 13]
KEPT = {name: key for _, key, _, name in PIECES if name}

# CP-2817: the one change of words — piece 20 gives the halt's check command whole.
CP_2817 = (
    "the same `log -1 … --grep='<key> — implementation complete' --format='%H'`",
    "`git -C \"<instance-repo>/.worktrees/<key>\" log -1 main..<key> "
    "--grep='<key> — implementation complete' --format='%H'`",
)

# Where each piece of the section opens, in base order, and the piece's number in PIECES — or, for a
# line that table does not number, the phases the design gives it. A piece another one interrupts
# opens twice: the record's notes run on after the blocked-task line.
_TEMPLATE_PHASES = ("review", "deferral", "build", "pause", "close")
SECTION_OPENINGS = [
    ("### The closing commit", _TEMPLATE_PHASES),
    ("1. Make the closing commit.", 1),
    ("**One language block.**", 2),
    ("**Which `Language resolution:` line stands** in a pause", 3),
    ("**The seal refuses a branch that does not carry it.**", 4),
    ("Commit it through the shared builder", 5),
    ("- **Subject:**", 6),
    ("- **Body:**", _TEMPLATE_PHASES),
    ("Deferred: task <N> — <the blocked case>", 7),
    ("Run: <name>", 8),
    ("Language resolution:", 9),
    ("Step 1b review:", 10),
    ("Developer Review Notes (vs tl_instruction.md):", 11),
    ("- Task N blocked — command:", 12),
    ("- Task N review (lane c)", 11),
    ("Skills run this session:", 13),
    ("The builder derives `Role:` from `--actor`", 14),
    ("The `Deferred:` lines are bare lines", 15),
    ("The `Developer Review Notes` block is the developer's analog", 16),
    ("#### Ask the chain before the marker is committed", ("build", "close")),
    ("**Before the builder call, ask the chain the verdict", 17),
    ("`<instance-repo>` is the main checkout", 18),
    ("The check reads the product path off the card", 17),
    ("#### Exit — read the marker back, then check the trees", ("close",)),
    ("**Read the marker back where the chain will look for it", 19),
    ("**A halt reads back its report instead of a marker.**", 20),
    ("Then run `git -C", 21),
    ("**No routing.**", 22),
]

# (letter, [(file under the skill folder, the pointer's words after the move, how often they stand
#  there)], the places its readers have, the opening words of the lines it leads to)
CLOSING = "§ *The closing commit* of this prompt"
STANDS = "**Which `Language resolution:` line stands**"


def _keys(*numbers: int) -> list[str]:
    return [key for number, key, _, _ in PIECES if number in numbers]


ROWS = [
    ("a", [("SKILL.md", "the `review` prompt's § *The closing commit*", 1),
           ("prompts/review.md", CLOSING, 6)], ("review",), _keys(9, 10)),
    ("b", [("SKILL.md", STANDS + ", in the `review`, `pause` and `close` prompts", 1),
           ("prompts/review.md", f"{CLOSING}, {STANDS}", 2)],
     ("review", "pause", "close"), _keys(3)),
    ("c", [("prompts/review.md", "the template in " + CLOSING, 1)], ("review",), _keys(11)),
    ("d", [("prompts/build.md", "(" + CLOSING + ")", 3),
           ("prompts/build.md", "the template line in " + CLOSING, 2),
           ("prompts/build.md", f"({CLOSING}, the `Rule discrimination` entries)", 1)],
     ("build",), _keys(11)),
    ("e", [("SKILL.md", "the template line in the `build` prompt's § *The closing commit*", 1),
           ("SKILL.md",
            "the `build` prompt's § *Ask the chain before the marker is committed*", 1)],
     ("build",), _keys(11, 17)),
    ("f", [("prompts/deferral.md", CLOSING, 1)], ("deferral",), _keys(7, 12, 15)),
    ("g", [("SKILL.md", "Step 3's marker (the `pause` prompt's § *The closing commit*)", 1)],
     ("pause",), _keys(5)),
    ("h", [("SKILL.md", "in Step 3's shape (the `pause` prompt's § *The closing commit*)", 1),
           ("SKILL.md", "the `pause` prompt's § *The closing commit*, **One language block**; its "
                        f"lines are {STANDS}", 1)],
     ("pause",), _keys(2, 3, 7, 8, 9, 10, 11, 15)),
    ("i", [("SKILL.md", "§ *A halt's read-back*", 2)], ("SKILL.md",), _keys(20, 21)),
    ("j", [("SKILL.md", "### The directional trailer", 1)], ("SKILL.md", "review"), _keys(14)),
    ("k", [("prompts/ask_qa.md", "<!-- closing commit text -->", 1),
           ("prompts/ask_architect.md", "<!-- closing commit text -->", 1)],
     ("ask-qa", "ask-architect"), _keys(18)),
    ("l", [("SKILL.md", "<!-- closing text: instance-repo -->", 1)], ("SKILL.md",), _keys(18)),
    ("m", [("SKILL.md", "its form comes with the close", 3),
           ("SKILL.md", "the close's § *Exit*", 2),
           ("SKILL.md", "the close's § *Ask the chain before the marker is committed*", 1)],
     ("close",), _keys(1, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 17, 19)),
    ("n", [("prompts/close.md", CLOSING, 4), ("prompts/close.md", f"{CLOSING}, {STANDS}", 2),
           ("prompts/close.md", f"**One language block** ({CLOSING})", 1),
           ("prompts/close.md", "§ *Exit* of this prompt", 1),
           ("prompts/closing_commit.md", f"({STANDS}, above)", 1),
           ("prompts/closing_commit.md", "in § *The closing commit*", 1)],
     ("close",), _keys(2, 3, 7, 8, 9, 10, 11, 19)),
    ("o", [("prompts/review.md", "(`SKILL.md` § *Commit forms*)", 1)], ("SKILL.md",),
     ["with the instance worktree as `--repo`"]),
]


def file_text(relative: str) -> str:
    return (SKILL_DIR / relative).read_text()


def printed(phase: str) -> str:
    """What the phase command prints for `phase` over the skill's committed files."""
    result = printed_text(Phase(phase), CORE, read_prompt_bytes)
    assert isinstance(result, Printed), result
    return result.text.decode()


def holds(text: str, opening: str) -> bool:
    """Whether a line of `text` starts with `opening`."""
    return any(line.startswith(opening) for line in text.splitlines())


def flat(text: str) -> str:
    return " ".join(text.split())


def _section_units() -> list[str]:
    """The base's section, each fenced line alone and each paragraph with its whitespace collapsed.

    Two paragraphs hold more than one piece, and are cut where the next piece opens."""
    text = BASE_SECTION.read_text().replace(*CP_2817)
    for before, opening in (("itself. ", "The check\n"), ("\n", "- **Body:**")):
        assert text.count(before + opening) == 1, opening
        text = text.replace(before + opening, f"{before}\n\n{opening}")
    units, fenced = [], False
    for block in text.split("```"):
        lines = block.split("\n", 1)[1] if fenced else block
        units += lines.splitlines() if fenced else [flat(part) for part in lines.split("\n\n")]
        fenced = not fenced
    return [unit for unit in units if unit.strip()]


def section_by_phases() -> list[tuple[tuple[str, ...], str]]:
    """Each unit of the base's section with the phases the CP-2808 table hands it to."""
    by_number = {number: phases for number, _, phases, _ in PIECES}
    left, phases, units = list(SECTION_OPENINGS), (), []
    for unit in _section_units():
        if left and unit.startswith(left[0][0]):
            given = left.pop(0)[1]
            phases = by_number[given] if isinstance(given, int) else given
        units.append((phases, unit))
    assert not left, left[0]
    return units
