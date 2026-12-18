"""The shared item lines every reader of a seed's checklist items is tested against.

Six forms are copied as written from sealed seeds, which are never modified, and each is marked as
copied. None names the seed it came from: a file under the core names no seed and no product, which
`core/tools/check_vendor_neutrality.py` holds. An instance's own check, in its `system/tests/`,
finds each copy, whole, in a sealed seed its git tracks. One item for each way an item is malformed is
written for the set and marked as such. What the grammar reads out of each is written here by hand,
not computed.
"""

from __future__ import annotations

from dataclasses import dataclass

from kensai.domain.seed_items import Malformation, Tick

__version__ = "1.0.1"

__all__ = ["COPIED_FROM_A_SEALED_SEED", "SHARED_ITEMS", "WRITTEN_FOR_THE_SET", "SharedItem"]

COPIED_FROM_A_SEALED_SEED = "copied from a sealed seed"
WRITTEN_FOR_THE_SET = "written for the set"


@dataclass(frozen=True)
class SharedItem:
    """One item's lines and what the grammar reads out of them."""

    source: str
    """`COPIED_FROM_A_SEALED_SEED` or `WRITTEN_FOR_THE_SET`."""
    text: str
    """The item's lines as written, to be placed after a `## Stations` heading."""
    tick: Tick | None
    name: str
    slug: str | None
    clause: str | None
    note: str | None = None
    malformations: tuple[Malformation, ...] = ()


_WRAPPED = SharedItem(
    source=COPIED_FROM_A_SEALED_SEED,
    text="\n".join([
        "- [x] `the-stack-is-audited` — a blind subagent reads the skill and the doctrine it"
        " cites, findings",
        "      fixed before the merge.",
    ]),
    tick=Tick.TICKED,
    name="`the-stack-is-audited`",
    slug="the-stack-is-audited",
    clause=(
        "a blind subagent reads the skill and the doctrine it cites, findings fixed before the "
        "merge."
    ),
)

_BOLD_NAME = SharedItem(
    source=COPIED_FROM_A_SEALED_SEED,
    text="\n".join([
        "- [ ] **Decide skill vs. tool** — one call, grounded in what `set_core.py` actually is"
        " (a mechanically",
        "  invoked path-resolver) and Anthropic's skill conventions (a skill has a `SKILL.md`;"
        " scripts live under",
        "  `scripts/`).",
    ]),
    tick=Tick.OPEN,
    name="**Decide skill vs. tool**",
    slug=None,
    clause=(
        "one call, grounded in what `set_core.py` actually is (a mechanically invoked "
        "path-resolver) and Anthropic's skill conventions (a skill has a `SKILL.md`; scripts live "
        "under `scripts/`)."
    ),
)

_NOTE_LINES = [
    "  > **When this station is reached, check what the round left behind.** A PRD round settles",
    "  > product questions, but it can also surface work that is *not* a PRD question — a"
    " condition",
    "  > deferred from a ratification, a gap someone chose to defer, product work the round"
    " revealed.",
    "  > That does not belong in the PRD's companion file and it is not carried by this seed."
    " Seed it",
    "  > as **its own file** in this seedbed, so it survives the round that found it.",
]

_NUMBERED_BOLD_NAME = SharedItem(
    source=COPIED_FROM_A_SEALED_SEED,
    text="\n".join([
        "- [ ] 1. **product-prd** — author launchers's PRD, the product source of truth: what it"
        " is, who",
        "  it is for, the problem it removes, what success looks like, what is out of scope."
        " Lands at",
        "  `<product>/docs/PRD.md` (CPO). Run it through",
        "  `<CORE>/launchers/skill/launcher.sh product-prd launchers`.",
        "",
        *_NOTE_LINES,
    ]),
    tick=Tick.OPEN,
    name="1. **product-prd**",
    slug="product-prd",
    clause=(
        "author launchers's PRD, the product source of truth: what it is, who it is for, the "
        "problem it removes, what success looks like, what is out of scope. Lands at "
        "`<product>/docs/PRD.md` (CPO). Run it through "
        "`<CORE>/launchers/skill/launcher.sh product-prd launchers`."
    ),
    note="\n".join(_NOTE_LINES),
)

_NOTE_AFTER_A_BLANK = SharedItem(
    source=COPIED_FROM_A_SEALED_SEED,
    text="\n".join([
        "- [x] 1. **product-prd** — author mcp's PRD, the product source of truth: what it is,"
        " who",
        "  it is for, the problem it removes, what success looks like, what is out of scope."
        " Lands at",
        "  `<product>/docs/PRD.md` (CPO). Run it through",
        "  `<CORE>/launchers/skill/launcher.sh product-prd mcp`.",
        "",
        *_NOTE_LINES,
    ]),
    tick=Tick.TICKED,
    name="1. **product-prd**",
    slug="product-prd",
    clause=(
        "author mcp's PRD, the product source of truth: what it is, who it is for, the problem "
        "it removes, what success looks like, what is out of scope. Lands at "
        "`<product>/docs/PRD.md` (CPO). Run it through "
        "`<CORE>/launchers/skill/launcher.sh product-prd mcp`."
    ),
    note="\n".join(_NOTE_LINES),
)

