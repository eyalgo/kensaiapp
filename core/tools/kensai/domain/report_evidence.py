"""Which checks one security report is evidence through.

A report is evidence through a check when it holds that check's evidence statement and no
statement that the check did not run. A scanner states its result on its own line under
`## Scanners`; the dependency audit states `uv audit`'s summary under `## Dependency audit`. Only
those places make a report evidence. A statement that a check did not run counts in the check's own
place, and on every other line of the report, its title and its verdict line included.

On such another line the not-run words are `not run`, with any whitespace between the two, and
`skipped`. A line names a check where it holds `dependency audit`, `osv-scanner`, `semgrep` or
`gitleaks`, wherever that stands, inside a longer word too, `_` around it included. Names and words
are matched in any letter case. The line withholds a check where the check's name stands in the
stretch of one of its not-run words, unless that word is a `skipped` that withholds nothing for the
check, as below. No other reading of the line withholds anything.

The not-run words, and `none`, `it`, `they`, `which` and the helping words below, count only as
whole words: each is read only where no character that joins a word stands right before or right
after it, and the start and the end of the line join nothing. A letter, a digit and `_` join a
word, so `_skipped_`, `_not run_`, `not_run` and `_none_` hold none of these words. Every other
character parts words, `-`, `'`, `*` and a backtick among them. Wherever this text names a letter,
it means a letter of any script (`é`, `ж`), and wherever it names a digit, a digit or other number
character of any script (`2`, `²`, `½`). An accent written as a mark of its own after a letter
(U+0301) is neither, so it parts words.

A line is cut into pieces at `.`, `?` or `!` followed by whitespace, at `;`, at `:` followed by
whitespace, at `—` or `–` with whitespace on each side, and at every table bar `|`. A tab is
whitespace as much as a space is. The stretch starts as the piece the words sit in:
- where the words sit inside a `(` that opens in their own piece, the stretch ends where the
  innermost such bracket closes, before or after the piece's end. A bracket that never closes
  changes nothing;
- words that open their piece, with nothing before them in it but characters that are neither
  letters nor digits, the helping words and `which`, also take the piece before, or everything
  before them in the line where that piece ends at a table bar. `_`, alone or in a run, is such a
  character, as is a U+0301 standing alone, while a `_` joined to a letter or a digit is part of
  that word, so `_was_` is neither a helping word nor such characters around one;
- words that open the line's first piece also take the second where the first ends at a `:`
  followed by whitespace, with nothing between the words and that `:` but characters that are
  neither letters nor digits, `_` and a lone U+0301 among them as above, the helping words and
  `which`;
- words straight after `it` or `they`, with only whitespace and helping words between (`which` is
  not one), also take everything before them in the line.
The helping words are exactly `was`, `were`, `is`, `are`, `did`, `does`, `do`, `could`, `has`,
`have`, `had` and `been`.

A `skipped` withholds nothing in two cases only:
- straight after the count `0`, with only whitespace between and no letter, digit, `_`, `.` or `,`
  just before the `0`: for every check;
- straight after `was` or `were`, where a `none` stands before it in its own piece: for every check
  not named between the first such `none` and the `skipped`. A check named there is withheld.

WHY THE PATTERNS ARE CODE AND NOT CATALOGUE DATA: a catalogue that could add a pattern could turn
silence, or a check that did not run, into evidence.

Pure: it reads the text it is handed and nothing else.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum


class Check(str, Enum):
    """A check a security report records, by the one name every document gives it."""

    DEPENDENCY_AUDIT = "dependency audit"
    OSV_SCANNER = "osv-scanner"
    SEMGREP = "Semgrep CE"
    GITLEAKS = "gitleaks"


_SCANNERS_HEADING = "## Scanners"
_AUDIT_HEADING = "## Dependency audit"
_SECTION_END = ("# ", "## ")

# What a line holds when it names a check, compared with letter case ignored.
_NAMED_AS = {
    Check.DEPENDENCY_AUDIT: "dependency audit",
    Check.OSV_SCANNER: "osv-scanner",
    Check.SEMGREP: "semgrep",
    Check.GITLEAKS: "gitleaks",
}

# Case-sensitive: `uv audit`'s own summary, searched in text whose whitespace runs are one space.
_AUDIT_SUMMARY = re.compile(
    r"\bFound (?:no known vulnerabilities|[0-9]+ known vulnerabilit(?:y|ies))\b"
)
_OWN_LINE_DID_NOT_RUN = re.compile(r"did\s+not\s+run", re.IGNORECASE)
_AUDIT_OPENS_WITHOUT_RUNNING = re.compile(r"\s*(?:skipped|did\s+not\s+run)", re.IGNORECASE)
_NOT_RUN_ELSEWHERE = re.compile(r"\bnot\s+run\b|\bskipped\b", re.IGNORECASE)
_SKIPPED = "skipped"

_LABEL_END = ":"
_TABLE_BAR = "|"
_CLAUSE_BOUNDARY = re.compile(r"[.?!](?=\s)|;|:(?=\s)|(?<=\s)[—–](?=\s)|\|")
_AUXILIARY = r"(?:was|were|is|are|did|does|do|could|has|have|had|been)"
# What may stand before the not-run words in a clause that names nothing they could be said of:
# list markers, emphasis, punctuation, and the words that only carry them.
_NO_SUBJECT = re.compile(rf"(?:[\W_]|\b(?:{_AUXILIARY}|which)\b)*", re.IGNORECASE)
_PRONOUN_BEFORE = re.compile(rf"\b(?:it|they)\b(?:\s+{_AUXILIARY}\b)*\s*\Z", re.IGNORECASE)
# `10 skipped` and `1,000 skipped` are counts of something skipped; only a bare `0` is none.
_ZERO_BEFORE = re.compile(r"(?<![\w.,])0\s+\Z")
_NONE_BEFORE = re.compile(r"\bnone\b.*\b(?:was|were)\s+\Z", re.IGNORECASE)


@dataclass(frozen=True)
class _Clause:
    """One stretch of a line between two boundaries, and the boundary that ends it."""

    start: int
    end: int
    ended_by: str


@dataclass(frozen=True)
class _OwnPlace:
    """What a report holds in one check's own place, and which lines make that place up."""

    line_numbers: frozenset[int]
    states_a_result: bool
    states_it_did_not_run: bool


