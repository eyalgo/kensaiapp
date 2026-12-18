"""Pure notice policy; transcript interpretation stays behind the telemetry gateway."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

_MESSAGE = (
    "Context is {size} tokens, over the {cap}-token cap this run was given. "
    "Finish the task in progress through its last commit, then make the pause commit "
    "— subject `developer: <key> — implementation paused after task <N>`, "
    "N being the last task you committed — on the instance worktree, and end the run. "
    "A fresh developer resumes from the next task."
)


@dataclass(frozen=True)
class CapCheck:
    """An eligible hook request, with no transcript access performed."""

    transcript: Path
    cap: int


def requested_check(stdin: bytes, raw_cap: str) -> CapCheck | None:
    """Validate the ASCII positive cap and hook object without touching the transcript."""
    cap = raw_cap.strip()
    if not cap or not cap.isascii() or not cap.isdecimal():
        return None
    try:
        count = int(cap)
        payload = json.loads(stdin)
    except (ValueError, UnicodeError):
        return None
    if count <= 0 or not isinstance(payload, dict):
        return None
    transcript = payload.get("transcript_path")
    if not isinstance(transcript, str) or not transcript:
        return None
    return CapCheck(Path(transcript), count)


def pause_notice(size: int | None, cap: int) -> str | None:
    """Return one published PostToolUse envelope only when the measurement exceeds the cap."""
    if size is None or size <= cap:
        return None
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "PostToolUse",
        "additionalContext": _MESSAGE.format(size=size, cap=cap),
    }}) + "\n"
