"""Layer-1 tests of the branch marker guard over a checked `GitMarkerObserver`: what the guard
judges from the answers it is handed, the package-drop rule, and a moved file read as a rename."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest

from kensai.domain.commit_builder.branch_marker_guard import (
    branch_marker_refusal,
    _is_package_submodule_marker_drop,
)
from kensai.domain.commit_builder.copy_check import CopyCheck
from kensai.domain.commit_builder.marker_observer import GitMarkerObserver


class _AnsweringIsFile:
    """A fake `is_file`: answers `holds` for every path, and records each path it was asked."""

    def __init__(self, holds: bool) -> None:
        self.holds = holds
        self.asked: list[Path] = []

    def __call__(self, path: Path) -> bool:
        self.asked.append(path)
        return self.holds


def test_package_drop_asks_for_the_modules_own_directorys_init():
    is_file = _AnsweringIsFile(holds=True)

    accepted = _is_package_submodule_marker_drop(
        Path("/repo/core/pkg/module.py"), ("python", "1.0.0"), None, is_file=is_file
    )

    assert accepted is True
    assert is_file.asked == [Path("/repo/core/pkg/__init__.py")]


def test_package_drop_is_refused_when_the_directory_holds_no_init():
    is_file = _AnsweringIsFile(holds=False)

    accepted = _is_package_submodule_marker_drop(
        Path("/repo/core/pkg/module.py"), ("python", "1.0.0"), None, is_file=is_file
    )

    assert accepted is False


@pytest.mark.parametrize(
    ("module", "before", "after"),
    [
        ("/repo/core/pkg/__init__.py", ("python", "1.0.0"), None),
        ("/repo/core/pkg/guide.md", ("frontmatter", "1.0.0"), None),
        ("/repo/core/pkg/run.sh", ("shell", "1.0.0"), None),
        ("/repo/core/pkg/module.py", ("python", "1.0.0"), ("python", "1.1.0")),
        ("/repo/core/pkg/module.py", None, ("python", "1.0.0")),
    ],
)
def test_package_drop_refuses_every_other_marker_edit_even_inside_a_package(
    module, before, after
):
    accepted = _is_package_submodule_marker_drop(
        Path(module), before, after, is_file=_AnsweringIsFile(holds=True)
    )

    assert accepted is False


# A checked mock of `GitMarkerObserver` over a repository path that does not exist: what the guard
# answers can only have come from what it was handed.

_NO_REPO = "/no/such/repository"


def _marker_observer(
    changes: list[tuple[str, str, str | None]],
    *,
    before: tuple[str, str] | None = None,
    after: tuple[str, str] | None = None,
):
    """A checked mock of the observer on a feature branch off `main` whose listing is `changes`,
    every path one of kensaiapp's, with the marker answers given."""
    observer = create_autospec(GitMarkerObserver, spec_set=True, instance=True)
    observer.current_branch.return_value = "feature"
    observer.resolves.return_value = True
    observer.merge_base.return_value = "a-merge-base"
    observer.changes.return_value = changes
    observer.is_kensaiapp_path.return_value = True
    observer.marker_at_ref.return_value = before
    observer.marker_in_tree.return_value = after
    return observer


def test_the_guard_judges_a_changed_marker_from_its_observers_answers():
    observer = _marker_observer(
        [("M", "core/versioned.py", None)],
        before=("python", "1.0.0"), after=("python", "1.1.0"),
    )

    refusal = branch_marker_refusal(_NO_REPO, "main", observer=observer)

    assert refusal is not None
    assert "  core/versioned.py: 1.0.0 -> 1.1.0" in refusal.split("\n")
    assert call.marker_at_ref(_NO_REPO, "core/versioned.py", "a-merge-base") in observer.mock_calls


@pytest.mark.parametrize(
    ("branch", "base_resolves"),
    [pytest.param("main", True, id="on-main"), pytest.param("feature", False, id="no-main")],
)
def test_the_guard_leaves_main_and_a_repository_with_no_main_alone(branch, base_resolves):
    observer = _marker_observer(
        [("M", "core/versioned.py", None)],
        before=("python", "1.0.0"), after=("python", "1.1.0"),
    )
    observer.current_branch.return_value = branch
    observer.resolves.return_value = base_resolves

    assert branch_marker_refusal(_NO_REPO, "main", observer=observer) is None
    observer.changes.assert_not_called()


