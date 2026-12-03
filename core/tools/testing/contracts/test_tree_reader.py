"""The `TreeReader` contract, stated once and run under each reader.

`TreeReaderContract` is a plain class whose name does not start with `Test`, so pytest does not
collect it; it holds the tests and one hook that raises `NotImplementedError`. It is not `abc.ABC`
on purpose: pytest leaves a subclass that misses an abstract method uncollected without a word, so
a subclass written without its hook would pass, where the plain base fails it.

The module-level tests of the port's shape come first: their subject is the `TreeReader` class and
the two types it speaks in, not a reader's behaviour, so they run once and say nothing about an
implementation. Every test here runs under the one limit the shared pytest config gives them all.
"""

from __future__ import annotations

import dataclasses
import inspect
import os
import typing
from abc import ABC
from collections.abc import Mapping
from pathlib import Path

import pytest

from kensai.adapters.tree_reader import DiskTreeReader
from kensai.ports.tree_reader import DiskEntry, EntryKind, TreeReader
from testing.fakes.tree_reader import FakeTreeReader

PORT_METHODS = {"entries", "kind", "read_bytes"}


def test_tree_reader_is_a_plain_class():
    assert type(TreeReader) is type
    assert typing.Protocol not in TreeReader.__mro__
    assert ABC not in TreeReader.__mro__


def test_tree_reader_public_methods_are_the_three():
    functions = inspect.getmembers(TreeReader, inspect.isfunction)
    public = {name for name, _ in functions if not name.startswith("_")}
    assert public == PORT_METHODS


def test_tree_reader_methods_raise_not_implemented():
    reader = TreeReader()
    path = Path("/somewhere")
    with pytest.raises(NotImplementedError):
        reader.entries(path)
    with pytest.raises(NotImplementedError):
        reader.kind(path)
    with pytest.raises(NotImplementedError):
        reader.read_bytes(path)


def test_entry_kind_has_exactly_the_four_members():
    assert [member.name for member in EntryKind] == ["FILE", "DIRECTORY", "LINK", "OTHER"]


def test_disk_entry_is_immutable():
    entry = DiskEntry(name="a", kind=EntryKind.FILE)
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.name = "b"
    with pytest.raises(dataclasses.FrozenInstanceError):
        entry.kind = EntryKind.LINK


@dataclasses.dataclass(frozen=True)
class Seed:
    """A tree for a reader to read, every path relative to the tree's top folder."""

    files: Mapping[str, bytes]
    links: Mapping[str, str]
    directories: tuple[str, ...]
    others: tuple[str, ...]


EXACT_BYTES = b"first\r\nsecond\x00third\n"

SEED = Seed(
    files={"plain": EXACT_BYTES, "target/inner": b"inner", ".hidden": b"", "Upper": b"u"},
    links={"to-file": "plain", "to-directory": "target", "dangling": "nowhere"},
    directories=("empty",),
    others=("pipe",),
)

KIND_OF = {
    ".hidden": EntryKind.FILE,
    "Upper": EntryKind.FILE,
    "dangling": EntryKind.LINK,
    "empty": EntryKind.DIRECTORY,
    "pipe": EntryKind.OTHER,
    "plain": EntryKind.FILE,
    "target": EntryKind.DIRECTORY,
    "to-directory": EntryKind.LINK,
    "to-file": EntryKind.LINK,
}

# A path under a file is nothing there, just as a path under a missing parent is.
NOTHING_THERE = ("missing", "missing/under", "plain/under")


