"""The size guard's judgment: a big file a commit or a branch changes ends it smaller.

A file is judged against its language's budget for its kind, a production file's or a test file's,
with its counted lines at the base and in what is being judged, a commit or a branch's tip
(`developer_standards.md` § *One job, within a budget*). Nothing here reaches the machine.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from kensai.domain.code_quality.budget import BUDGETS, fails_its_budget
from kensai.domain.code_quality.model import Population

__all__ = ["Reading", "TouchedFile", "judge"]

__version__ = "1.2.0"

_KIND = {Population.PRODUCTION: "file", Population.TEST: "test file"}
_SIZES = "{path}: this {kind} has {base_lines} counted lines at the base and {lines} "


class Reading(Enum):
    """What is being judged, which decides how a refusal is worded."""

    COMMIT = "commit"
    BRANCH = "branch"


_NOT_SHRUNK = {
    Reading.COMMIT: _SIZES + "in this commit, over its budget of {budget}, and this commit does "
    "not shrink it.",
    Reading.BRANCH: _SIZES + "at the branch's tip, over its budget of {budget}, and the branch "
    "does not shrink it.",
}
_TAKEN_OVER = {
    Reading.COMMIT: _SIZES + "in this commit, so this commit takes it over its budget of "
    "{budget}.",
    Reading.BRANCH: _SIZES + "at the branch's tip, so the branch takes it over its budget of "
    "{budget}.",
}


@dataclass(frozen=True)
class TouchedFile:
    """A source file whose content the commit or the branch changes, sized on both sides."""

    path: str
    """From the repository's top folder, with forward slashes."""
    language: str
    """A registered language, as the budget tables name it."""
    population: Population
    """Production or test, which decides the budget."""
    base_lines: int
    """Counted lines at the base; 0 for a file the commit creates."""
    lines: int
    """Counted lines in the commit or at the branch's tip; 0 for a file it deletes."""


def judge(files: Iterable[TouchedFile], reading: Reading = Reading.COMMIT) -> list[str]:
    """Return one line for each refused file, sorted by path, worded for `reading`.

    A file is refused when it is left over its budget with no fewer counted lines than at the
    base.
    """
    return [
        _refusal(file, reading)
        for file in sorted(files, key=lambda touched: touched.path)
        if fails_its_budget(file.lines, file.base_lines, _budget(file))
    ]


def _budget(file: TouchedFile) -> int:
    return BUDGETS[file.population][file.language]


def _refusal(file: TouchedFile, reading: Reading) -> str:
    budget = _budget(file)
    words = (_NOT_SHRUNK if file.base_lines > budget else _TAKEN_OVER)[reading]
    return words.format(
        path=file.path, kind=_KIND[file.population], base_lines=file.base_lines,
        lines=file.lines, budget=budget,
    )
