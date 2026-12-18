"""The text a PM run reads: the list, whose changes it is, and what could not be read."""

from __future__ import annotations

from kensai.domain.sealed_sizes.history import ProjectHistory, Yardstick
from kensai.domain.sealed_sizes.report import report
from kensai.domain.sealed_sizes.size import SealedSize


def size(project: str, key: str, files: int, new_files: int = 0) -> SealedSize:
    return SealedSize(project, key, "bug, changing, full lane", files, new_files, 30, 4)


def test_a_projects_own_changes_are_listed_biggest_first():
    own = ProjectHistory("demo", (size("demo", "small", 1), size("demo", "big", 9, 2)))

    assert report(Yardstick(own, ()), limit=10) == """\
The biggest sealed changes of demo, most files first (2 of 2):
- big: 9 files, 2 new; +30 -4 lines; bug, changing, full lane
- small: 1 file, 0 new; +30 -4 lines; bug, changing, full lane
Files in the instance's journey and records folders are not counted.
"""


def test_the_list_is_cut_at_the_limit_and_says_how_many_there_are():
    own = ProjectHistory("demo", tuple(size("demo", f"k{n}", n) for n in range(1, 8)))

    lines = report(Yardstick(own, ()), limit=3).splitlines()

    assert lines[0] == "The biggest sealed changes of demo, most files first (3 of 7):"
    assert [line.split(":")[0] for line in lines[1:-1]] == ["- k7", "- k6", "- k5"]


def test_changes_left_out_are_counted_with_the_reason():
    own = ProjectHistory("demo", (size("demo", "one", 1),), unmerged=3, records_only=1)

    assert report(Yardstick(own, ()), limit=10).splitlines()[-1] == (
        "Sealed changes left out: 3 that no merge on main names, "
        "1 that changed nothing outside those two kinds of folder.")


def test_changes_left_out_of_every_project_are_counted_together():
    others = (
        ProjectHistory("alpha", (size("alpha", "one", 2),), unmerged=2),
        ProjectHistory("beta", (), unmerged=1),
    )

    assert report(Yardstick(ProjectHistory("new", ()), others), limit=10).splitlines()[-1] == (
        "Sealed changes left out: 3 that no merge on main names.")


def test_the_instances_changes_stand_in_for_a_project_with_none_and_the_text_says_so():
    others = (
        ProjectHistory("alpha", (size("alpha", "one", 2),)),
        ProjectHistory("beta", (size("beta", "two", 5),)),
    )

    lines = report(Yardstick(ProjectHistory("new", ()), others), limit=10).splitlines()

    assert lines[0] == (
        "new has no sealed change of its own to compare with, so these are the instance's.")
    assert lines[1] == (
        "The biggest sealed changes of the instance's other projects, most files first (2 of 2):")
    assert [line.split(":")[0] for line in lines[2:4]] == ["- beta, two", "- alpha, one"]


def test_the_whole_instances_changes_name_their_project_and_the_text_says_whose_they_are():
    own = ProjectHistory("demo", (size("demo", "one", 3),))
    others = (ProjectHistory("alpha", (size("alpha", "two", 5),)),)

    lines = report(Yardstick(own, others), limit=10).splitlines()

    assert lines[0] == (
        "The biggest sealed changes of the whole instance, demo included, most files first "
        "(2 of 2):")
    assert [line.split(":")[0] for line in lines[1:3]] == ["- alpha, two", "- demo, one"]


def test_a_project_that_could_not_be_read_is_named_with_the_reason():
    own = ProjectHistory("demo", (), unread="the product is not there")
    others = (
        ProjectHistory("alpha", (size("alpha", "one", 2),)),
        ProjectHistory("beta", (), unread="git: fatal"),
    )

    lines = report(Yardstick(own, others), limit=10).splitlines()

    assert lines[0] == (
        "The sealed changes of demo could not be read (the product is not there), "
        "so these are the instance's.")
    assert lines[-1] == "Not read: beta (git: fatal)."


def test_nothing_to_compare_with_says_so_and_why():
    own = ProjectHistory("new", ())
    others = (ProjectHistory("alpha", ()), ProjectHistory("beta", (), unread="git: fatal"))

    assert report(Yardstick(own, others), limit=10) == """\
There is no sealed change to compare with, in new or in the rest of the instance.
Files in the instance's journey and records folders are not counted.
Not read: beta (git: fatal).
"""


def test_nothing_to_compare_with_names_the_project_itself_when_it_could_not_be_read():
    own = ProjectHistory("demo", (), unread="git: fatal")

    assert report(Yardstick(own, ()), limit=10) == """\
There is no sealed change to compare with, in demo or in the rest of the instance.
Files in the instance's journey and records folders are not counted.
Not read: demo (git: fatal).
"""
