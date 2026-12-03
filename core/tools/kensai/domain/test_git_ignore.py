"""The ignore rules, as `git help gitignore` states them.

Every row of `PATTERNS` was checked once against `git check-ignore -v` while it was written, with
git 2.54.0 in a scratch repository with `core.ignorecase` off and no global or system config. No
git runs here.
"""

from __future__ import annotations

import pytest

from kensai.domain.git_ignore import IgnoreRules, UntranslatablePattern, is_ignored

FILE = False
DIRECTORY = True

# (the ignore file's text, the path, whether it is a directory, the file's answer)
PATTERNS = {
    "blank-line": ("\n\n", "a", FILE, None),
    "comment": ("# a\n", "# a", FILE, None),
    "hash-inside-a-pattern": ("a#b\n", "a#b", FILE, True),
    "literal-hash": ("\\#a\n", "#a", FILE, True),
    "literal-bang": ("\\!a\n", "!a", FILE, True),
    "bang-alone": ("!\n", "a", FILE, None),
    "slash-alone": ("/\n", "a", DIRECTORY, None),
    "plain-name": ("a\n", "a", FILE, True),
    "plain-name-misses-a-longer-one": ("a\n", "ab", FILE, None),
    "plain-name-at-any-depth": ("a\n", "x/y/a", FILE, True),
    "plain-name-matches-a-directory": ("a\n", "a", DIRECTORY, True),
    "trailing-spaces-dropped": ("a   \n", "a", FILE, True),
    "escaped-space-kept": ("a\\ \n", "a ", FILE, True),
    "escaped-space-needed": ("a\\ \n", "a", FILE, None),
    "space-before-escaped-space": ("a \\  \n", "a  ", FILE, True),
    "escaped-backslash-then-space": ("a\\\\ \n", "a\\", FILE, True),
    "leading-space-kept": (" a\n", " a", FILE, True),
    "inner-space": ("a b\n", "a b", FILE, True),
    "directory-only-hit": ("a/\n", "a", DIRECTORY, True),
    "directory-only-misses-a-file": ("a/\n", "a", FILE, None),
    "directory-only-at-any-depth": ("a/\n", "x/a", DIRECTORY, True),
    "leading-slash-anchors": ("/a\n", "a", FILE, True),
    "leading-slash-misses-deeper": ("/a\n", "x/a", FILE, None),
    "inner-slash-anchors": ("x/a\n", "x/a", FILE, True),
    "inner-slash-misses-deeper": ("x/a\n", "y/x/a", FILE, None),
    "anchored-directory-only": ("x/a/\n", "x/a", DIRECTORY, True),
    "star": ("*.txt\n", "a.txt", FILE, True),
    "star-at-depth": ("*.txt\n", "x/a.txt", FILE, True),
    "star-matches-nothing": ("a*\n", "a", FILE, True),
    "star-matches-a-dot-name": ("*\n", ".hidden", FILE, True),
    "question": ("a?c\n", "abc", FILE, True),
    "question-needs-one": ("a?c\n", "ac", FILE, None),
    "class": ("a[bc]\n", "ac", FILE, True),
    "class-misses": ("a[bc]\n", "ad", FILE, None),
    "class-range": ("a[0-9]\n", "a7", FILE, True),
    "class-bang": ("a[!b]\n", "ac", FILE, True),
    "class-bang-misses": ("a[!b]\n", "ab", FILE, None),
    "class-caret": ("a[^b]\n", "ac", FILE, True),
    "class-caret-misses": ("a[^b]\n", "ab", FILE, None),
    "class-closing-bracket-first": ("a[]]\n", "a]", FILE, True),
    "class-literal-dash-last": ("a[b-]\n", "a-", FILE, True),
    "class-literal-dash-first": ("a[-b]\n", "a-", FILE, True),
    "class-escaped-bracket": ("a[\\]x]\n", "a]", FILE, True),
    "class-escaped-range-end": ("a[a-\\c]\n", "ab", FILE, True),
    "class-set-characters": ("a[&&~~||]\n", "a&", FILE, True),
    "regex-characters-are-literal": ("a.(b)+{1}|$\n", "a.(b)+{1}|$", FILE, True),
    "dot-is-literal": ("a.c\n", "abc", FILE, None),
    "escaped-star": ("a\\*\n", "a*", FILE, True),
    "escaped-star-is-literal": ("a\\*\n", "ab", FILE, None),
    "leading-double-star-at-top": ("**/a\n", "a", FILE, True),
    "leading-double-star-deep": ("**/a\n", "x/y/a", FILE, True),
    "leading-double-star-with-path": ("**/x/a\n", "y/x/a", FILE, True),
    "leading-double-star-whole-name": ("**/a\n", "xa", FILE, None),
    "middle-double-star-zero": ("x/**/a\n", "x/a", FILE, True),
    "middle-double-star-many": ("x/**/a\n", "x/y/z/a", FILE, True),
    "middle-double-star-whole-folders": ("x/**/a\n", "x/ya", FILE, None),
    "two-middle-double-stars": ("x/**/**/a\n", "x/a", FILE, True),
    "trailing-double-star-inside": ("x/**\n", "x/a", FILE, True),
    "trailing-double-star-deep": ("x/**\n", "x/a/b", FILE, True),
    "trailing-double-star-not-the-folder": ("x/**\n", "x", DIRECTORY, None),
    "other-double-star-is-a-star": ("a**c\n", "abbc", FILE, True),
    "other-double-star-stops-at-slash": ("x/a**c\n", "x/a/c", FILE, None),
    "double-star-before-a-name": ("x/**a\n", "x/y/a", FILE, None),
    "double-star-alone": ("**\n", "x/y", FILE, True),
    "double-star-ending-a-name-matches-in-it": ("x/a**\n", "x/abc", FILE, True),
    "double-star-after-a-name-then-slash": ("x/a**/c\n", "x/a/b/c", FILE, None),
    "negation": ("!a\n", "a", FILE, False),
    "negation-misses": ("!a\n", "b", FILE, None),
}


