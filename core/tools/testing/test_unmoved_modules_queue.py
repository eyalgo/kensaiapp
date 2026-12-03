"""Layer 6 — the queue of unmoved modules is well formed over the checkout it sits in.

The tests read the real queue file and the checkout's own files. None of them states a count, so
each module that later leaves the queue keeps them green.

The commit hook's checker judges a commit against the queue and against the commit before it. What
is held here is the structure of the file as it stands: nothing walks the working tree for modules
the queue misses, because that walk would count files git does not track.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.unmoved_modules import (
    QUEUE_PATH,
    Queue,
    is_module,
    parse_queue,
    part_of,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def the_queue() -> Queue:
    return parse_queue((REPO_ROOT / QUEUE_PATH).read_text(encoding="utf-8"))


def test_the_queue_file_has_no_structural_finding():
    """reached-when 1."""
    assert the_queue().findings == ()


def test_every_entry_is_a_module_under_its_part():
    """reached-when 1."""
    misplaced = [
        (path, part)
        for path, part in the_queue().entries
        if not is_module(path) or part is not part_of(path)
    ]

    assert misplaced == []


def test_every_entry_names_a_file_in_the_checkout():
    """reached-when 1."""
    absent = [path for path in the_queue().paths if not (REPO_ROOT / path).is_file()]

    assert absent == []


def test_the_stated_total_equals_the_number_of_entries():
    """reached-when 1."""
    queue = the_queue()

    assert queue.total == len(queue.entries)