def evidenced_checks(text: str) -> frozenset[Check]:
    """Return the checks through which a report holding `text` is evidence."""
    lines = [line.removesuffix("\r") for line in text.split("\n")]
    sections = _section_line_numbers(lines)
    return frozenset(check for check in Check if _is_evidence(check, lines, sections))


def _section_line_numbers(lines: Sequence[str]) -> dict[str, list[int]]:
    """The numbers of the lines inside each section the rule reads, a repeated one read as one."""
    sections: dict[str, list[int]] = {_SCANNERS_HEADING: [], _AUDIT_HEADING: []}
    current: list[int] | None = None
    for number, line in enumerate(lines):
        if line.startswith(_SECTION_END):
            current = sections.get(line.rstrip())
        elif current is not None:
            current.append(number)
    return sections


def _is_evidence(check: Check, lines: Sequence[str], sections: dict[str, list[int]]) -> bool:
    if check is Check.DEPENDENCY_AUDIT:
        place = _audit_place(lines, sections[_AUDIT_HEADING])
    else:
        place = _scanner_place(check, lines, sections[_SCANNERS_HEADING])
    return (
        place.states_a_result
        and not place.states_it_did_not_run
        and not _said_not_run_elsewhere(check, lines, place.line_numbers)
    )


def _scanner_place(check: Check, lines: Sequence[str], section: Sequence[int]) -> _OwnPlace:
    """A scanner's own place: every line of `## Scanners` that opens with its name."""
    opening = f"- {check.value}:".lower()
    own = [number for number in section if lines[number].lower().startswith(opening)]
    result = re.compile(
        rf"- {re.escape(check.value)}: [^—]+ — (?:found nothing|[0-9]+ findings, [0-9]+ counted)"
    )
    return _OwnPlace(
        line_numbers=frozenset(own),
        states_a_result=any(result.match(lines[number]) for number in own),
        states_it_did_not_run=any(_OWN_LINE_DID_NOT_RUN.search(lines[number]) for number in own),
    )


