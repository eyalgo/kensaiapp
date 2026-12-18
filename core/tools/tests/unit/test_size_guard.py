"""The judgment of the size guard: which touched files refuse a commit, and in what words."""

from __future__ import annotations

import pytest

from kensai.domain.code_quality.model import Population
from kensai.domain.size_guard import Reading, TouchedFile, judge


def _python(base_lines: int, lines: int, path: str = "src/big.py") -> TouchedFile:
    return TouchedFile(path, "Python", Population.PRODUCTION, base_lines, lines)


def _test_file(base_lines: int, lines: int) -> TouchedFile:
    return TouchedFile("tests/test_big.py", "Python", Population.TEST, base_lines, lines)


def _test_kept_over(base_lines: int, lines: int) -> str:
    return (
        f"tests/test_big.py: this test file has {base_lines} counted lines at the base and "
        f"{lines} in this commit, over its budget of 800, and this commit does not shrink it."
    )


def _test_taken_over(base_lines: int, lines: int) -> str:
    return (
        f"tests/test_big.py: this test file has {base_lines} counted lines at the base and "
        f"{lines} in this commit, so this commit takes it over its budget of 800."
    )


def _kept_over(path: str, base_lines: int, lines: int) -> str:
    return (
        f"{path}: this file has {base_lines} counted lines at the base and {lines} in this "
        "commit, over its budget of 400, and this commit does not shrink it."
    )


def _taken_over(path: str, base_lines: int, lines: int) -> str:
    return (
        f"{path}: this file has {base_lines} counted lines at the base and {lines} in this "
        "commit, so this commit takes it over its budget of 400."
    )


def test_a_big_file_that_shrinks_passes():
    assert judge([_python(500, 499)]) == []


def test_a_big_file_deleted_passes():
    assert judge([_python(500, 0)]) == []


def test_a_big_file_brought_within_budget_passes():
    assert judge([_python(500, 400)]) == []


def test_a_big_file_that_grows_is_refused():
    assert judge([_python(500, 501)]) == [_kept_over("src/big.py", 500, 501)]


def test_a_big_file_that_keeps_its_size_is_refused():
    assert judge([_python(500, 500)]) == [_kept_over("src/big.py", 500, 500)]


def test_a_file_that_crosses_the_budget_is_refused():
    assert judge([_python(400, 401)]) == [_taken_over("src/big.py", 400, 401)]


def test_a_file_created_over_budget_is_refused():
    assert judge([_python(0, 401)]) == [_taken_over("src/big.py", 0, 401)]


@pytest.mark.parametrize(("base_lines", "lines"), [(300, 400), (400, 300), (400, 400)])
def test_a_file_within_budget_at_both_ends_is_never_judged(base_lines, lines):
    assert judge([_python(base_lines, lines)]) == []


def test_one_line_per_refused_file_sorted_by_path():
    files = [
        _python(500, 600, "z.py"),
        _python(500, 400, "m.py"),
        _python(0, 401, "a.py"),
    ]

    assert judge(files) == [_taken_over("a.py", 0, 401), _kept_over("z.py", 500, 600)]


@pytest.mark.parametrize(
    "language", ["JavaScript", "Python", "Rust", "Shell", "Swift", "TypeScript"]
)
def test_each_registered_language_has_the_budget_its_conventions_state(language):
    touched = TouchedFile("f", language, Population.PRODUCTION, base_lines=0, lines=401)

    assert judge([touched]) == [_taken_over("f", 0, 401)]


def test_no_file_gives_no_line():
    assert judge([]) == []


def test_a_test_file_at_800_is_within_and_801_over():
    assert judge([_test_file(0, 800)]) == []
    assert judge([_test_file(0, 801)]) == [_test_taken_over(0, 801)]


def test_a_big_test_file_that_shrinks_passes():
    assert judge([_test_file(985, 984)]) == []


def test_a_big_test_file_deleted_passes():
    assert judge([_test_file(985, 0)]) == []


@pytest.mark.parametrize("lines", [986, 985])
def test_a_big_test_file_that_grows_or_keeps_its_size_is_refused(lines):
    assert judge([_test_file(985, lines)]) == [_test_kept_over(985, lines)]


def test_a_test_file_within_800_at_both_ends_is_never_judged():
    assert judge([_test_file(500, 700)]) == []


def test_a_production_file_is_still_held_to_400():
    assert judge([_python(0, 401)]) == [_taken_over("src/big.py", 0, 401)]


@pytest.mark.parametrize(
    ("base_lines", "line"),
    [
        (500, "a.py: this file has 500 counted lines at the base and 501 at the branch's tip, "
              "over its budget of 400, and the branch does not shrink it."),
        (400, "a.py: this file has 400 counted lines at the base and 501 at the branch's tip, "
              "so the branch takes it over its budget of 400."),
    ],
    ids=["not-shrunk", "taken-over"],
)
def test_a_branch_reading_words_its_lines_for_the_branch(base_lines, line):
    files = [TouchedFile("a.py", "Python", Population.PRODUCTION, base_lines, 501)]

    assert judge(files, Reading.BRANCH) == [line]