class TreeReaderContract:
    """The behaviour every `TreeReader` has. A subclass says which reader to build."""

    def make(self, tmp_path: Path, seed: Seed) -> tuple[TreeReader, Path]:
        """Return a reader over `seed`, and the tree's top folder as that reader names it."""
        raise NotImplementedError

    @pytest.fixture
    def built(self, tmp_path):
        return self.make(tmp_path, SEED)

    def test_entries_come_back_ascending_by_name_dot_names_included(self, built):
        reader, top = built

        names = [entry.name for entry in reader.entries(top)]

        assert names == sorted(KIND_OF)

    def test_an_empty_directory_has_no_entries(self, built):
        reader, top = built

        assert reader.entries(top / "empty") == []

    def test_each_entry_carries_its_own_kind(self, built):
        reader, top = built

        assert reader.entries(top) == [DiskEntry(name, KIND_OF[name]) for name in sorted(KIND_OF)]
        assert reader.entries(top / "target") == [DiskEntry("inner", EntryKind.FILE)]

    @pytest.mark.parametrize("name", sorted(KIND_OF))
    def test_kind_gives_the_entrys_own_kind(self, built, name):
        reader, top = built

        assert reader.kind(top / name) is KIND_OF[name]

    def test_a_fifo_is_other(self, built):
        reader, top = built

        assert DiskEntry("pipe", EntryKind.OTHER) in reader.entries(top)
        assert reader.kind(top / "pipe") is EntryKind.OTHER

    @pytest.mark.parametrize("relpath", NOTHING_THERE)
    def test_entries_of_a_missing_path_raises(self, built, relpath):
        reader, top = built

        with pytest.raises(FileNotFoundError):
            reader.entries(top / relpath)

    @pytest.mark.parametrize("name", ["plain", "to-file", "to-directory", "dangling", "pipe"])
    def test_entries_of_anything_but_a_directory_raises(self, built, name):
        reader, top = built

        with pytest.raises(NotADirectoryError):
            reader.entries(top / name)

    @pytest.mark.parametrize(
        "relpath",
        [*NOTHING_THERE, "n" * 300, "nul\x00name"],
        ids=["missing", "under-missing", "under-a-file", "name-too-long", "nul-in-name"],
    )
    def test_kind_is_none_where_nothing_is(self, built, relpath):
        reader, top = built

        assert reader.kind(top / relpath) is None

    def test_kind_of_a_link_to_a_directory_is_link(self, built):
        reader, top = built

        assert reader.kind(top / "to-directory") is EntryKind.LINK

    def test_read_bytes_returns_the_exact_bytes(self, built):
        reader, top = built

        assert reader.read_bytes(top / "plain") == EXACT_BYTES
        assert reader.read_bytes(top / ".hidden") == b""

    @pytest.mark.parametrize("relpath", NOTHING_THERE)
    def test_read_bytes_of_a_missing_path_raises(self, built, relpath):
        reader, top = built

        with pytest.raises(FileNotFoundError):
            reader.read_bytes(top / relpath)

    @pytest.mark.parametrize("name", ["empty", "target"])
    def test_read_bytes_of_a_directory_raises(self, built, name):
        reader, top = built

        with pytest.raises(IsADirectoryError):
            reader.read_bytes(top / name)

    @pytest.mark.parametrize("name", ["to-file", "to-directory", "dangling"])
    def test_read_bytes_does_not_follow_a_link(self, built, name):
        reader, top = built

        with pytest.raises(OSError) as raised:
            reader.read_bytes(top / name)
        # Neither "nothing there" nor "a directory": a caller treats each of those differently.
        assert not isinstance(raised.value, (FileNotFoundError, IsADirectoryError))


class TestDiskTreeReader(TreeReaderContract):
    def make(self, tmp_path: Path, seed: Seed) -> tuple[TreeReader, Path]:
        top = tmp_path / "top"
        top.mkdir()
        for relpath in (*seed.files, *seed.links, *seed.directories, *seed.others):
            (top / relpath).parent.mkdir(parents=True, exist_ok=True)
        for relpath, content in seed.files.items():
            (top / relpath).write_bytes(content)
        for relpath in seed.directories:
            (top / relpath).mkdir(exist_ok=True)
        for relpath, target in seed.links.items():
            (top / relpath).symlink_to(target)
        for relpath in seed.others:
            os.mkfifo(top / relpath)
        return DiskTreeReader(), top

    def test_read_bytes_of_a_fifo_raises_without_blocking(self, built):
        # No writer ever opens the fifo, so a reader that waits for one hangs into the hang limit.
        reader, top = built

        with pytest.raises(OSError) as raised:
            reader.read_bytes(top / "pipe")
        assert not isinstance(raised.value, (FileNotFoundError, IsADirectoryError))


# The fake reads every path as a pure value, so its top folder is a name and nothing on disk.
FAKE_TOP = Path("/seeded/top")


def _fake(
    *,
    files: Mapping[Path, bytes] | None = None,
    links: Mapping[Path, str] | None = None,
    directories: tuple[Path, ...] = (),
    others: tuple[Path, ...] = (),
) -> FakeTreeReader:
    return FakeTreeReader(
        files=files or {}, links=links or {}, directories=directories, others=others
    )


class TestFakeTreeReader(TreeReaderContract):
    def make(self, tmp_path: Path, seed: Seed) -> tuple[TreeReader, Path]:
        reader = FakeTreeReader(
            files={FAKE_TOP / relpath: content for relpath, content in seed.files.items()},
            links={FAKE_TOP / relpath: target for relpath, target in seed.links.items()},
            directories=[FAKE_TOP / relpath for relpath in seed.directories],
            others=[FAKE_TOP / relpath for relpath in seed.others],
        )
        return reader, FAKE_TOP