def test_the_guard_asks_its_observer_whether_a_dropped_markers_folder_is_a_package():
    observer = _marker_observer(
        [("M", "core/pkg/module.py", None)], before=("python", "1.0.0"), after=None
    )
    observer.is_file.return_value = True

    refusal = branch_marker_refusal(_NO_REPO, "main", observer=observer)

    assert refusal is None
    assert call.is_file(Path(_NO_REPO) / "core/pkg/__init__.py") in observer.mock_calls


def test_the_guard_compares_an_added_files_staged_bytes_through_its_observer():
    observer = _marker_observer([("A", "core/added.py", None)], after=("python", "2.3.0"))
    observer.staged_bytes.return_value = b"the staged bytes"
    observer.copy_check.return_value = (CopyCheck.MATCHED, None)
    sources = [("/no/such/source", "0" * 40)]

    refusal = branch_marker_refusal(_NO_REPO, "main", sources, observer=observer)

    assert refusal is None
    assert call.staged_bytes(_NO_REPO, "core/added.py") in observer.mock_calls
    assert call.copy_check(b"the staged bytes", sources) in observer.mock_calls


_MOVED_OLD_TEXT = '__version__ = "1.3.0"\nfirst = 1\n'


_MOVED_NEW_TEXT = '__version__ = "1.4.0"\nfirst = 1\nsecond = 2\n'


def _moved_pair_observer(
    *, old_text: str | None = _MOVED_OLD_TEXT, new_text: str | None = _MOVED_NEW_TEXT
):
    """A checked mock listing `core/new.py` as added and `core/old.py` as deleted, answering the
    two texts given; the old marker is 1.3.0 and the new one 1.4.0."""
    observer = _marker_observer(
        [("A", "core/new.py", None), ("D", "core/old.py", None)],
        before=("python", "1.3.0"), after=("python", "1.4.0"),
    )
    observer.text_at_ref.return_value = old_text
    observer.text_in_tree.return_value = new_text
    observer.staged_bytes.return_value = b"the staged bytes"
    return observer


def test_the_guard_judges_a_moved_pair_as_a_rename():
    observer = _moved_pair_observer()

    refusal = branch_marker_refusal(_NO_REPO, "main", observer=observer)

    assert refusal is not None
    assert "  core/old.py -> core/new.py: 1.3.0 -> 1.4.0" in refusal.split("\n")
    assert "new artifact" not in refusal
    assert call.text_at_ref(_NO_REPO, "core/old.py", "a-merge-base") in observer.mock_calls
    assert call.text_in_tree(_NO_REPO, "core/new.py") in observer.mock_calls
    assert call.marker_at_ref(_NO_REPO, "core/old.py", "a-merge-base") in observer.mock_calls
    assert call.marker_in_tree(_NO_REPO, "core/new.py") in observer.mock_calls


def test_the_guard_reads_no_text_where_nothing_was_deleted():
    observer = _marker_observer([("A", "core/added.py", None)], after=("python", "1.0.0"))

    refusal = branch_marker_refusal(_NO_REPO, "main", observer=observer)

    assert refusal is None
    observer.text_at_ref.assert_not_called()
    observer.text_in_tree.assert_not_called()


def _assert_new_artifact_refusal_alone(refusal: str | None) -> None:
    assert refusal is not None
    assert "  core/new.py: new artifact starts at 1.0.0, found 1.4.0" in refusal.split("\n")
    assert "->" not in refusal


def test_the_guard_leaves_out_a_deleted_path_that_carried_no_marker():
    observer = _moved_pair_observer(old_text="first = 1\n")

    refusal = branch_marker_refusal(_NO_REPO, "main", observer=observer)

    _assert_new_artifact_refusal_alone(refusal)


@pytest.mark.parametrize(
    "texts",
    [
        pytest.param({"old_text": None}, id="at-the-merge-base"),
        pytest.param({"new_text": None}, id="in-the-tree"),
    ],
)
def test_the_guard_leaves_out_a_text_that_cannot_be_read(texts):
    observer = _moved_pair_observer(**texts)

    refusal = branch_marker_refusal(_NO_REPO, "main", observer=observer)

    _assert_new_artifact_refusal_alone(refusal)

