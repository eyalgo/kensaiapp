"""The words that relabel a small change full."""

from __future__ import annotations

from kensai.domain import relabel

KEY = "2026-09-15_add-due-dates"
RELABEL = ("f0f0f0", f"senior-engineer: {KEY} — relabelled full")


def test_is_relabel_answers_for_its_own_key():
    assert relabel.is_relabel(KEY, f"senior-engineer: {KEY} — relabelled full") is True


def test_is_relabel_does_not_answer_for_another_key():
    subject = f"senior-engineer: {KEY} — relabelled full"
    assert relabel.is_relabel("2026-12-18_other", subject) is False


def test_relabelled_request_changes_only_the_first_small_after_the_label():
    text = "# Request\n**Lane:** small (not small again)\nthe small print\n"
    assert relabel.relabelled_request(text, small="small") == (
        "# Request\n**Lane:** full (not small again)\nthe small print\n"
    )


def test_relabelled_request_keeps_crlf():
    text = "# Request\r\n**Lane:** small\r\nbody\r\n"
    expected = "# Request\r\n**Lane:** full\r\nbody\r\n"
    assert relabel.relabelled_request(text, small="small") == expected


def test_relabelled_request_leaves_a_text_with_no_label_as_it_was():
    text = "# Request\nsmall words\n"
    assert relabel.relabelled_request(text, small="small") == text


def test_the_relabel_subject_words_are_the_ones_the_commit_carries():
    assert relabel.RELABELLED == "relabelled full"
    assert f"{KEY} — {relabel.RELABELLED}" in RELABEL[1]