def _audit_place(lines: Sequence[str], section: Sequence[int]) -> _OwnPlace:
    """The audit's own place is its section's first non-blank line; its result is anywhere in it."""
    first = next((number for number in section if lines[number].strip()), None)
    collapsed = " ".join(" ".join(lines[number] for number in section).split())
    return _OwnPlace(
        line_numbers=frozenset() if first is None else frozenset({first}),
        states_a_result=_AUDIT_SUMMARY.search(collapsed) is not None,
        states_it_did_not_run=(
            first is not None and _AUDIT_OPENS_WITHOUT_RUNNING.match(lines[first]) is not None
        ),
    )


def _said_not_run_elsewhere(check: Check, lines: Sequence[str], own: frozenset[int]) -> bool:
    return any(
        _says_not_run_of(check, line) for number, line in enumerate(lines) if number not in own
    )


def _says_not_run_of(check: Check, line: str) -> bool:
    """Whether some not-run words of `line` are, or could be, said of `check`."""
    clauses = _clauses(line)
    for words in _NOT_RUN_ELSEWHERE.finditer(line):
        index = max(i for i, clause in enumerate(clauses) if clause.start <= words.start())
        if _says_nothing_skipped(check, line, clauses[index], words):
            continue
        if _NAMED_AS[check] in _stretch(line, clauses, index, words).lower():
            return True
    return False


def _clauses(line: str) -> list[_Clause]:
    clauses: list[_Clause] = []
    start = 0
    for boundary in _CLAUSE_BOUNDARY.finditer(line):
        clauses.append(_Clause(start, boundary.start(), boundary.group()))
        start = boundary.end()
    clauses.append(_Clause(start, len(line), ""))
    return clauses


def _says_nothing_skipped(
    check: Check, line: str, clause: _Clause, words: re.Match[str]
) -> bool:
    """Whether this `skipped` says the part skipped is nothing, so it is not said of `check`.

    A `none … was skipped` that names the check between `none` and `skipped`, as in `none of
    the files are Python, so Semgrep was skipped`, could say the check was skipped: it clears
    nothing for that check.
    """
    if words.group().lower() != _SKIPPED:
        return False
    if _ZERO_BEFORE.search(line, 0, words.start()):
        return True
    none = _NONE_BEFORE.search(line, clause.start, words.start())
    return none is not None and _NAMED_AS[check] not in none.group().lower()


def _stretch(line: str, clauses: Sequence[_Clause], index: int, words: re.Match[str]) -> str:
    """The part of `line` the not-run `words`, found in `clauses[index]`, are said of."""
    clause = clauses[index]
    start, end = clause.start, clause.end
    bracket_end = _enclosing_bracket_end(line, clause.start, words.start())
    if bracket_end is not None:
        end = bracket_end
    opens_clause = _NO_SUBJECT.fullmatch(line, clause.start, words.start()) is not None
    if opens_clause and index > 0:
        before = clauses[index - 1]
        start = 0 if before.ended_by == _TABLE_BAR else before.start
    if opens_clause and _is_bare_label(line, clauses, index, words):
        end = max(end, clauses[1].end)
    if _PRONOUN_BEFORE.search(line, 0, words.start()):
        start = 0
    return line[start:end]


def _is_bare_label(
    line: str, clauses: Sequence[_Clause], index: int, words: re.Match[str]
) -> bool:
    """Whether the line's first clause is the not-run words alone, ended by a colon."""
    first = clauses[0]
    return (
        index == 0
        and first.ended_by == _LABEL_END
        and _NO_SUBJECT.fullmatch(line, words.end(), first.end) is not None
    )


def _enclosing_bracket_end(line: str, clause_start: int, position: int) -> int | None:
    """Where the bracket closes that opens in the clause and holds `position`; None if neither."""
    opened: list[int] = []
    for index in range(clause_start, position):
        if line[index] == "(":
            opened.append(index)
        elif line[index] == ")" and opened:
            opened.pop()
    if not opened:
        return None
    depth = 0
    for index in range(opened[-1], len(line)):
        if line[index] == "(":
            depth += 1
        elif line[index] == ")":
            depth -= 1
            if depth == 0:
                return index + 1
    return None
