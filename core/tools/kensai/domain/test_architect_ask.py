"""Tests of the ask of the architect's record and of every decision made on it."""

from __future__ import annotations

from kensai.domain.architect_ask import (
    ASKERS,
    ArchitectAskPhase,
    ArchitectAsks,
    AskAccepted,
    AskHalts,
    AskTurnedDown,
    accepted_line,
    amendment_refusal,
    answer,
    qa_turned_down_by_accepted_line,
    qa_turned_down_by_halt_line,
    return_line,
    turned_down_line,
)

KEY = "2026-01-01_a-change"
REASON = "kensai.domain.a imports kensai.ports.b at line 3 and the reverse at line 9"


def _accepted_by(step: str) -> ArchitectAsks:
    return ArchitectAsks(answered=[{"step": step, "reason": REASON, "answer": "accepted"}])


def test_ask_from_another_step_is_turned_down():
    outcome = answer("design", KEY, True, REASON, ArchitectAsks())

    assert outcome == AskTurnedDown("only implementation and code-integrity may ask")


def test_ask_in_a_lane_with_no_design_step_is_turned_down():
    outcome = answer("implementation", KEY, False, REASON, ArchitectAsks())

    assert outcome == AskTurnedDown("the lane runs no design step")


def test_ask_with_an_empty_reason_is_turned_down():
    outcome = answer("implementation", KEY, True, "", ArchitectAsks())

    assert outcome == AskTurnedDown("no reason given")


def test_ask_with_a_reason_of_spaces_and_blank_lines_is_turned_down():
    outcome = answer("code-integrity", KEY, True, "  \n \n", ArchitectAsks())

    assert outcome == AskTurnedDown("no reason given")


def test_answer_checks_the_step_before_the_lane():
    outcome = answer("qa", KEY, False, REASON, ArchitectAsks())

    assert outcome == AskTurnedDown("only implementation and code-integrity may ask")


def test_the_seat_that_spent_its_ask_is_told_so_and_the_walk_halts():
    outcome = answer("implementation", KEY, True, REASON, _accepted_by("implementation"))

    assert isinstance(outcome, AskHalts)
    assert outcome.why == "implementation has spent its one ask"


def test_the_other_seat_is_told_the_pass_has_run_and_the_walk_halts():
    outcome = answer("code-integrity", KEY, True, REASON, _accepted_by("implementation"))

    assert isinstance(outcome, AskHalts)
    assert outcome.why == "the architect's pass has already run on this change"


def test_the_halt_reason_names_step_key_and_reason():
    outcome = answer("implementation", KEY, True, REASON, _accepted_by("implementation"))

    assert outcome.halt == (
        f"cross-part-cycle-remains — implementation asked the architect again on {KEY}: {REASON}")


def test_a_first_ask_with_a_reason_is_accepted():
    outcome = answer("implementation", KEY, True, REASON, ArchitectAsks())

    assert outcome == AskAccepted(
        f"implementation asked the architect — {REASON} — running design again")


def test_a_turned_down_earlier_ask_does_not_spend_the_one_ask():
    asks = ArchitectAsks(answered=[
        {"step": "implementation", "reason": "", "answer": "turned down: no reason given"}])

    assert isinstance(answer("implementation", KEY, True, REASON, asks), AskAccepted)


def test_step_owed_follows_the_phase():
    def owed(phase):
        asks = ArchitectAsks(open={"asker": "code-integrity", "phase": phase.value, "since": "x",
                                   "publishes_text": "no", "needs_a_plan": "yes"})
        return asks.step_owed()

    assert owed(ArchitectAskPhase.DESIGN) == "design"
    assert owed(ArchitectAskPhase.PLAN) == "plan"
    assert owed(ArchitectAskPhase.RETURN) == "code-integrity"
    assert ArchitectAsks().step_owed() is None


def test_accepted_is_the_accepted_entry_or_none():
    assert ArchitectAsks().accepted() is None
    assert _accepted_by("implementation").accepted()["step"] == "implementation"


def test_amendment_refused_when_no_commit_since_the_ask_changed_the_file():
    refusal = amendment_refusal("change_design.md", False, ("no", "yes"), ("no", "yes"))

    assert refusal == "no-amendment — no commit since the ask changed change_design.md"


def test_amendment_refused_when_a_first_word_changed():
    refusal = amendment_refusal("change_design.md", True, ("no", "yes"), ("yes", "yes"))

    assert refusal == ("no-amendment — the amended design's Publishes text: line reads yes "
                       "where it read no")


def test_amendment_refused_when_the_plan_word_changed():
    refusal = amendment_refusal("change_design.md", True, ("no", "yes"), ("no", "no"))

    assert refusal == ("no-amendment — the amended design's Needs a plan: line reads no "
                       "where it read yes")


def test_amendment_accepted_when_both_first_words_held():
    assert amendment_refusal("change_design.md", True, ("no", "yes"), ("no", "yes")) is None


def test_a_plan_amendment_needs_a_changed_file_and_no_word_check():
    assert amendment_refusal("tl_instruction.md", True, ("no", "yes"), ("yes", "no")) is None
    assert amendment_refusal("tl_instruction.md", False, None, None) == (
        "no-amendment — no commit since the ask changed tl_instruction.md")


def test_record_round_trips_through_json_and_ignores_unknown_keys():
    asks = ArchitectAsks(
        answered=[{"step": "implementation", "reason": REASON, "answer": "accepted"}],
        open={"asker": "implementation", "phase": "plan", "since": "abc",
              "publishes_text": "no", "needs_a_plan": "yes"})

    assert ArchitectAsks.from_json(asks.to_json()) == asks
    assert ArchitectAsks.from_json({**asks.to_json(), "extra": 1}) == asks


def test_askers_are_the_two_seats():
    assert ASKERS == frozenset({"implementation", "code-integrity"})


def test_history_lines_read_as_the_spec_words_them():
    assert accepted_line("implementation", "a cycle") == (
        "implementation asked the architect — a cycle — running design again")
    assert turned_down_line("code-integrity", "no reason given") == (
        "code-integrity asked the architect — turned down: no reason given")
    assert return_line("plan", "implementation") == "plan landed — back to implementation"
    assert qa_turned_down_by_accepted_line("implementation") == (
        "implementation asked QA — turned down: an ask of the architect from the same run "
        "was accepted")
    assert qa_turned_down_by_halt_line("code-integrity") == (
        "code-integrity asked QA — turned down: the run's ask of the architect halted the walk")
