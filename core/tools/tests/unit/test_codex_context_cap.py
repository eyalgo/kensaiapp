"""Pure Codex cap policy, including every silent input boundary."""
from dataclasses import FrozenInstanceError
from pathlib import Path
import json
import pytest
from kensai.domain.codex_context_cap import CapCheck, requested_check, pause_notice

PAYLOAD = b'{"transcript_path":"/transcript.jsonl"}'
MESSAGE = (
    "Context is 1001 tokens, over the 1000-token cap this run was given. "
    "Finish the task in progress through its last commit, then make the pause commit "
    "— subject `developer: <key> — implementation paused after task <N>`, "
    "N being the last task you committed — on the instance worktree, and end the run. "
    "A fresh developer resumes from the next task."
)


@pytest.mark.parametrize("cap", ["1000", " 1000 ", "001000", "\t1000\n"])
def test_valid_check_preserves_transcript_and_positive_cap(cap):
    check = requested_check(PAYLOAD, cap)
    assert check == CapCheck(Path("/transcript.jsonl"), 1000)
    with pytest.raises(FrozenInstanceError):
        check.cap = 5


@pytest.mark.parametrize("cap", ["", " ", "0", "000", "-5", "+5", "1_000", "1.5", "٣", "１２", "abc"])
def test_invalid_cap_has_no_check(cap):
    assert requested_check(PAYLOAD, cap) is None


@pytest.mark.parametrize("stdin", [b"{", b"\xff", b"null", b"4", b"[]", b'"x"', b"{}",
    b'{"transcript_path":null}', b'{"transcript_path":0}', b'{"transcript_path":[]}',
    b'{"transcript_path":""}'])
def test_invalid_hook_payload_has_no_check(stdin):
    assert requested_check(stdin, "1000") is None


@pytest.mark.parametrize("size", [None, 0, 999, 1000])
def test_only_strictly_over_cap_emits_pause(size):
    assert pause_notice(size, 1000) is None


def test_pause_notice_matches_published_contract():
    notice = pause_notice(1001, 1000)
    assert notice.endswith("\n") and not notice.endswith("\n\n")
    assert len(notice.splitlines()) == 1
    assert json.loads(notice) == {"hookSpecificOutput": {
        "hookEventName": "PostToolUse", "additionalContext": MESSAGE,
    }}
    assert "1000002 tokens" in json.loads(pause_notice(1000002, 1000001))[
        "hookSpecificOutput"]["additionalContext"]
