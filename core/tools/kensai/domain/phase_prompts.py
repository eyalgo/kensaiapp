"""The decision whether a developer run may be handed a phase's prompt, and the commit map.

WHY THIS EXISTS: a developer run read the prompt of a phase it had not reached, and nothing
stopped it. The program that hands the prompts out asks this module, which reads only a snapshot of
the run's state, so the rule holds the same way for the program and for the tests that pin it.

Every refusal is a whole line, written out for its state: a line put together from a shared prefix
and a shared reason is the fragment assembly the change's published words rule out.

Pure: it reaches nothing outside what it is handed.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from kensai.domain.review_result import Standing

__version__ = "1.1.0"


class Phase(Enum):
    """The nine phases of a developer run, by their command-line name."""

    REVIEW = "review"
    RESUME = "resume"
    LANDING = "landing"
    DEFERRAL = "deferral"
    BUILD = "build"
    PAUSE = "pause"
    CLOSE = "close"
    ASK_QA = "ask-qa"
    ASK_ARCHITECT = "ask-architect"

    @property
    def prompt_file(self) -> str:
        """The prompt file this phase hands out, under the skill's `prompts/` folder."""
        return self.value.replace("-", "_") + ".md"


class CommitKind(Enum):
    """The four developer commits whose phase prompt the run must have been handed."""

    TASK = "task"
    DEFERRAL = "deferral"
    PAUSE = "pause"
    CLOSE = "close"


_COMMIT_PHASE = {
    CommitKind.TASK: Phase.BUILD,
    CommitKind.DEFERRAL: Phase.DEFERRAL,
    CommitKind.PAUSE: Phase.PAUSE,
    CommitKind.CLOSE: Phase.CLOSE,
}


def required_phase(kind: CommitKind) -> Phase:
    """The phase whose prompt a commit of this kind needs the run to have been handed."""
    return _COMMIT_PHASE[kind]


@dataclass(frozen=True)
class PhaseState:
    """What the checks read about one run, each fact its own field.

    `plan_has_tasks` and `all_tasks_done` are the chain's own reading of the plan. A change with no
    plan tasks has `plan_has_tasks` false. The ledger fields say what this run's ledger holds.
    """

    resume_after_positive: bool
    review: Standing
    plan_has_tasks: bool
    all_tasks_done: bool
    integrity_report: bool
    qa_ask_owed: bool
    ledger_present: bool
    ledger_phases: tuple[str, ...]
    cap_fired: bool


@dataclass(frozen=True)
class Handed:
    """The phase's prompt may be handed to the run."""


@dataclass(frozen=True)
class Refused:
    """The phase's prompt may not be handed; `line` is the whole stderr line that says why."""

    line: str


_REVIEW_UNSAVED = {
    Phase.LANDING: (
        "phase_prompt: refused landing — the review has not saved its result in this run"
    ),
    Phase.DEFERRAL: (
        "phase_prompt: refused deferral — the review has not saved its result in this run"
    ),
    Phase.BUILD: "phase_prompt: refused build — the review has not saved its result in this run",
}
_REVIEW_NO_RECORD = {
    Phase.LANDING: (
        "phase_prompt: refused landing — the saved review result does not count, because it "
        "carries no readable record of what it was made from"
    ),
    Phase.DEFERRAL: (
        "phase_prompt: refused deferral — the saved review result does not count, because it "
        "carries no readable record of what it was made from"
    ),
    Phase.BUILD: (
        "phase_prompt: refused build — the saved review result does not count, because it "
        "carries no readable record of what it was made from"
    ),
}
_REVIEW_STALE = {
    Phase.LANDING: (
        "phase_prompt: refused landing — the saved review result no longer counts, because a "
        "document it was made from has changed since it was saved"
    ),
    Phase.DEFERRAL: (
        "phase_prompt: refused deferral — the saved review result no longer counts, because a "
        "document it was made from has changed since it was saved"
    ),
    Phase.BUILD: (
        "phase_prompt: refused build — the saved review result no longer counts, because a "
        "document it was made from has changed since it was saved"
    ),
}
_REVIEW_REFUSALS = {
    Standing.UNSAVED: _REVIEW_UNSAVED,
    Standing.NO_RECORD: _REVIEW_NO_RECORD,
    Standing.STALE: _REVIEW_STALE,
}
_NO_RESUME_SETTING = (
    "phase_prompt: refused resume — KENSAIAPP_RESUME_AFTER, the resume setting, "
    "is not a positive whole number"
)
_NO_TASK_LEFT = "phase_prompt: refused build — no task is left to build"
_CAP_NOT_FIRED = "phase_prompt: refused pause — the context cap has not fired in this run"
_TASK_STILL_OPEN = "phase_prompt: refused close — a task is still to build or defer"
_BUILD_NOT_HANDED = "phase_prompt: refused close — the build prompt has not been handed to this run"


def verdict(phase: Phase, state: PhaseState) -> Handed | Refused:
    """Whether `phase`'s prompt may be handed to a run in `state`."""
    if phase is Phase.RESUME:
        return Handed() if state.resume_after_positive else Refused(_NO_RESUME_SETTING)
    if phase in _REVIEW_UNSAVED:
        if state.review is not Standing.COUNTS:
            return Refused(_REVIEW_REFUSALS[state.review][phase])
        if phase is Phase.BUILD and not _work_left(state):
            return Refused(_NO_TASK_LEFT)
        return Handed()
    if phase is Phase.PAUSE:
        return Handed() if state.cap_fired else Refused(_CAP_NOT_FIRED)
    if phase is Phase.CLOSE:
        return _close_verdict(state)
    return Handed()


def _work_left(state: PhaseState) -> bool:
    """Whether the run has something to build: any one clause of the build check holds."""
    task_left = state.plan_has_tasks and not state.all_tasks_done
    return (
        task_left
        or not state.plan_has_tasks
        or state.integrity_report
        or state.qa_ask_owed
        or Phase.CLOSE.value in state.ledger_phases
    )


def _close_verdict(state: PhaseState) -> Handed | Refused:
    if state.plan_has_tasks:
        return Handed() if state.all_tasks_done else Refused(_TASK_STILL_OPEN)
    built = Phase.BUILD.value in state.ledger_phases
    return Handed() if built or not state.ledger_present else Refused(_BUILD_NOT_HANDED)
