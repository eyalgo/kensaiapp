"""The `FileSystem` contract, stated once and run under the real adapter and the fake.

`FileSystemContract` is a plain class whose name does not start with `Test`, so pytest does not
collect it; it holds the tests and one hook that raises `NotImplementedError`. It is not `abc.ABC`
on purpose: pytest leaves a subclass that misses an abstract method uncollected without a word, so
a subclass written without its hook would pass, where the plain base fails it.

The module-level tests of the port's shape come first: their subject is the `FileSystem` class,
not a filesystem's behaviour, so they run once and say nothing about either implementation. Every
test here runs under the one limit the shared pytest config gives them all.
"""

from __future__ import annotations

import inspect
import sys
import typing
from abc import ABC
from pathlib import Path

import pytest

from kensai.adapters.filesystem import DiskFileSystem
from kensai.ports.filesystem import FileSystem
from testing.fakes.filesystem import FakeFileSystem

PORT_METHODS = {
    "read",
    "write",
    "append",
    "create_exclusive",
    "list",
    "exists",
    "make_directories",
    "remove",
}


def test_filesystem_is_a_plain_class():
    assert type(FileSystem) is type
    assert typing.Protocol not in FileSystem.__mro__
    assert ABC not in FileSystem.__mro__


def test_filesystem_public_methods_are_the_eight():
    functions = inspect.getmembers(FileSystem, inspect.isfunction)
    public = {name for name, _ in functions if not name.startswith("_")}
    assert public == PORT_METHODS


def test_filesystem_methods_raise_not_implemented():
    filesystem = FileSystem()
    path = Path("/somewhere")
    with pytest.raises(NotImplementedError):
        filesystem.read(path)
    with pytest.raises(NotImplementedError):
        filesystem.write(path, "text")
    with pytest.raises(NotImplementedError):
        filesystem.append(path, "text")
    with pytest.raises(NotImplementedError):
        filesystem.create_exclusive(path, "text")
    with pytest.raises(NotImplementedError):
        filesystem.list(path)
    with pytest.raises(NotImplementedError):
        filesystem.exists(path)
    with pytest.raises(NotImplementedError):
        filesystem.make_directories(path)
    with pytest.raises(NotImplementedError):
        filesystem.remove(path)


def test_filesystem_is_the_modules_only_public_class():
    module = sys.modules[FileSystem.__module__]
    classes = {name: value for name, value in vars(module).items() if inspect.isclass(value)}
    own_public_classes = {
        name
        for name, value in classes.items()
        if value.__module__ == module.__name__ and not name.startswith("_")
    }
    assert own_public_classes == {"FileSystem"}


TEXT_WITH_EVERY_KIND_OF_LINE_ENDING = "first line\r\nsecond ü — 道\rthird\n"


