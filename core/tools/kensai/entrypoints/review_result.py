#!/usr/bin/env python3
"""Tell a developer run where the change's saved review result stands, or what to save with it.

WHY THIS EXISTS: a run has to know whether it may reuse the saved result before it reviews, and
asking the phase prompt program would hand it a prompt it has not reached. This command answers
from the same change folder through the same domain function, hands no prompt, and reads neither
the environment nor the run's ledger. It also prints the record a run saves with its result, so the
run never hashes a document by hand.

Usage: `review_result.py <made-from | check> --instance-root <main checkout> --project <project>
--key <key>`. `made-from` prints the record block and exits 0. `check` prints one verdict line and
exits 0 when the result counts, 1 when it does not. Exit 2 means the call itself was wrong.

`main` is the composition root: the file reader, the bytes reader and the streams are handed to it,
and `cli` is the one place the real ones are built.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import TextIO

_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from chain import Files  # noqa: E402
from chain_development import ChangeLayout  # noqa: E402

from kensai.domain.review_result import (  # noqa: E402
    DOCUMENTS,
    RESULT_FILE,
    Standing,
    made_from,
    standing,
)

_FLAGS = ("--instance-root", "--project", "--key")
_USAGE = (
    "usage: review_result.py <made-from | check> --instance-root <main checkout> "
    "--project <project> --key <key>"
)
_VERDICTS = {
    Standing.COUNTS: (
        "review_result: the saved review result counts — no document it was made from has changed "
        "since it was saved"
    ),
    Standing.UNSAVED: (
        "review_result: no whole review result is saved — review_result.md is missing, has no "
        "Run: line, or has no entry under its Language resolution: line"
    ),
    Standing.NO_RECORD: (
        "review_result: the saved review result does not count — it carries no readable record of "
        "what it was made from"
    ),
    Standing.STALE: (
        "review_result: the saved review result no longer counts — a document it was made from has "
        "changed since it was saved"
    ),
}


class Verb(Enum):
    """What a call may ask for, by its command-line word."""

    MADE_FROM = "made-from"
    CHECK = "check"


class UsageError(Exception):
    """A call that cannot be answered; the message is the whole stderr line."""


@dataclass(frozen=True)
class Call:
    """What a call asked for."""

    verb: Verb
    instance_root: str
    project: str
    key: str


def parse_call(argv: Sequence[str]) -> Call:
    """The call `argv` makes. Raises `UsageError` with the line to print for a call that names no
    verb or an unknown one, leaves an argument out, ends on a flag with no value, or carries a word
    the command does not take."""
    verb_word: str | None = None
    given: dict[str, str] = {}
    index = 0
    while index < len(argv):
        word = argv[index]
        if word in _FLAGS:
            if index + 1 >= len(argv):
                raise UsageError(f"review_result: {word} needs a value — {_USAGE}")
            given[word] = argv[index + 1]
            index += 2
        elif verb_word is None:
            verb_word = word
            index += 1
        else:
            raise UsageError(f"review_result: unexpected argument '{word}' — {_USAGE}")
    if verb_word is None:
        raise UsageError(f"review_result: made-from or check is required — {_USAGE}")
    for flag in _FLAGS:
        if flag not in given:
            raise UsageError(f"review_result: {flag} is required — {_USAGE}")
    verbs = {verb.value: verb for verb in Verb}
    if verb_word not in verbs:
        raise UsageError(
            f"review_result: unknown verb '{verb_word}' — the verbs are made-from and check"
        )
    return Call(verbs[verb_word], given["--instance-root"], given["--project"], given["--key"])


def main(
    argv: Sequence[str],
    *,
    files: Files,
    read_bytes: Callable[[str], bytes | None],
    stdout: TextIO,
    stderr: TextIO,
) -> int:
    """The command's whole behaviour."""
    try:
        call = parse_call(argv)
        if not files.is_dir(str(Path(call.instance_root, ".worktrees", call.key))):
            raise UsageError(
                f"review_result: no worktree for {call.key} under {call.instance_root} — "
                f"--instance-root is the main checkout that holds .worktrees/{call.key}"
            )
    except UsageError as error:
        print(error, file=stderr)
        return 2
    folder = Path(ChangeLayout(call.instance_root, call.project, call.key).branch_change_folder)
    documents = {name: read_bytes(str(folder / name)) for name in DOCUMENTS}
    if call.verb is Verb.MADE_FROM:
        stdout.write(made_from(documents))
        return 0
    found = standing(files.read_text(str(folder / RESULT_FILE)), documents)
    print(_VERDICTS[found], file=stdout)
    return 0 if found is Standing.COUNTS else 1


def read_file_bytes(path: str) -> bytes | None:
    """A file's bytes, whole, or `None` when it cannot be read."""
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


def cli() -> int:
    """The one place the real collaborators are built."""
    return main(
        sys.argv[1:],
        files=Files(),
        read_bytes=read_file_bytes,
        stdout=sys.stdout,
        stderr=sys.stderr,
    )


if __name__ == "__main__":
    sys.exit(cli())
