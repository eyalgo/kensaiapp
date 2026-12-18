"""The git adapter's text: records split, paths kept whole, and any byte carried both ways."""

from __future__ import annotations

from kensai.adapters.git_text import decoded, listed_paths, nul_records, quoted_path


def test_each_record_ends_at_its_nul_byte():
    assert nul_records("a\0b c\0") == ["a", "b c"]


def test_an_empty_listing_has_no_record():
    assert nul_records("") == []


def test_an_empty_record_before_the_last_is_kept():
    assert nul_records("a\0\0b\0") == ["a", "", "b"]


def test_a_listing_splits_at_its_first_tab_only():
    assert listed_paths("100644 blob 1\tone\ttwo three\0") == [
        (["100644", "blob", "1"], "one\ttwo three")]


def test_a_byte_that_is_not_utf8_survives_decoding():
    assert decoded(b"caf\xe9").encode("utf-8", errors="surrogateescape") == b"caf\xe9"


def test_a_quoted_path_is_plain_ascii():
    assert quoted_path('a "b"\\c') == '"a \\042b\\042\\134c"'
    assert quoted_path(decoded(b"caf\xe9\n")) == '"caf\\351\\012"'
