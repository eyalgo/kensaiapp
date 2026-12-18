"""The ask of the architect: one change's record of it, and every decision the chain makes on it.

A run of `implementation` or `code-integrity` leaves an ask when the cycle check fails on an import
cycle between parts. This module decides how the chain answers one ask, whether an amended file has
landed, and what each answer writes into the walk's history. Pure: it reaches nothing outside what
it is handed.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from enum import Enum

ASKERS = frozenset({"implementation", "code-integrity"})
ACCEPTED = "accepted"
_DESIGN_FILE = "change_design.md"
_DESIGN_LINES = ("Publishes text:", "Needs a plan:")


class ArchitectAskPhase(str, Enum):
    """Where an accepted ask is: the design is being amended, the plan is being amended, or the
    walk has returned to the seat that asked. A closed set that is written to disk and read back."""

    DESIGN = "design"
    PLAN = "plan"
    RETURN = "return"


@dataclass
class ArchitectAsks:
    """What one change keeps across every walk of it: every ask of the architect the chain has
    answered, and the accepted ask not yet returned to its asker."""

    answered: list = field(default_factory=list)
    open: dict | None = None

    def accepted(self) -> dict | None:
        """The accepted entry, or `None` when the chain has accepted none on this change."""
        return next((entry for entry in self.answered if entry["answer"] == ACCEPTED), None)

    def step_owed(self) -> str | None:
        """The step an open ask owes the walk: `design` or `plan` while the phase names it, the
        asker's step once the amendment has landed. `None` when no ask is open."""
        if self.open is None:
            return None
        phase = self.open["phase"]
        if phase in (ArchitectAskPhase.DESIGN.value, ArchitectAskPhase.PLAN.value):
            return phase
        return self.open["asker"]

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: dict) -> "ArchitectAsks":
        """Unknown keys ignored, as the record of an ask of QA reads."""
        names = {entry.name for entry in fields(cls)}
        return cls(**{name: value for name, value in data.items() if name in names})


@dataclass(frozen=True)
class AskAccepted:
    """The ask is accepted; `line` is the history line the walk records."""

    line: str


@dataclass(frozen=True)
class AskTurnedDown:
    """The ask is turned down and the walk goes on; `why` is the turn-down's reason."""

    why: str


@dataclass(frozen=True)
class AskHalts:
    """The ask is turned down and the walk halts; `why` is the turn-down's reason and `halt` the
    halt's reason."""

    why: str
    halt: str


def accepted_line(step: str, reason: str) -> str:
    return f"{step} asked the architect — {reason} — running design again"


def turned_down_line(step: str, why: str) -> str:
    return f"{step} asked the architect — turned down: {why}"


def return_line(last_step: str, asker: str) -> str:
    return f"{last_step} landed — back to {asker}"


QA_TURNED_DOWN_BY_ACCEPTED = "an ask of the architect from the same run was accepted"
QA_TURNED_DOWN_BY_HALT = "the run's ask of the architect halted the walk"


def qa_turned_down_by_accepted_line(step: str) -> str:
    return f"{step} asked QA — turned down: {QA_TURNED_DOWN_BY_ACCEPTED}"


def qa_turned_down_by_halt_line(step: str) -> str:
    return f"{step} asked QA — turned down: {QA_TURNED_DOWN_BY_HALT}"


def answer(step_id: str, key: str, design_in_lane: bool, reason: str,
           asks: ArchitectAsks) -> AskAccepted | AskTurnedDown | AskHalts:
    """The first check that holds decides, in this order: the step is no asker, the lane has no
    design step, the reason is empty, an ask was already accepted on the change."""
    if step_id not in ASKERS:
        return AskTurnedDown("only implementation and code-integrity may ask")
    if not design_in_lane:
        return AskTurnedDown("the lane runs no design step")
    if not reason.strip():
        return AskTurnedDown("no reason given")
    spent = asks.accepted()
    if spent is not None:
        why = (f"{step_id} has spent its one ask" if spent["step"] == step_id
               else "the architect's pass has already run on this change")
        return AskHalts(why, f"cross-part-cycle-remains — {step_id} asked the architect again "
                             f"on {key}: {reason}")
    return AskAccepted(accepted_line(step_id, reason))


def amendment_refusal(file_name: str, changed_since_ask: bool, words_at_ask: tuple | None,
                      words_now: tuple | None) -> str | None:
    """`None` when the amended file landed: a commit since the ask changed it and, for the design,
    both first words (`Publishes text:`, `Needs a plan:`) are those recorded at the ask. Otherwise
    the `no-amendment` halt reason, naming which check failed."""
    if not changed_since_ask:
        return f"no-amendment — no commit since the ask changed {file_name}"
    if file_name != _DESIGN_FILE:
        return None
    for line, then, now in zip(_DESIGN_LINES, words_at_ask, words_now):
        if then != now:
            return (f"no-amendment — the amended design's {line} line reads {now} "
                    f"where it read {then}")
    return None
