"""The chain consumes evidence, not metric parsers or analyzer processes."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class QualityStepResult:
    completed: bool
    identity: str = ""
    report: str = ""
    summary: str = ""
    outcome: str = "failed"
    diagnostic: str = ""
    reused: bool = False


class QualityStep:
    def valid(self, change) -> bool:
        raise NotImplementedError

    def run(self, change, *, owners_mac: bool = False) -> QualityStepResult:
        raise NotImplementedError
