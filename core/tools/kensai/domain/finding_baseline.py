"""The finding baseline's judgement: which findings of a scan a baseline holds, and whether it is
complete.

A finding is the same as an entry when the scanner, the rule, the path and the identity of the
matched text are all the same; the line is not part of it. Identical findings are counted: where a
scan holds `k` findings of one identity and the baseline `j` entries, the first `min(j, k)`
findings in `finding_order` are held and the rest are new. `check_findings` pairs them the same
way, so its untriaged findings are the very occurrences `split_findings` calls new.

Nothing here writes a file: the inputs are read through the `FileSystem` they are handed.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from kensai.domain.finding_baseline_inputs import read_baseline, read_scan
from kensai.domain.finding_baseline_model import (
    SCANNERS,
    Baseline,
    BaselineRefused,
    Entry,
    Finding,
    InputRefused,
    Outcome,
    finding_order,
    identity_of,
    is_full_commit_id,
)

__all__ = [
    "SCANNERS",
    "Baseline",
    "BaselineRefused",
    "Completeness",
    "Entry",
    "Finding",
    "InputRefused",
    "Outcome",
    "Split",
    "check_findings",
    "finding_order",
    "identity_of",
    "is_full_commit_id",
    "read_baseline",
    "read_scan",
    "split_findings",
]


@dataclass(frozen=True)
class Split:
    held: tuple[Finding, ...]
    new: tuple[Finding, ...]


@dataclass(frozen=True)
class Completeness:
    untriaged: tuple[Finding, ...]
    unmatched: tuple[Entry, ...]

    @property
    def complete(self) -> bool:
        return not self.untriaged and not self.unmatched


def split_findings(baseline: Baseline, findings: Sequence[Finding]) -> Split:
    held, new, _ = _pair(baseline, findings)
    return Split(held=held, new=new)


def check_findings(baseline: Baseline, findings: Sequence[Finding]) -> Completeness:
    _, new, unmatched = _pair(baseline, findings)
    return Completeness(untriaged=new, unmatched=unmatched)


def _pair(
    baseline: Baseline, findings: Sequence[Finding]
) -> tuple[tuple[Finding, ...], tuple[Finding, ...], tuple[Entry, ...]]:
    """The findings held, the findings new, and the entries no finding is paired with."""
    available = Counter(_identity_key(entry) for entry in baseline.entries)
    paired: Counter[tuple[str, str, str, str]] = Counter()
    held: list[Finding] = []
    new: list[Finding] = []
    for finding in sorted(findings, key=finding_order):
        key = _identity_key(finding)
        if paired[key] < available[key]:
            paired[key] += 1
            held.append(finding)
        else:
            new.append(finding)
    used: Counter[tuple[str, str, str, str]] = Counter()
    unmatched: list[Entry] = []
    for entry in baseline.entries:
        key = _identity_key(entry)
        if used[key] < paired[key]:
            used[key] += 1
        else:
            unmatched.append(entry)
    unmatched.sort(key=lambda entry: (entry.path, entry.scanner, entry.rule))
    return tuple(held), tuple(new), tuple(unmatched)


def _identity_key(item: Finding | Entry) -> tuple[str, str, str, str]:
    return (item.scanner, item.rule, item.path, item.identity)
