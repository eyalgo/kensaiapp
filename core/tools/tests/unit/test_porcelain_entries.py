"""Layer-1 tests of `kensai.domain.porcelain_entries`."""

import pytest

from kensai.domain.porcelain_entries import Cause, Entry, parse_entries, refusing_entries


def test_entry_reading_keeps_a_first_unstaged_entry_unstaged():
    entries = parse_entries(" M path\0?? other\0")
    assert [(e.status, e.path) for e in entries] == [(" M", "path"), ("??", "other")]
    refused = refusing_entries(entries, {"path"})
    assert refused == [(entries[0], Cause.COLLISION)]


def test_untracked_is_never_staged_and_unrelated_entries_do_not_refuse():
    entries = parse_entries("?? a\0A  b\0")
    refused = refusing_entries(entries, set())
    assert [(e.path, c) for e, c in refused] == [("b", Cause.STAGED)]


def test_rename_source_path_counts():
    entries = parse_entries("R  new\0old\0")
    assert entries[0].source == "old" and entries[0].path == "new"
    entries = [Entry(" M", "new", "old")]
    refused = refusing_entries(entries, {"old"})
    assert [c for _, c in refused] == [Cause.COLLISION]


@pytest.mark.parametrize("entry,written,collides", [
    ("a", "ab", False), ("a", "a/b", True), ("a/b", "a", True), ("a", "a", True),
])
def test_collision_is_equality_or_folder_containment(entry, written, collides):
    refused = refusing_entries([Entry("??", entry)], {written})
    assert bool(refused) == collides
