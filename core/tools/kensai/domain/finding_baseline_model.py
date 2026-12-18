"""The finding baseline's values, and the few rules that need no input.

`kensai.domain.finding_baseline` re-exports every name here; a caller imports them from there.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import PurePosixPath

SCANNERS = ("semgrep", "gitleaks")
TOOLS_PREFIX = "core/tools/"

_FULL_COMMIT_ID = re.compile(r"[0-9a-f]{40}")


class Outcome(str, Enum):
    NOT_A_WEAKNESS = "not-a-weakness"
    ACCEPTED = "accepted"
    TO_FIX = "to-fix"


@dataclass(frozen=True)
class Finding:
    """One finding of a scan. `line` is where the scan reports it and is not part of `identity`."""

    scanner: str
    rule: str
    path: str
    line: int
    identity: str


@dataclass(frozen=True)
class Entry:
    scanner: str
    rule: str
    path: str
    identity: str
    outcome: Outcome
    reason: str


@dataclass(frozen=True)
class Baseline:
    commit: str
    semgrep_version: str
    gitleaks_version: str
    entries: tuple[Entry, ...]


class InputRefused(Exception):
    """An input cannot be used. Each cause is one line, without the `refused: ` prefix."""

    def __init__(self, causes: Sequence[str]) -> None:
        super().__init__("; ".join(causes))
        self.causes = tuple(causes)


class BaselineRefused(InputRefused):
    """The baseline cannot be used. `commit` is the full commit id it names, or `None`.

    A refused baseline may still name a valid commit, and `check` judges the commit it is given
    against that one in the same run, so every cause of the run is reported together.
    """

    def __init__(self, causes: Sequence[str], *, commit: str | None) -> None:
        super().__init__(causes)
        self.commit = commit


def identity_of(matched: bytes) -> str:
    """`sha256:` and the digest of the matched bytes, so the identity holds none of the text."""
    return f"sha256:{hashlib.sha256(matched).hexdigest()}"


def is_full_commit_id(text: str) -> bool:
    return _FULL_COMMIT_ID.fullmatch(text) is not None


def is_inside_core_tools(path: str) -> bool:
    """A path the scanners may report: relative, under `core/tools/`, with no `..` part."""
    parts = PurePosixPath(path).parts
    return path.startswith(TOOLS_PREFIX) and ".." not in parts


def finding_order(finding: Finding) -> tuple[str, int, str, str]:
    return (finding.path, finding.line, finding.scanner, finding.rule)
