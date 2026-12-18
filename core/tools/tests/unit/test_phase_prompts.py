"""Layer 1 — tests of the decision whether a phase's prompt may be handed to a run, and of the
commit map."""

from __future__ import annotations

from dataclasses import replace

import pytest
from kensai.domain.phase_prompts import (
    CommitKind,
    Handed,
    Phase,
    PhaseState,
    Refused,
    required_phase,
    verdict,
)
from kensai.domain.review_result import Standing

# An empty state: nothing saved, nothing landed, no ledger. Each test changes only what it is about.
EMPTY = PhaseState(
    resume_after_positive=False,
    review=Standing.UNSAVED,
    plan_has_tasks=True,
    all_tasks_done=False,
    integrity_report=False,
    qa_ask_owed=False,
    ledger_present=True,
    ledger_phases=(),
    cap_fired=False,
)
REVIEWED = replace(EMPTY, review=Standing.COUNTS)
ALL_LANDED = replace(REVIEWED, all_tasks_done=True)


def _line(outcome) -> str:
    assert isinstance(outcome, Refused), outcome
    return outcome.line


def test_review_and_the_two_asks_are_always_handed():
    for phase in (Phase.REVIEW, Phase.ASK_QA, Phase.ASK_ARCHITECT):
        assert verdict(phase, EMPTY) == Handed()


def test_each_phase_names_its_prompt_file():
    assert Phase.ASK_QA.prompt_file == "ask_qa.md"
    assert Phase.ASK_ARCHITECT.prompt_file == "ask_architect.md"
    plain = [p for p in Phase if p not in (Phase.ASK_QA, Phase.ASK_ARCHITECT)]
    assert len(plain) == 7
    assert [p.prompt_file for p in plain] == [f"{p.value}.md" for p in plain]
    assert len(Phase) == 9


def test_resume_needs_the_setting():
    assert _line(verdict(Phase.RESUME, EMPTY)) == (
        "phase_prompt: refused resume — KENSAIAPP_RESUME_AFTER, the resume setting, "
        "is not a positive whole number"
    )
    assert verdict(Phase.RESUME, replace(EMPTY, resume_after_positive=True)) == Handed()


@pytest.mark.parametrize("phase", [Phase.LANDING, Phase.DEFERRAL, Phase.BUILD])
def test_landing_deferral_and_build_need_a_saved_review_result(phase):
    assert _line(verdict(phase, EMPTY)) == (
        f"phase_prompt: refused {phase.value} — the review has not saved its result in this run"
    )
    assert verdict(phase, REVIEWED) == Handed()


@pytest.mark.parametrize("phase", [Phase.LANDING, Phase.DEFERRAL, Phase.BUILD])
def test_a_result_with_no_record_is_refused_with_its_own_line(phase):
    state = replace(EMPTY, review=Standing.NO_RECORD)

    assert _line(verdict(phase, state)) == (
        f"phase_prompt: refused {phase.value} — the saved review result does not count, because it "
        "carries no readable record of what it was made from"
    )


@pytest.mark.parametrize("phase", [Phase.LANDING, Phase.DEFERRAL, Phase.BUILD])
def test_a_stale_result_is_refused_with_its_own_line(phase):
    state = replace(EMPTY, review=Standing.STALE)

    assert _line(verdict(phase, state)) == (
        f"phase_prompt: refused {phase.value} — the saved review result no longer counts, because "
        "a document it was made from has changed since it was saved"
    )
    standings = (Standing.UNSAVED, Standing.NO_RECORD, Standing.STALE)
    lines = {_line(verdict(phase, replace(EMPTY, review=each))) for each in standings}
    assert len(lines) == 3


@pytest.mark.parametrize("standing", [Standing.NO_RECORD, Standing.STALE])
def test_the_review_refusal_comes_before_the_no_task_refusal(standing):
    state = replace(ALL_LANDED, review=standing)

    assert _line(verdict(Phase.BUILD, state)) == _line(
        verdict(Phase.BUILD, replace(EMPTY, review=standing))
    )


@pytest.mark.parametrize(
    "phase", [p for p in Phase if p not in (Phase.LANDING, Phase.DEFERRAL, Phase.BUILD)]
)
def test_no_other_phase_depends_on_the_review_result(phase):
    bases = (EMPTY, ALL_LANDED, replace(ALL_LANDED, resume_after_positive=True, cap_fired=True))

    for base in bases:
        decisions = {verdict(phase, replace(base, review=each)) for each in Standing}
        assert len(decisions) == 1, (phase, base, decisions)


def test_build_is_refused_when_no_work_is_left():
    assert _line(verdict(Phase.BUILD, ALL_LANDED)) == (
        "phase_prompt: refused build — no task is left to build"
    )


@pytest.mark.parametrize(
    "state",
    [
        pytest.param(REVIEWED, id="a-task-is-left"),
        pytest.param(replace(ALL_LANDED, plan_has_tasks=False), id="no-plan-tasks"),
        pytest.param(replace(ALL_LANDED, integrity_report=True), id="integrity-report"),
        pytest.param(replace(ALL_LANDED, qa_ask_owed=True), id="qa-ask-owed"),
        pytest.param(replace(ALL_LANDED, ledger_phases=("review", "close")), id="close-handed"),
    ],
)
def test_each_work_left_clause_alone_lets_build_through(state):
    assert verdict(Phase.BUILD, state) == Handed()


def test_pause_needs_the_cap_to_have_fired():
    assert _line(verdict(Phase.PAUSE, EMPTY)) == (
        "phase_prompt: refused pause — the context cap has not fired in this run"
    )
    assert verdict(Phase.PAUSE, replace(EMPTY, cap_fired=True)) == Handed()


def test_close_needs_every_task_landed_or_deferred():
    assert _line(verdict(Phase.CLOSE, REVIEWED)) == (
        "phase_prompt: refused close — a task is still to build or defer"
    )
    assert verdict(Phase.CLOSE, ALL_LANDED) == Handed()


def test_close_on_a_change_with_no_tasks():
    no_plan = replace(EMPTY, plan_has_tasks=False)

    assert _line(verdict(Phase.CLOSE, no_plan)) == (
        "phase_prompt: refused close — the build prompt has not been handed to this run"
    )
    assert verdict(Phase.CLOSE, replace(no_plan, ledger_phases=("review", "build"))) == Handed()
    assert verdict(Phase.CLOSE, replace(no_plan, ledger_present=False)) == Handed()


def test_a_run_with_no_ledger_is_judged_by_the_same_checks():
    no_ledger = replace(REVIEWED, ledger_present=False)

    assert verdict(Phase.BUILD, no_ledger) == Handed()
    assert isinstance(verdict(Phase.PAUSE, no_ledger), Refused)
    assert isinstance(verdict(Phase.CLOSE, no_ledger), Refused)


def test_each_commit_kind_needs_its_phase():
    assert required_phase(CommitKind.TASK) is Phase.BUILD
    assert required_phase(CommitKind.DEFERRAL) is Phase.DEFERRAL
    assert required_phase(CommitKind.PAUSE) is Phase.PAUSE
    assert required_phase(CommitKind.CLOSE) is Phase.CLOSE
    assert len(CommitKind) == 4
