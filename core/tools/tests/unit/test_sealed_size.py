"""What one sealed change counts as: its files, the new ones, its lines and its kind."""

from __future__ import annotations

import pytest

from kensai.domain.sealed_sizes.size import (
    SealedSize, biggest_first, files_by_path, kind_of, outside_the_records, sealed_size)
from kensai.ports.git import FileChange

REQUEST = """\
# Change request — 2026-12-17_one

**Request:** Move it.
**Category:** refactor   <!-- set by the PM -->
**Behaviour:** preserving
**Lane:** full
"""


def edited(path: str, added: int = 1, removed: int = 1) -> FileChange:
    return FileChange(path, is_new=False, added=added, removed=removed)


def made(path: str, added: int = 1) -> FileChange:
    return FileChange(path, is_new=True, added=added, removed=0)


def of_size(key: str, files: int, lines: int = 0) -> SealedSize:
    return SealedSize("demo", key, "feature", files, 0, lines, 0)


def test_a_change_counts_its_files_its_new_files_and_its_lines():
    size = sealed_size("demo", "k", "bug", [edited("a.py", 3, 2), made("b.py", 10)])

    assert size == SealedSize("demo", "k", "bug", files=2, new_files=1, added=13, removed=2)


@pytest.mark.parametrize(
    "path",
    [
        "system/projects/demo/journey/tobiishi/trail/k/change_spec.md",
        "system/projects/demo/docs/report.md",
        "system/contexts/CONTEXT_PPM.md",
        "system/nemawashi/one.md",
        "system/shukuba/one.md",
        "system/logs/run.log",
    ],
)
def test_a_file_of_the_journey_or_the_records_is_not_counted(path):
    assert outside_the_records([edited(path), edited("core/a.py")]) == [edited("core/a.py")]


@pytest.mark.parametrize("path", ["system/loaders/pm.md", "systems/projects/a.py", "a/system/logs/b"])
def test_any_other_file_is_counted(path):
    assert outside_the_records([edited(path)]) == [edited(path)]


def test_a_file_two_merges_of_one_change_touched_counts_once():
    merged = files_by_path([made("a.py", 5), edited("a.py", 2, 1), edited("b.py")])

    assert merged == [FileChange("a.py", is_new=True, added=7, removed=1), edited("b.py")]


def test_the_kind_is_the_requests_own_labels():
    assert kind_of(REQUEST) == "refactor, preserving, full lane"


def test_a_label_the_request_lacks_is_left_out():
    assert kind_of("**Category:** bug\n**Behaviour:**\n") == "bug"


def test_a_request_with_no_label_says_so():
    assert kind_of("**Request:** Move it.\n") == "kind not stated"


def test_the_most_files_come_first_then_the_most_lines_then_the_key():
    sizes = [of_size("c", 2, 9), of_size("b", 2, 9), of_size("a", 2, 1), of_size("d", 7)]

    assert [size.key for size in biggest_first(sizes)] == ["d", "b", "c", "a"]
