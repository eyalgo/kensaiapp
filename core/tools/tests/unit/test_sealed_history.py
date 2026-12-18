"""Finding a project's sealed changes and sizing each from the merges that landed it."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import create_autospec

from kensai.domain.sealed_sizes.history import ProjectHistory, SealedHistory, Yardstick
from kensai.domain.sealed_sizes.size import SealedSize
from kensai.ports.git import FileChange, Git, GitError
from kensai.ports.product_home import ProductHome, ProductHomeError
from testing.fakes.filesystem import FakeFileSystem

INSTANCE = Path("/inst")
PRODUCT = Path("/product")
REQUEST = "**Category:** feature\n**Behaviour:** changing\n"
KIND = "feature, changing"
OWN_FILE = FileChange("core/a.py", is_new=False, added=4, removed=1)
RECORD = FileChange("system/projects/demo/docs/note.md", is_new=True, added=90, removed=0)


def seal(key: str, commit: str, parents: str = "p1 p2") -> str:
    return f"{commit}|{parents}|merge: {key} → main — in words"


class Scene:
    """An instance's projects on a fake disk, and each repository's merges on a checked mock."""

    def __init__(self, sealed: dict[str, list[str]]) -> None:
        disk = {INSTANCE / "system/projects/README.md": "not a project\n"}
        for project, keys in sealed.items():
            folder = INSTANCE / "system/projects" / project
            disk[folder / "project.md"] = f"card of {project}\n"
            for key in keys:
                disk[folder / "journey/tobiishi/trail" / key / "change_request.md"] = REQUEST
        self.disk = disk
        self.logs: dict[Path, list[str]] = {INSTANCE: []}
        self.changes: dict[str, list[FileChange]] = {}
        self.git = create_autospec(Git, spec_set=True, instance=True)
        self.git.log.side_effect = lambda repo, revisions, *, format: self.logs[repo]
        self.git.changes_against.side_effect = lambda repo, parents: {
            commit: self.changes[commit] for commit in parents
        }
        self.home = create_autospec(ProductHome, spec_set=True, instance=True)
        self.home.repository.return_value = None

    def history(self) -> SealedHistory:
        return SealedHistory(
            git=self.git, files=FakeFileSystem(self.disk), product_home=self.home,
            instance=INSTANCE)


def size(project: str, key: str, files: int, added: int, removed: int) -> SealedSize:
    return SealedSize(project, key, KIND, files, 0, added, removed)


def test_a_sealed_change_is_sized_from_the_merge_that_names_it():
    scene = Scene({"demo": ["one"]})
    scene.logs[INSTANCE] = ["x|p|an ordinary commit | with a bar", seal("one", "m1"), seal("two", "m2")]
    scene.changes["m1"] = [OWN_FILE, RECORD]

    assert scene.history().of_project("demo") == ProjectHistory(
        "demo", (size("demo", "one", 1, 4, 1),))
    scene.git.changes_against.assert_called_once_with(INSTANCE, {"m1": "p1"})


def test_a_change_in_trail_with_no_merge_is_counted_apart():
    scene = Scene({"demo": ["one", "lost"]})
    scene.logs[INSTANCE] = [seal("one", "m1"), "m2|p1|merge: lost → main"]
    scene.changes["m1"] = [OWN_FILE]

    history = scene.history().of_project("demo")

    assert ([found.key for found in history.sizes], history.unmerged) == (["one"], 1)


def test_a_change_that_left_only_records_is_no_size_to_compare_with():
    scene = Scene({"demo": ["one"]})
    scene.logs[INSTANCE] = [seal("one", "m1")]
    scene.changes["m1"] = [RECORD]

    assert scene.history().of_project("demo") == ProjectHistory("demo", (), records_only=1)


def test_a_folder_in_trail_with_no_request_is_no_change():
    scene = Scene({"demo": []})
    scene.disk[INSTANCE / "system/projects/demo/journey/tobiishi/trail/README.md"] = "what it is\n"

    assert scene.history().of_project("demo") == ProjectHistory("demo", ())


def test_a_change_merged_twice_is_one_change():
    scene = Scene({"demo": ["one"]})
    scene.logs[INSTANCE] = [seal("one", "m2", "p3 p4"), seal("one", "m1")]
    scene.changes = {"m1": [OWN_FILE], "m2": [OWN_FILE, FileChange("core/b.py", False, 1, 0)]}

    assert scene.history().of_project("demo").sizes == (size("demo", "one", 2, 9, 2),)


def test_a_product_in_its_own_repository_is_counted_there_and_in_the_instance():
    scene = Scene({"demo": ["one"]})
    scene.home.repository.return_value = PRODUCT
    scene.logs = {INSTANCE: [seal("one", "m1")], PRODUCT: [seal("one", "q1")]}
    in_product = FileChange("system/logs/kept.py", is_new=False, added=2, removed=0)
    scene.changes = {"m1": [OWN_FILE, RECORD], "q1": [in_product]}

    assert scene.history().of_project("demo").sizes == (size("demo", "one", 2, 6, 1),)
    scene.home.repository.assert_called_once_with(INSTANCE, "card of demo\n")


def test_a_product_that_is_not_there_leaves_the_project_unread():
    scene = Scene({"demo": ["one"]})
    scene.home.repository.side_effect = ProductHomeError("the product is not there")

    assert scene.history().of_project("demo") == ProjectHistory(
        "demo", (), unread="the product is not there")


def test_a_repository_git_refuses_leaves_the_project_unread():
    scene = Scene({"demo": ["one"]})
    scene.git.log.side_effect = GitError(128, "fatal: bad revision 'main'\n")

    history = scene.history().of_project("demo")

    assert (history.sizes, history.unread) == ((), "git: fatal: bad revision 'main'")


def test_a_project_that_sealed_nothing_reads_no_history():
    scene = Scene({"demo": []})
    scene.home.repository.side_effect = ProductHomeError("the product is not there")

    assert scene.history().of_project("demo") == ProjectHistory("demo", ())
    assert scene.git.mock_calls == []


def test_the_projects_are_the_folders_that_hold_a_card():
    scene = Scene({"beta": [], "alpha": []})

    assert scene.history().projects() == ["alpha", "beta"]


def test_a_project_with_sizes_of_its_own_is_compared_with_itself():
    scene = Scene({"demo": ["one"], "other": ["two"]})
    scene.logs[INSTANCE] = [seal("one", "m1"), seal("two", "m2")]
    scene.changes = {"m1": [OWN_FILE], "m2": [OWN_FILE]}

    yardstick = scene.history().yardstick("demo")

    assert yardstick == Yardstick(scene.history().of_project("demo"), ())


def test_a_project_with_none_is_compared_with_the_other_projects():
    scene = Scene({"new": [], "demo": ["one"], "other": ["two"]})
    scene.logs[INSTANCE] = [seal("one", "m1"), seal("two", "m2")]
    scene.changes = {"m1": [OWN_FILE], "m2": [OWN_FILE]}

    yardstick = scene.history().yardstick("new")

    assert [history.project for history in yardstick.others] == ["demo", "other"]
    assert {found.key for found in yardstick.sizes} == {"one", "two"}


def test_the_whole_instance_is_the_projects_own_changes_and_every_other_projects():
    scene = Scene({"demo": ["one"], "other": ["two"]})
    scene.logs[INSTANCE] = [seal("one", "m1"), seal("two", "m2")]
    scene.changes = {"m1": [OWN_FILE], "m2": [OWN_FILE]}

    yardstick = scene.history().yardstick("demo", whole_instance=True)

    assert (yardstick.own.project, [other.project for other in yardstick.others]) == (
        "demo", ["other"])
    assert [found.key for found in yardstick.sizes] == ["one", "two"]


def test_a_repositorys_log_is_read_once():
    scene = Scene({"new": [], "demo": ["one"], "other": ["two"]})
    scene.logs[INSTANCE] = [seal("one", "m1"), seal("two", "m2")]
    scene.changes = {"m1": [OWN_FILE], "m2": [OWN_FILE]}

    scene.history().yardstick("new")

    assert scene.git.log.call_count == 1