@pytest.mark.parametrize(
    ("text", "path", "is_directory", "answer"), PATTERNS.values(), ids=PATTERNS.keys()
)
def test_pattern_table(text, path, is_directory, answer):
    rules = IgnoreRules.parse(text, base="")

    assert rules.decide(path, is_directory=is_directory) is answer


@pytest.mark.parametrize("pattern", ["x*a", "x?a", "x[!b]a", "x[^b]a", "x[+-0]a", "/x*a"])
def test_no_wildcard_or_class_matches_a_slash(pattern):
    rules = IgnoreRules.parse(f"y/{pattern.lstrip('/')}\n", base="")

    assert rules.decide("y/x/a", is_directory=False) is None


@pytest.mark.parametrize(
    ("text", "answer"),
    [
        ("*.txt\n!a.txt\n", False),
        ("!a.txt\n*.txt\n", True),
        ("*.txt\n!a.txt\na.*\n", True),
        ("*.log\n!b.log\n", None),
    ],
)
def test_the_last_matching_pattern_in_a_file_wins(text, answer):
    assert IgnoreRules.parse(text, base="").decide("a.txt", is_directory=False) is answer


@pytest.mark.parametrize(
    ("pattern", "path", "answer"),
    [
        ("a", "sub/a", True),
        ("a", "sub/deeper/a", True),
        ("a", "a", None),
        ("a", "other/a", None),
        ("a", "sub-more/a", None),
        ("/a", "sub/a", True),
        ("/a", "sub/deeper/a", None),
        ("x/a", "sub/x/a", True),
        ("x/a", "x/a", None),
        ("**", "sub", None),
        ("sub", "sub", None),
    ],
)
def test_a_pattern_under_a_base_applies_only_below_it(pattern, path, answer):
    rules = IgnoreRules.parse(f"{pattern}\n", base="sub")

    assert rules.decide(path, is_directory=False) is answer


def test_a_base_of_several_folders_is_taken_whole():
    rules = IgnoreRules.parse("/a\n", base="one/two")

    assert rules.decide("one/two/a", is_directory=False) is True
    assert rules.decide("one/a", is_directory=False) is None


@pytest.mark.parametrize("pattern", ["Keep.txt", "*.TXT", "x/Keep.txt", "K[e]ep.txt"])
def test_a_positive_pattern_is_case_sensitive(pattern):
    rules = IgnoreRules.parse(f"{pattern}\n", base="")

    assert rules.decide("x/keep.txt", is_directory=False) is None


@pytest.mark.parametrize("pattern", ["!Keep.txt", "!*.TXT", "!x/KEEP.txt", "!K[E]ep.txt"])
def test_a_negation_matches_ignoring_case(pattern):
    rules = IgnoreRules.parse(f"*.txt\n{pattern}\n", base="")

    assert rules.decide("x/keep.txt", is_directory=False) is False


@pytest.mark.parametrize(
    "text",
    ["a\r\nb\r\n", "\ufeffa\r\nb", "a  \r\nb/\r\n"],
    ids=["crlf", "byte-order-mark", "spaces-before-crlf"],
)
def test_a_crlf_line_and_a_leading_byte_order_mark_are_dropped(text):
    rules = IgnoreRules.parse(text, base="")

    assert rules.decide("a", is_directory=False) is True
    assert rules.decide("b", is_directory=True) is True
    # A mark left on a first line would hide its `!`.
    negation = IgnoreRules.parse("\ufeff!a\r\n", base="")
    assert negation.decide("a", is_directory=False) is False


@pytest.mark.parametrize(
    "pattern",
    ["a[z-a]", "a[", "a[bc", "a[]", "a[!]", "a[\\", "a[[:digit:]]", "a[x[:alpha:]]", "a\\",
     "![z-a]"],
)
def test_an_untranslatable_pattern_raises(pattern):
    with pytest.raises(UntranslatablePattern):
        IgnoreRules.parse(f"fine\n{pattern}\n", base="")


def test_a_line_holding_no_pattern_matches_nothing_not_even_the_empty_path():
    rules = IgnoreRules.parse("\n!\n/\n!/\n", base="")

    assert rules.decide("", is_directory=True) is None


def _rules(*files: tuple[str, str]) -> list[IgnoreRules]:
    return [IgnoreRules.parse(text, base=base) for base, text in files]


@pytest.mark.parametrize(
    ("files", "ignored"),
    [
        # `info/exclude` is lowest, then the top's file, then each deeper one.
        ([("", "a\n"), ("", "!a\n")], False),
        ([("", "!a\n"), ("", "a\n")], True),
        ([("", ""), ("", "a\n"), ("sub", "!a\n")], False),
        ([("", ""), ("", "!a\n"), ("sub", "a\n")], True),
        ([("", "a\n"), ("", ""), ("sub", "b\n")], True),
        ([("", "b\n"), ("sub", "c\n")], False),
        ([], False),
    ],
)
def test_a_deeper_file_overrides_and_the_top_overrides_info_exclude(files, ignored):
    assert is_ignored("sub/a", is_directory=False, rules=_rules(*files)) is ignored


def test_is_ignored_asks_each_file_whether_the_path_is_a_directory():
    rules = _rules(("", "a/\n"))

    assert is_ignored("a", is_directory=True, rules=rules) is True
    assert is_ignored("a", is_directory=False, rules=rules) is False