@pytest.mark.parametrize("kind", ["files", "links", "directories", "others"])
def test_every_ancestor_of_a_seeded_path_is_a_directory(kind):
    seeded = Path("/top/a/b/leaf")
    empty = Path("/top/empty")
    seed: dict = {"files": {}, "links": {}, "directories": (empty,), "others": ()}
    if kind in ("files", "links"):
        seed[kind] = {seeded: b"" if kind == "files" else "x"}
    else:
        seed[kind] += (seeded,)
    reader = FakeTreeReader(**seed)

    for ancestor in seeded.parents:
        assert reader.kind(ancestor) is EntryKind.DIRECTORY
    assert reader.entries(Path("/top/a")) == [DiskEntry("b", EntryKind.DIRECTORY)]
    assert reader.kind(empty) is EntryKind.DIRECTORY
    assert reader.entries(empty) == []


def test_an_empty_seed_holds_the_root_alone():
    reader = _fake()

    assert reader.kind(Path("/")) is EntryKind.DIRECTORY
    assert reader.entries(Path("/")) == []


@pytest.mark.parametrize("inner", ["files", "links", "directories", "others"])
@pytest.mark.parametrize("outer", ["files", "links", "others"])
def test_a_seed_holding_a_path_inside_a_file_a_link_or_an_other_is_refused(outer, inner):
    holder = Path("/top/holder")
    held = holder / "deeper" / "held"
    seed: dict = {"files": {}, "links": {}, "directories": [], "others": []}
    for kind, path in ((outer, holder), (inner, held)):
        if kind in ("files", "links"):
            seed[kind][path] = b"" if kind == "files" else "x"
        else:
            seed[kind].append(path)

    with pytest.raises(ValueError):
        FakeTreeReader(**seed)


@pytest.mark.parametrize(
    ("first", "second"),
    [
        ("files", "links"),
        ("files", "directories"),
        ("files", "others"),
        ("links", "directories"),
        ("links", "others"),
        ("directories", "others"),
    ],
)
def test_a_seed_holding_one_path_as_two_kinds_is_refused(first, second):
    path = Path("/top/twice")
    seed: dict = {"files": {}, "links": {}, "directories": [], "others": []}
    for kind in (first, second):
        if kind in ("files", "links"):
            seed[kind][path] = b"" if kind == "files" else "x"
        else:
            seed[kind].append(path)

    with pytest.raises(ValueError):
        FakeTreeReader(**seed)


@pytest.mark.parametrize("kind", ["files", "links", "others"])
def test_a_seed_holding_the_root_as_anything_but_a_directory_is_refused(kind):
    root = Path("/")
    value = {"files": {root: b""}, "links": {root: "x"}}.get(kind, (root,))

    with pytest.raises(ValueError):
        _fake(**{kind: value})


@pytest.mark.parametrize("kind", ["files", "links", "directories", "others"])
def test_a_seed_holding_a_relative_path_is_refused(kind):
    relative = Path("top/relative")
    value = {"files": {relative: b""}, "links": {relative: "x"}}.get(kind, (relative,))

    with pytest.raises(ValueError):
        _fake(**{kind: value})


def test_the_fake_takes_every_collaborator_by_name_with_no_default():
    parameters = inspect.signature(FakeTreeReader).parameters

    assert list(parameters) == ["files", "links", "directories", "others"]
    for parameter in parameters.values():
        assert parameter.kind is inspect.Parameter.KEYWORD_ONLY
        assert parameter.default is inspect.Parameter.empty


def test_a_seeded_link_is_never_resolved():
    reader = _fake(
        files={Path("/top/real"): b"content", Path("/top/folder/inside"): b""},
        links={Path("/top/to-real"): "real", Path("/top/to-folder"): "/top/folder"},
    )

    assert reader.kind(Path("/top/to-real")) is EntryKind.LINK
    with pytest.raises(OSError) as raised:
        reader.read_bytes(Path("/top/to-real"))
    assert not isinstance(raised.value, (FileNotFoundError, IsADirectoryError))
    with pytest.raises(NotADirectoryError):
        reader.entries(Path("/top/to-folder"))
    assert reader.kind(Path("/top/to-folder/inside")) is None


def test_a_seed_changed_after_the_fake_is_built_changes_nothing():
    files = {Path("/top/kept"): b"kept"}
    reader = _fake(files=files)

    files[Path("/top/late")] = b"late"

    assert reader.kind(Path("/top/late")) is None
