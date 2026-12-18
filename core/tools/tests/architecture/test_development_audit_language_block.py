"""Layer 6 — the audit reads each kind of developer run's language block by its own rule.

A run that took a saved review result opens no packet, so its block holds lines a run that made the
review may not write. These cases hold the audit's text for both kinds, and the evidence on the
branch that tells them apart. Every case reads the committed files.
"""

from __future__ import annotations

from pathlib import Path

AUDIT = (
    Path(__file__).resolve().parents[4]
    / "skills" / "kensaiapp-auditor" / ".claude" / "skills" / "development-audit" / "SKILL.md"
)
NO_SAVED_CLAUSE = "`<concern> → no saved clause — bears on …`"
PAUSE_CLAUSE = "`<concern> → clause in … not in the saved result`"


def language_bullets() -> str:
    """Lens 7's bullets on the implementer's closing commit, whitespace collapsed."""
    text = AUDIT.read_text(encoding="utf-8")
    opening = "**`development-implementation`** — the closing commit's three blocks:"
    bullets = text.split(opening, 1)[1].split("- **The Step 1b block is present", 1)[0]
    return " ".join(bullets.split())


def test_lens_7_tells_the_two_kinds_of_run_apart_by_branch_evidence() -> None:
    bullets = language_bullets()

    for evidence in (
        "the newest `developer: <key> — review saved` commit before the marker",
        "between that commit and the marker, on the branch's first-parent line, stands a commit "
        "that shows a run ended: a pause commit, an earlier closing marker, or a commit another "
        "seat made for this change",
        "the marker's `Run:` name differs from the one in `review_result.md` as that commit holds "
        "it, and the time in the marker's name is later than that commit's time, both read in UTC",
        "Otherwise it is the reviewing run's",
        "A marker with no `Run:` line is judged by the first of the two alone",
    ):
        assert evidence in bullets


def test_a_later_run_is_accounted_for_by_either_new_form() -> None:
    bullets = language_bullets()

    assert (
        "**Of a later run**, a concern is accounted for by a quoted clause, a bore-on-nothing "
        f"line, a floor line, {NO_SAVED_CLAUSE} or {PAUSE_CLAUSE}"
    ) in bullets
    assert "A missing quote, or a packet not opened, is no finding" in bullets


def test_either_new_form_on_a_reviewing_run_is_a_finding() -> None:
    assert (
        f"**Of a reviewing run**, {NO_SAVED_CLAUSE} or {PAUSE_CLAUSE} in its block is a finding"
    ) in language_bullets()


def test_the_checks_on_a_later_runs_block_are_kept() -> None:
    [kept] = [
        sentence for sentence in language_bullets().split(". ")
        if sentence.startswith("Each of these is still a finding on a later run's block:")
    ]

    for finding in (
        "a resolved language that does not match the project",
        "a quote that does not match the packet",
        "a verdict the quoted words do not support",
        "a bore-on-nothing line that what the run wrote or ran makes false",
        "a concern accounted for nowhere",
    ):
        assert finding in kept


def test_a_branch_with_no_saved_review_leaves_the_reviewing_run() -> None:
    assert "as it is where the branch holds no such commit" in language_bullets()
