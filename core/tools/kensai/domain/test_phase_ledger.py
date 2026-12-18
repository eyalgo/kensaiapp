"""Tests of a run's ledger lines: how each is rendered and how a ledger's text is read back."""

from __future__ import annotations

from datetime import datetime, timezone

from kensai.domain.phase_ledger import cap_fired_line, handed_line, read_ledger

AT = datetime(2026, 12, 9, 15, 16, 45, tzinfo=timezone.utc)


def test_a_handed_line_reads_back_as_its_phase():
    reading = read_ledger(handed_line("build", AT))

    assert reading.handed == ("build",)


def test_handed_phases_keep_their_order():
    text = handed_line("review", AT) + handed_line("build", AT) + handed_line("close", AT)

    assert read_ledger(text).handed == ("review", "build", "close")


def test_a_cap_line_reads_as_cap_fired():
    with_cap = handed_line("build", AT) + cap_fired_line(AT)

    assert read_ledger(with_cap).cap_fired is True
    assert read_ledger(handed_line("build", AT)).cap_fired is False


def test_a_line_that_does_not_parse_is_skipped():
    text = handed_line("review", AT) + '{"event": "handed", "ph\n' + "not json at all\n"
    text += "[1, 2]\n" + handed_line("build", AT)

    assert read_ledger(text).handed == ("review", "build")


def test_an_empty_ledger_has_no_phase_and_no_cap():
    reading = read_ledger("")

    assert reading.handed == ()
    assert reading.cap_fired is False


def test_each_rendered_line_ends_with_one_newline():
    text = handed_line("review", AT) + cap_fired_line(AT)

    assert text.count("\n") == 2
    assert text.endswith("\n")
    assert len(text.splitlines()) == 2


def test_the_time_is_written_in_utc():
    assert '"2026-12-09T15:16:45Z"' in handed_line("build", AT)
    assert '"2026-12-09T15:16:45Z"' in cap_fired_line(AT)