class FileSystemContract:
    """The behaviour every `FileSystem` has. A subclass says which filesystem to build."""

    def make(self, tmp_path: Path) -> tuple[FileSystem, Path]:
        """Return the filesystem under test and an empty directory on it."""
        raise NotImplementedError

    def test_each_call_returns_its_declared_type(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        file = directory / "f"
        assert filesystem.write(file, "a") is None
        assert filesystem.append(file, "b") is None
        assert filesystem.create_exclusive(directory / "g", "c") is None
        assert filesystem.make_directories(directory / "sub") is None
        assert isinstance(filesystem.read(file), str)
        listing = filesystem.list(directory)
        assert isinstance(listing, list)
        assert all(isinstance(entry, Path) for entry in listing)
        assert isinstance(filesystem.exists(file), bool)
        assert filesystem.remove(file) is None

    def test_text_round_trips_with_every_character_as_written(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        file = directory / "f"
        filesystem.write(file, TEXT_WITH_EVERY_KIND_OF_LINE_ENDING)
        assert filesystem.read(file) == TEXT_WITH_EVERY_KIND_OF_LINE_ENDING
        filesystem.write(file, "old and longer")
        filesystem.write(file, "new")
        assert filesystem.read(file) == "new"

    def test_read_of_nothing_or_a_directory_raises(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        with pytest.raises(FileNotFoundError):
            filesystem.read(directory / "nothing")
        with pytest.raises(IsADirectoryError):
            filesystem.read(directory)

    def test_append_adds_to_the_end_and_creates_when_absent(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        file = directory / "f"
        filesystem.append(file, "x")
        filesystem.append(file, "y\r\n")
        assert filesystem.read(file) == "xy\r\n"

    def test_append_adds_after_a_file_that_was_written(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        file = directory / "f"
        filesystem.write(file, "a")
        filesystem.append(file, "b")
        assert filesystem.read(file) == "ab"

    def test_create_exclusive_refuses_what_exists(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        file = directory / "f"
        assert filesystem.create_exclusive(file, "a") is None
        assert filesystem.read(file) == "a"
        with pytest.raises(FileExistsError):
            filesystem.create_exclusive(file, "b")
        assert filesystem.read(file) == "a"
        filesystem.make_directories(directory / "sub")
        with pytest.raises(FileExistsError):
            filesystem.create_exclusive(directory / "sub", "c")

    def test_write_append_and_create_under_a_missing_parent_raise(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        orphan = directory / "missing" / "f"
        with pytest.raises(FileNotFoundError):
            filesystem.write(orphan, "x")
        with pytest.raises(FileNotFoundError):
            filesystem.append(orphan, "x")
        with pytest.raises(FileNotFoundError):
            filesystem.create_exclusive(orphan, "x")
        assert filesystem.exists(orphan) is False
        assert filesystem.exists(directory / "missing") is False
        with pytest.raises(IsADirectoryError):
            filesystem.write(directory, "x")
        with pytest.raises(IsADirectoryError):
            filesystem.append(directory, "x")

    def test_list_is_sorted_by_name_and_not_recursive(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        filesystem.write(directory / "b", "")
        filesystem.make_directories(directory / "a" / "deep")
        filesystem.write(directory / ".h", "")
        listing = filesystem.list(directory)
        assert listing == [directory / ".h", directory / "a", directory / "b"]
        assert directory / "a" / "deep" not in listing
        assert filesystem.list(directory / "a" / "deep") == []
        with pytest.raises(NotADirectoryError):
            filesystem.list(directory / "b")
        with pytest.raises(FileNotFoundError):
            filesystem.list(directory / "nope")

    def test_list_orders_names_as_python_orders_strings(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        filesystem.write(directory / "a", "")
        filesystem.write(directory / "C", "")
        assert filesystem.list(directory) == [directory / "C", directory / "a"]

    def test_exists_answers_for_files_and_directories_and_never_raises(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        filesystem.write(directory / "f", "x")
        filesystem.make_directories(directory / "d")
        assert filesystem.exists(directory / "f") is True
        assert filesystem.exists(directory / "d") is True
        assert filesystem.exists(directory / "nothing") is False
        assert filesystem.exists(directory / "missing" / "f") is False

    def test_make_directories_is_idempotent_and_refuses_a_file(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        deep = directory / "x" / "y"
        assert filesystem.make_directories(deep) is None
        assert filesystem.exists(deep) is True
        assert filesystem.exists(directory / "x") is True
        filesystem.write(deep / "f", "kept")
        assert filesystem.make_directories(deep) is None
        assert filesystem.read(deep / "f") == "kept"
        with pytest.raises(FileExistsError):
            filesystem.make_directories(deep / "f")
        assert filesystem.read(deep / "f") == "kept"

    def test_remove_takes_one_file_and_refuses_what_is_missing(self, tmp_path):
        filesystem, directory = self.make(tmp_path)
        filesystem.write(directory / "a", "x")
        filesystem.write(directory / "b", "y")
        assert filesystem.remove(directory / "a") is None
        assert filesystem.exists(directory / "a") is False
        with pytest.raises(FileNotFoundError):
            filesystem.read(directory / "a")
        assert filesystem.read(directory / "b") == "y"
        assert filesystem.exists(directory) is True
        with pytest.raises(FileNotFoundError):
            filesystem.remove(directory / "a")


class TestDiskFileSystem(FileSystemContract):
    def make(self, tmp_path: Path) -> tuple[FileSystem, Path]:
        return DiskFileSystem(), tmp_path

    def test_disk_adapter_derives_from_the_port(self):
        assert issubclass(DiskFileSystem, FileSystem)

    def test_disk_adapter_stores_utf8_with_no_translation(self, tmp_path):
        filesystem = DiskFileSystem()
        written = tmp_path / "f"
        filesystem.write(written, "é\r\n")
        assert written.read_bytes() == b"\xc3\xa9\r\n"
        put_there = tmp_path / "g"
        put_there.write_bytes("道\r\n".encode("utf-8"))
        assert filesystem.read(put_there) == "道\r\n"
        made = tmp_path / "sub"
        made.mkdir()
        assert filesystem.exists(made) is True
        assert made in filesystem.list(tmp_path)

    def test_disk_adapter_stores_appended_and_exclusive_text_as_utf8(self, tmp_path):
        filesystem = DiskFileSystem()
        appended = tmp_path / "appended"
        filesystem.append(appended, "é")
        filesystem.append(appended, "\r\n")
        assert appended.read_bytes() == b"\xc3\xa9\r\n"
        created = tmp_path / "created"
        filesystem.create_exclusive(created, "道\r")
        assert created.read_bytes() == "道\r".encode("utf-8")


class TestFakeFileSystem(FileSystemContract):
    def make(self, tmp_path: Path) -> tuple[FileSystem, Path]:
        return FakeFileSystem({}), Path("/")

    def test_fake_derives_from_the_port(self):
        assert issubclass(FakeFileSystem, FileSystem)

    def test_fake_serves_seeded_files_and_their_ancestors(self):
        seeded = Path("/seed/dir/a.txt")
        fake = FakeFileSystem({seeded: "seeded"})
        assert fake.read(seeded) == "seeded"
        assert fake.exists(Path("/seed/dir")) is True
        assert fake.exists(Path("/seed")) is True
        assert fake.exists(Path("/")) is True
        assert fake.list(Path("/seed/dir")) == [seeded]
        assert fake.list(Path("/seed")) == [Path("/seed/dir")]
        assert fake.list(Path("/")) == [Path("/seed")]

    def test_fake_never_touches_the_disk(self, tmp_path):
        fake = FakeFileSystem({})
        fake.make_directories(tmp_path)
        fake.write(tmp_path / "z", "written to the fake")
        assert not (tmp_path / "z").exists()
        assert FakeFileSystem({}).exists(tmp_path) is False

    def test_fakes_built_from_equal_mappings_do_not_share_state(self):
        seed = {Path("/seed/a"): "seeded"}
        first = FakeFileSystem(seed)
        second = FakeFileSystem(seed)
        first.write(Path("/seed/a"), "changed")
        assert second.read(Path("/seed/a")) == "seeded"

    def test_fake_copies_the_mapping_it_is_given(self):
        seed = {Path("/seed/a"): "seeded"}
        fake = FakeFileSystem(seed)
        seed[Path("/seed/b")] = "added after the fake was built"
        assert fake.exists(Path("/seed/b")) is False

    @pytest.mark.parametrize(
        "seed",
        [{Path("/a"): "x", Path("/a/b"): "y"}, {Path("/"): "x"}],
        ids=["a-path-inside-a-path", "root"],
    )
    def test_fake_refuses_a_seed_holding_root_or_nested_paths(self, seed):
        with pytest.raises(ValueError):
            FakeFileSystem(seed)

    def test_fake_public_methods_are_exactly_the_eight(self):
        functions = inspect.getmembers(FakeFileSystem, inspect.isfunction)
        public = {name for name, _ in functions if not name.startswith("_")}
        assert public == PORT_METHODS
