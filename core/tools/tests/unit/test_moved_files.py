"""Layer 1 — the rule that reads a deleted path and an added path as one moved file."""

from __future__ import annotations

import pytest

from kensai.domain.commit_builder.moved_files import DeletedFile, moved_files

MARKER = '__version__ = "1.3.0"'
OLD_BODY = ("first = 1", "second = 2", "third = 3")


def text_of(*lines: str) -> str:
    return "".join(f"{line}\n" for line in lines)


def deleted_file(*body: str, marker: str = MARKER) -> DeletedFile:
    """A deleted file whose marker is its first line, above `body`."""
    return DeletedFile(text=text_of(marker, *body), marker_line=0)


def added_lines(count: int, tag: str = "new") -> list[str]:
    return [f"{tag}_{number} = {number}" for number in range(count)]


def test_old_lines_kept_in_order_among_added_lines_pair_the_files():
    new = text_of(
        MARKER, "before = 0", "first = 1", "between = 0", "second = 2", "third = 3", "after = 0"
    )

    assert moved_files({"old.py": deleted_file(*OLD_BODY)}, {"new.py": new}) == {
        "new.py": "old.py"
    }


def test_a_new_side_many_times_the_old_size_still_pairs():
    new = text_of(MARKER, *OLD_BODY, *added_lines(20_000))

    assert moved_files({"old.py": deleted_file(*OLD_BODY)}, {"new.py": new}) == {
        "new.py": "old.py"
    }


@pytest.mark.parametrize(
    "kept",
    [
        pytest.param(("first = 1", "second = 22", "third = 3"), id="rewritten"),
        pytest.param(("first = 1", "second = 2 ", "third = 3"), id="trailing-space"),
        pytest.param(("first = 1", "third = 3"), id="removed"),
        pytest.param(("second = 2", "first = 1", "third = 3"), id="reordered"),
    ],
)
def test_a_rewritten_removed_or_reordered_old_line_does_not_pair(kept):
    new = text_of(MARKER, *kept, *added_lines(5))

    assert moved_files({"old.py": deleted_file(*OLD_BODY)}, {"new.py": new}) == {}


def test_a_removed_blank_old_line_does_not_pair():
    old = deleted_file("first = 1", "", "second = 2")

    new = text_of(MARKER, "first = 1", "second = 2")

    assert moved_files({"old.py": old}, {"new.py": new}) == {}


def test_a_repeated_old_line_needs_as_many_copies_on_the_new_side():
    old = {"old.py": deleted_file("again()", "again()")}

    assert moved_files(old, {"new.py": text_of(MARKER, "again()", "other()")}) == {}
    assert moved_files(old, {"new.py": text_of("again()", "other()", "again()")}) == {
        "new.py": "old.py"
    }


@pytest.mark.parametrize(
    "body",
    [
        pytest.param((), id="marker-alone"),
        pytest.param(("", "   ", "\t"), id="marker-and-blank-lines"),
    ],
)
def test_an_old_side_with_no_non_blank_line_besides_its_marker_pairs_with_nothing(body):
    old = deleted_file(*body)
    new = text_of(MARKER, *body, *added_lines(5))

    assert moved_files({"old.py": old}, {"new.py": new}) == {}


@pytest.mark.parametrize(
    "new",
    [
        pytest.param(text_of('__version__ = "1.4.0"', *OLD_BODY), id="marker-changed"),
        pytest.param(text_of(*OLD_BODY), id="marker-absent"),
    ],
)
def test_the_marker_line_is_set_aside_on_the_old_side_only(new):
    below_the_first_line = DeletedFile(
        text=text_of("first = 1", MARKER, "second = 2", "third = 3"), marker_line=1
    )

    for old in (deleted_file(*OLD_BODY), below_the_first_line):
        assert moved_files({"old.py": old}, {"new.py": new}) == {"new.py": "old.py"}


def test_an_added_path_meeting_two_deleted_paths_pairs_none_of_them():
    deleted = {
        "one.py": deleted_file("one = 1"),
        "two.py": deleted_file("two = 2"),
        "apart.py": deleted_file("apart = 3"),
    }
    added = {
        "merged.py": text_of(MARKER, "one = 1", "two = 2"),
        "apart_moved.py": text_of(MARKER, "apart = 3"),
    }

    assert moved_files(deleted, added) == {"apart_moved.py": "apart.py"}


def test_a_deleted_path_met_by_two_added_paths_pairs_none_of_them():
    deleted = {"one.py": deleted_file("one = 1"), "apart.py": deleted_file("apart = 3")}
    added = {
        "copy_a.py": text_of(MARKER, "one = 1", "a = 0"),
        "copy_b.py": text_of(MARKER, "one = 1", "b = 0"),
        "apart_moved.py": text_of(MARKER, "apart = 3"),
    }

    assert moved_files(deleted, added) == {"apart_moved.py": "apart.py"}


@pytest.mark.parametrize(
    ("old_end", "new_end"),
    [pytest.param("\n", "", id="old-only"), pytest.param("", "\n", id="new-only")],
)
def test_a_final_newline_on_one_side_only_still_pairs(old_end, new_end):
    old = DeletedFile(text=f"{MARKER}\nlast = 1{old_end}", marker_line=0)

    assert moved_files({"old.py": old}, {"new.py": f"{MARKER}\nlast = 1{new_end}"}) == {
        "new.py": "old.py"
    }


@pytest.mark.parametrize(
    ("deleted", "added"),
    [
        pytest.param({}, {"new.py": "x = 1\n"}, id="nothing-deleted"),
        pytest.param({"old.py": deleted_file("x = 1")}, {}, id="nothing-added"),
    ],
)
def test_nothing_deleted_or_nothing_added_gives_no_pair(deleted, added):
    assert moved_files(deleted, added) == {}
