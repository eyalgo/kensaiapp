"""Layer 2 — the chain's reading of a plan, on a real change folder in a temporary instance."""

from __future__ import annotations

from pathlib import Path

from chain import Files
from chain_development import _TASK_HEADING, ChangeLayout, DiskReader, Git

KEY = "2026-12-16_a-change"
PROJECT = "demo"
CITES = "**Cites:**\n- design § 3. Layout Plan\n- spec CP-1\n- spec none — no other rule\n"

# The template's task shapes: a TDD task, a preserving relocation and a review-verified task.
PLAN = """# Tech Lead instruction

## Project layout

### Task 1: build it (`a.py`)

**Dependencies:** None
{cites}
**What to build:** a thing.

#### Behaviours to verify

- `test_a` — layer 1

#### Implement

Infer from failing tests.

### Task 2: move it (`b.py`)

**Dependencies:** Task 1
{cites}
#### Invariant gate (no new tests)

#### Implement

No new tests — TDD under green.

### Task 3: write it down (`c.md`)

**Dependencies:** None
{cites}
#### Deliverables verified by review

#### Implement

Verified by review — no test.

## TL Review Notes

- none
"""


def read(tmp_path: Path, cites: str) -> tuple[list[str], list[int] | None]:
    """The task numbers and the TDD-lane tasks the chain reads in the plan."""
    change = ChangeLayout(str(tmp_path), PROJECT, KEY)
    folder = Path(change.branch_change_folder)
    folder.mkdir(parents=True, exist_ok=True)
    text = PLAN.format(cites=cites)
    (folder / "tl_instruction.md").write_text(text, encoding="utf-8")
    reader = DiskReader(files=Files(), git=Git())
    return _TASK_HEADING.findall(text), reader.tdd_lane_tasks(change)


def test_a_plan_with_cites_blocks_reads_as_the_same_tasks(tmp_path) -> None:
    plain = read(tmp_path, "")
    citing = read(tmp_path, CITES)

    assert citing == plain == (["1", "2", "3"], [1])