_DASH_ENDS_THE_LINE = SharedItem(
    source=COPIED_FROM_A_SEALED_SEED,
    text="\n".join([
        "- [x] **Audit all `skill-*` skills and `scripts/` folders** for cross-skill hardcoded"
        " script reaches —",
        "  done by the 2026-07-06 pre-flight full sweep (result above): exactly the two reaches"
        " into `skill-evals`,",
        "  nothing else.",
    ]),
    tick=Tick.TICKED,
    name=(
        "**Audit all `skill-*` skills and `scripts/` folders** for cross-skill hardcoded script "
        "reaches"
    ),
    slug=None,
    clause=(
        "done by the 2026-07-06 pre-flight full sweep (result above): exactly the two reaches "
        "into `skill-evals`, nothing else."
    ),
)

_WITHDRAWN = SharedItem(
    source=COPIED_FROM_A_SEALED_SEED,
    text="\n".join([
        "- [~] `the-rule-reaches-the-fleets-own-code` — **removed as no longer wanted,"
        " 2026-09-02.** It proposed",
        "      one door: `task_map.md` stops saying *a product's*, or gains a sibling row to"
        " `arch_defaults.md`.",
        "      Another door already delivers what it was for. `task_map.md:74`, *\"Write, fix,"
        " or review code — in",
        "      any language, before knowing which\"*, routes to `languages/README.md`, whose"
        " registry reaches the",
        "      Python packet, whose router sends Conventions to `conventions.md` — a file that"
        " names",
        "      `core/tools/`, `core/launchers/` and `.claude/hooks/` as its own subject"
        " (`:11-12`) and now",
        "      carries the rule (`:77`). So a session writing a fleet tool reaches the rule"
        " through a row that",
        "      already exists, which is the outcome this item wanted. `arch_defaults.md`'s row"
        " stays scoped to a",
        "      product's records, correctly — that file is the Principal Architect's (`:7`).",
    ]),
    tick=Tick.WITHDRAWN,
    name="`the-rule-reaches-the-fleets-own-code`",
    slug="the-rule-reaches-the-fleets-own-code",
    clause=(
        "**removed as no longer wanted, 2026-09-02.** It proposed one door: `task_map.md` stops "
        "saying *a product's*, or gains a sibling row to `arch_defaults.md`. Another door already "
        "delivers what it was for. `task_map.md:74`, *\"Write, fix, or review code — in any "
        "language, before knowing which\"*, routes to `languages/README.md`, whose registry "
        "reaches the Python packet, whose router sends Conventions to `conventions.md` — a file "
        "that names `core/tools/`, `core/launchers/` and `.claude/hooks/` as its own subject "
        "(`:11-12`) and now carries the rule (`:77`). So a session writing a fleet tool reaches "
        "the rule through a row that already exists, which is the outcome this item wanted. "
        "`arch_defaults.md`'s row stays scoped to a product's records, correctly — that file is "
        "the Principal Architect's (`:7`)."
    ),
)


def _written(
    text: str,
    case: Malformation,
    *,
    name: str,
    slug: str | None,
    clause: str | None,
    tick: Tick | None = Tick.OPEN,
) -> SharedItem:
    return SharedItem(
        source=WRITTEN_FOR_THE_SET,
        text=text,
        tick=tick,
        name=name,
        slug=slug,
        clause=clause,
        malformations=(case,),
    )


SHARED_ITEMS: tuple[SharedItem, ...] = (
    _WRAPPED,
    _BOLD_NAME,
    _NUMBERED_BOLD_NAME,
    _NOTE_AFTER_A_BLANK,
    _DASH_ENDS_THE_LINE,
    _WITHDRAWN,
    _written(
        "- [X] done-one — clause", Malformation.UNKNOWN_BOX,
        name="done-one", slug="done-one", clause="clause", tick=None,
    ),
    _written("- [ ]", Malformation.NOTHING_AFTER_BOX, name="", slug=None, clause=None),
    _written(
        "- [x]done-one — clause", Malformation.NO_SPACE_AFTER_BOX,
        name="done-one", slug="done-one", clause="clause", tick=Tick.TICKED,
    ),
    _written(
        "- [ ] — a clause with no name", Malformation.NO_NAME,
        name="", slug=None, clause="a clause with no name",
    ),
    _written(
        "- [ ] next-one —", Malformation.NO_CLAUSE,
        name="next-one", slug="next-one", clause="",
    ),
    _written(
        "* [ ] next-one — clause", Malformation.OTHER_MARKER,
        name="next-one", slug="next-one", clause="clause",
    ),
)
