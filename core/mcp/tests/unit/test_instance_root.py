"""Tests for instance_root: the nearest instance root at or above a folder."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

from kensai_mcp.adapters.journey import DiskInstanceRootMarks
from kensai_mcp.domain.journey.instance_root import nearest_instance_root
from kensai_mcp.ports.journey import InstanceRootMarks


def _marks(marked: set[Path]):
    """A checked mock of the port that calls exactly the folders in `marked` instance roots."""
    marks = create_autospec(InstanceRootMarks, spec_set=True, instance=True)
    marks.is_instance_root.side_effect = lambda folder: folder in marked
    return marks


def test_a_marked_start_returns_itself_and_asks_for_no_folder_above():
    start = Path("/work/checkout")
    marks = _marks({start})

    assert nearest_instance_root(start, marks) == start
    assert marks.mock_calls == [call.is_instance_root(start)]


def test_an_unmarked_start_returns_the_first_marked_folder_above_and_asks_for_none_beyond():
    start = Path("/work/checkout/system/projects/demo")
    marks = _marks({Path("/work/checkout"), Path("/work")})

    assert nearest_instance_root(start, marks) == Path("/work/checkout")
    assert marks.mock_calls == [
        call.is_instance_root(start),
        call.is_instance_root(Path("/work/checkout/system/projects")),
        call.is_instance_root(Path("/work/checkout/system")),
        call.is_instance_root(Path("/work/checkout")),
    ]


def test_no_marked_folder_returns_none():
    marks = _marks(set())

    assert nearest_instance_root(Path("/work/checkout/system"), marks) is None


def test_start_equal_to_the_filesystem_root_with_no_mark_returns_none():
    marks = _marks(set())

    assert nearest_instance_root(Path("/"), marks) is None
    assert marks.mock_calls == [call.is_instance_root(Path("/"))]


def test_the_folder_returned_is_a_parent_of_the_start_as_written_and_never_canonicalized(tmp_path):
    real = tmp_path / "real"
    (real / "inner").mkdir(parents=True)
    link = tmp_path / "link"
    link.symlink_to(real, target_is_directory=True)
    start = link / "inner"
    marks = _marks({link})

    found = nearest_instance_root(start, marks)

    assert found == link
    assert found != real
    assert str(found) == str(link)


def _instance(folder: Path) -> Path:
    (folder / "system" / "projects").mkdir(parents=True)
    (folder / "AGENTS.md").write_text("# agents\n", encoding="utf-8")
    return folder


def test_from_inside_a_change_worktree_the_nearest_root_is_the_worktree(tmp_path):
    checkout = _instance(tmp_path / "checkout")
    worktree = _instance(checkout / ".worktrees" / "2026-11-21_a-change")

    found = nearest_instance_root(worktree / "system" / "projects", DiskInstanceRootMarks())

    assert found == worktree


def test_from_the_folder_that_holds_the_worktrees_the_nearest_root_is_the_main_checkout(tmp_path):
    checkout = _instance(tmp_path / "checkout")
    _instance(checkout / ".worktrees" / "2026-11-21_a-change")

    found = nearest_instance_root(checkout / ".worktrees", DiskInstanceRootMarks())

    assert found == checkout
