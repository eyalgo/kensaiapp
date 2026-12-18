"""Layer 1 — the commit-msg check that refuses a developer commit whose phase prompt the run was
never handed.

Every case writes a commit-message file and a ledger file in a temporary folder and hands the
environment in; the merge detection is handed in too, because a merge is git's state and the
check reads it through one call.
"""

from __future__ import annotations

from io import StringIO
from pathlib import Path

import pytest
from unittest.mock import create_autospec

from kensai.domain.phase_ledger import cap_fired_line, handed_line
from kensai.entrypoints.check_phase_commit import LEDGER_VARIABLE, main, merge_in_progress
from datetime import datetime, timezone

KEY = "2026-12-09_a-change"
AT = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)
DEVELOPER = "Role: Developer\nSurface: Claude Code"

TASK_REFUSAL = (
    "phase_prompt: refused commit — a task commit needs the build prompt, "
    "which this run was never handed"
)
DEFERRAL_REFUSAL = (
    "phase_prompt: refused commit — a deferral commit needs the deferral prompt, "
    "which this run was never handed"
)
PAUSE_REFUSAL = (
    "phase_prompt: refused commit — a pause commit needs the pause prompt, "
    "which this run was never handed"
)
CLOSE_REFUSAL = (
    "phase_prompt: refused commit — a closing commit needs the close prompt, "
    "which this run was never handed"
)


def _merge(in_progress: bool):
    """A checked mock of the merge detection, answering `in_progress`."""
    return create_autospec(merge_in_progress, return_value=in_progress)


def _read_text(path: str) -> str | None:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError:
        return None


def _check(
    tmp_path: Path,
    subject: str,
    *,
    handed: tuple[str, ...] = (),
    trailers: str = DEVELOPER,
    with_ledger: bool = True,
    merge: bool = False,
) -> tuple[int, str]:
    """Run the check on a message with `subject` and a ledger that holds `handed`; the exit status
    and what it printed on stderr."""
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text(f"{subject}\n\nA body line.\n\n{trailers}\n", encoding="utf-8")
    ledger = tmp_path / "run.phases.jsonl"
    ledger.write_text("".join(handed_line(phase, AT) for phase in handed), encoding="utf-8")
    environ = {LEDGER_VARIABLE: str(ledger)} if with_ledger else {}
    stderr = StringIO()
    status = main(
        [str(message)],
        environ,
        read_text=_read_text,
        is_merge=_merge(merge),
        stderr=stderr,
    )
    return status, stderr.getvalue()


def test_a_task_commit_without_build_is_refused(tmp_path):
    status, err = _check(
        tmp_path, "developer: task 3 lowercase-names — red", handed=("review",)
    )

    assert status == 1
    assert err == TASK_REFUSAL + "\n"


def test_each_suffix_of_a_task_commit_needs_build(tmp_path):
    for suffix in ("", " — red", " — green", " — refactor", " — in-progress"):
        status, err = _check(tmp_path, f"developer: task 3 lowercase-names{suffix}")
        assert (status, err) == (1, TASK_REFUSAL + "\n"), suffix


def test_a_task_commit_with_build_passes(tmp_path):
    status, err = _check(
        tmp_path, "developer: task 3 lowercase-names — red", handed=("review", "build")
    )

    assert (status, err) == (0, "")


def test_a_deferral_needs_the_deferral_prompt(tmp_path):
    subject = "developer: task 4 x — deferred"

    refused = _check(tmp_path, subject, handed=("review", "build"))
    handed = _check(tmp_path, subject, handed=("review", "deferral"))

    assert refused == (1, DEFERRAL_REFUSAL + "\n")
    assert handed == (0, "")


def test_a_pause_needs_the_pause_prompt(tmp_path):
    subject = f"developer: {KEY} — implementation paused after task 5"

    refused = _check(tmp_path, subject, handed=("review", "build"))
    handed = _check(tmp_path, subject, handed=("review", "build", "pause"))

    assert refused == (1, PAUSE_REFUSAL + "\n")
    assert handed == (0, "")


def test_a_closing_marker_needs_the_close_prompt(tmp_path):
    subject = f"developer: {KEY} — implementation complete"

    refused = _check(tmp_path, subject, handed=("review", "build"))
    handed = _check(tmp_path, subject, handed=("review", "build", "close"))

    assert refused == (1, CLOSE_REFUSAL + "\n")
    assert handed == (0, "")


@pytest.mark.parametrize(
    "subject",
    [
        f"developer: {KEY} — review saved",
        f"developer: {KEY} — implementation halted",
        f"developer: {KEY} — deferred decision",
    ],
)
def test_another_subject_passes(tmp_path, subject):
    assert _check(tmp_path, subject) == (0, "")


def test_another_role_passes(tmp_path):
    status, err = _check(
        tmp_path,
        "developer: task 3 lowercase-names — red",
        trailers="Role: Senior Engineer\nSurface: Claude Code",
    )

    assert (status, err) == (0, "")


def test_no_ledger_passes(tmp_path):
    status, err = _check(
        tmp_path, "developer: task 3 lowercase-names — red", with_ledger=False
    )

    assert (status, err) == (0, "")


def test_a_merge_passes(tmp_path):
    status, err = _check(
        tmp_path, "developer: task 3 lowercase-names — red", merge=True
    )

    assert (status, err) == (0, "")


def test_a_ledger_that_cannot_be_read_counts_as_holding_no_prompt(tmp_path):
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text(
        f"developer: task 3 x — red\n\n{DEVELOPER}\n", encoding="utf-8"
    )
    stderr = StringIO()

    status = main(
        [str(message)],
        {LEDGER_VARIABLE: str(tmp_path / "missing.phases.jsonl")},
        read_text=_read_text,
        is_merge=_merge(False),
        stderr=stderr,
    )

    assert (status, stderr.getvalue()) == (1, TASK_REFUSAL + "\n")


def test_a_cap_line_in_the_ledger_hands_no_prompt(tmp_path):
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text(
        f"developer: {KEY} — implementation paused after task 5\n\n{DEVELOPER}\n",
        encoding="utf-8",
    )
    ledger = tmp_path / "run.phases.jsonl"
    ledger.write_text(cap_fired_line(AT), encoding="utf-8")
    stderr = StringIO()

    status = main(
        [str(message)],
        {LEDGER_VARIABLE: str(ledger)},
        read_text=_read_text,
        is_merge=_merge(False),
        stderr=stderr,
    )

    assert (status, stderr.getvalue()) == (1, PAUSE_REFUSAL + "\n")


def test_comment_lines_of_git_do_not_hide_the_subject(tmp_path):
    message = tmp_path / "COMMIT_EDITMSG"
    message.write_text(
        f"# Please enter the message\ndeveloper: task 3 x — red\n\n{DEVELOPER}\n",
        encoding="utf-8",
    )
    stderr = StringIO()

    status = main(
        [str(message)],
        {LEDGER_VARIABLE: str(tmp_path / "none")},
        read_text=_read_text,
        is_merge=_merge(False),
        stderr=stderr,
    )

    assert (status, stderr.getvalue()) == (1, TASK_REFUSAL + "\n")


def test_a_missing_message_file_argument_is_silence(tmp_path):
    stderr = StringIO()

    status = main(
        [], {LEDGER_VARIABLE: "x"}, read_text=_read_text, is_merge=_merge(False), stderr=stderr
    )

    assert (status, stderr.getvalue()) == (0, "")
