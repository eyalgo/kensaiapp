"""Layer-1 tests of `name_status`: git's `--name-status -z` listing read into change records."""

from __future__ import annotations

from kensai.domain.name_status import parse_name_status


def test_a_listing_of_plain_changes_reads_one_record_each():
    listing = "M\0a.py\0A\0b.py\0D\0c.py\0"

    assert parse_name_status(listing) == [
        ("M", "a.py", None),
        ("A", "b.py", None),
        ("D", "c.py", None),
    ]


def test_a_rename_or_copy_entry_carries_both_paths():
    listing = "R100\0old.py\0new.py\0C75\0src.py\0dup.py\0"

    assert parse_name_status(listing) == [
        ("R100", "old.py", "new.py"),
        ("C75", "src.py", "dup.py"),
    ]


def test_an_empty_listing_reads_as_no_records():
    assert parse_name_status("") == []


def test_a_listing_that_ends_inside_a_rename_reads_as_none():
    assert parse_name_status("R100\0old.py") is None
    assert parse_name_status("R100") is None


def test_a_listing_that_ends_inside_a_plain_entry_reads_as_none():
    assert parse_name_status("M") is None
