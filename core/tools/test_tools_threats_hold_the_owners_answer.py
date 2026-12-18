"""The tools threats file holds the owner's answer it was copied from, word for word.

WHY THIS EXISTS
    `core/tools/docs/threats.md` carries the owner's answer of 2026-12-09, item 3.9 of the deleted
    `architecture_open_issues.md`, split into two headed parts. The tools product has no NFDR, so
    this file is the only place the answer lives, and `development-security` reads it from here.
    Without a check, a later edit could reword a boundary or drop one and nothing would fail.

    The answer is the one line that held it, line 155 of that file at commit 1575e9ff2, committed
    beside this test as data in `test_data/tools_threats_owners_answer.txt`, byte for byte. Each
    boundary and the list of threat classes is held to appear in `threats.md` verbatim. Neither
    file is edited here.

    The answer is committed as data, not read from git, because a test reads nothing of the
    repository's history (`core/doctrine/engineering/testing_doctrine.md` § *A test reads nothing
    of the machine it runs on*): a shallow clone or a copy published without history carries none
    of it. The copy matches the commit's line; `git show 1575e9ff2:<that file>` shows it by hand.
"""

from __future__ import annotations

from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
THREATS = HERE / "docs" / "threats.md"
ANSWER = HERE / "test_data" / "tools_threats_owners_answer.txt"

ANSWER_PREFIX = "- **Answer:** "

BOUNDARY_COUNT = 9
BOUNDARY_ENDS = ("; (", ". Threat classes", " (owner's answer)")
CLASSES_START = "Threat classes to resist — "
CLASSES_END = " Added on the owner's word:"

HEADINGS = ("## Trust boundaries", "## Threat classes")


def _read_answer_line() -> str:
    """The answer's committed line, asserted to be one line beginning as the answer does."""
    lines = ANSWER.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1, "the answer's data file holds more than its one line"
    assert lines[0].startswith(ANSWER_PREFIX), "the data file does not hold the owner's answer"
    return lines[0][len(ANSWER_PREFIX) :]


def _boundaries(answer: str) -> list[str]:
    """Each numbered boundary: its marker to the first of three ends, a `;` or `.` dropped."""
    found = []
    for number in range(1, BOUNDARY_COUNT + 1):
        start = answer.find(f"({number}) ")
        assert start != -1, f"marker ({number}) is missing from the owner's answer"
        after = start + len(f"({number}) ")
        ends = [answer.find(end, after) for end in BOUNDARY_ENDS]
        end = min(position for position in ends if position != -1)
        found.append(answer[start:end].rstrip(";."))
    return found


def _class_list(answer: str) -> str:
    """The threat classes, from after their lead-in to the full stop before the added boundaries."""
    start = answer.index(CLASSES_START) + len(CLASSES_START)
    return answer[start : answer.index(CLASSES_END, start)]


@pytest.fixture(scope="module")
def answer() -> str:
    return _read_answer_line()


@pytest.fixture(scope="module")
def threats() -> str:
    return THREATS.read_text(encoding="utf-8")


@pytest.mark.parametrize("heading", HEADINGS)
def test_each_heading_appears_exactly_once(threats: str, heading: str) -> None:
    assert threats.splitlines().count(heading) == 1


def test_the_answer_holds_nine_boundaries(answer: str) -> None:
    assert len(_boundaries(answer)) == BOUNDARY_COUNT


@pytest.mark.parametrize("number", range(1, BOUNDARY_COUNT + 1))
def test_each_boundary_appears_verbatim(answer: str, threats: str, number: int) -> None:
    boundary = _boundaries(answer)[number - 1]
    assert boundary in threats, f"boundary ({number}) is not in threats.md word for word"


def test_the_class_list_appears_verbatim(answer: str, threats: str) -> None:
    classes = _class_list(answer)
    assert classes.endswith(".")
    assert classes in threats, "the threat-class list is not in threats.md word for word"
