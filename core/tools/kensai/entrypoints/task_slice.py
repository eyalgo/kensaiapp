#!/usr/bin/env python3
"""Hand a developer run one task's slice of the change's documents.

WHY THIS EXISTS: every developer run read the plan, the design and the spec whole, so what a run
was given grew with the change. A run asks here for one task at a time instead, and gets that
task's block, the parts it cites and the saved review coverage.

Usage: `task_slice.py <task <N> | tasks | unit | change-level | coverage>
--instance-root <main checkout> --project <project> --key <key>`. Exit 0 writes what was asked to
stdout. Exit 1 means no slice can be cut without handing less than is cited: nothing on stdout, one
line on stderr. Exit 2 means the call itself was wrong. No verb writes a file, reads the environment
or commits.

`main` is the composition root: the file reader, the bytes reader and the streams are handed to it,
and `cli` is the one place the real ones are built.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import BinaryIO, TextIO

_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from chain import Files  # noqa: E402
from chain_development import ChangeLayout  # noqa: E402

from kensai.domain.design_coverage import design_coverage  # noqa: E402
from kensai.domain.review_result import (  # noqa: E402
    DOCUMENTS,
    RESULT_FILE,
    Standing,
    standing,
)
from kensai.domain.task_slice import (  # noqa: E402
    PLAN_FILE,
    Refusal,
    Source,
    change_level,
    coverage_part,
    render,
    task_list,
    task_slice,
    unit_slice,
)
from kensai.entrypoints.review_result import read_file_bytes  # noqa: E402

_FLAGS = ("--instance-root", "--project", "--key")
_USAGE = (
    "usage: task_slice.py <task <N> | tasks | unit | change-level | coverage> "
    "--instance-root <main checkout> --project <project> --key <key>"
)
_POSITIVE_NUMBER = re.compile(r"0*[1-9][0-9]*")


class Verb(str, Enum):
    """What a call may ask for, by its command-line word, which is read back from the call."""

    TASK = "task"
    TASKS = "tasks"
    UNIT = "unit"
    CHANGE_LEVEL = "change-level"
    COVERAGE = "coverage"


class UsageError(Exception):
    """A call that cannot be answered; the message is the whole stderr line."""


@dataclass(frozen=True)
class Call:
    """What a call asked for. `number` is the task's, and `None` for every other verb."""

    verb: Verb
    number: int | None
    instance_root: str
    project: str
    key: str


def parse_call(argv: Sequence[str]) -> Call:
    """The call `argv` makes. Raises `UsageError` with the line to print for a call that names no
    verb or an unknown one, gives `task` no positive whole number, leaves an argument out, ends on
    a flag with no value, or carries a word the command does not take."""
    verb_word, number_word, given = _split(argv)
    if verb_word is None:
        raise _usage_error("task, tasks, unit, change-level or coverage is required")
    for flag in _FLAGS:
        if flag not in given:
            raise _usage_error(f"{flag} is required")
    verbs = {verb.value: verb for verb in Verb}
    if verb_word not in verbs:
        raise _usage_error(f"unknown verb '{verb_word}'")
    verb = verbs[verb_word]
    number = _task_number(number_word) if verb is Verb.TASK else None
    return Call(verb, number, given["--instance-root"], given["--project"], given["--key"])


def _split(argv: Sequence[str]) -> tuple[str | None, str | None, dict[str, str]]:
    """The verb word, the word after `task`, and each flag's value."""
    verb_word: str | None = None
    number_word: str | None = None
    given: dict[str, str] = {}
    words = list(argv)
    while words:
        word = words.pop(0)
        if word in _FLAGS:
            if not words:
                raise _usage_error(f"{word} needs a value")
            given[word] = words.pop(0)
        elif verb_word is None:
            verb_word = word
            if word == Verb.TASK.value and words and words[0] not in _FLAGS:
                number_word = words.pop(0)
        else:
            raise _usage_error(f"unexpected argument '{word}'")
    return verb_word, number_word, given


def _task_number(word: str | None) -> int:
    if word is None:
        raise _usage_error("task needs a task number")
    if _POSITIVE_NUMBER.fullmatch(word) is None:
        raise _usage_error(f"task number '{word}' is not a positive whole number")
    return int(word)


def _usage_error(why: str) -> UsageError:
    return UsageError(f"task_slice: {why} — {_USAGE}")


def main(
    argv: Sequence[str],
    *,
    files: Files,
    read_bytes: Callable[[str], bytes | None],
    stdout: BinaryIO,
    stderr: TextIO,
) -> int:
    """The command's whole behaviour."""
    try:
        call = parse_call(argv)
        if not files.is_dir(str(Path(call.instance_root, ".worktrees", call.key))):
            raise _usage_error(f"no worktree for {call.key} under {call.instance_root}")
    except UsageError as error:
        print(error, file=stderr)
        return 2
    folder = Path(ChangeLayout(call.instance_root, call.project, call.key).branch_change_folder)
    found = _answer(call, folder, files, read_bytes)
    if isinstance(found, Refusal):
        print(found.line, file=stderr)
        return 1
    stdout.write(found)
    return 0


def _answer(
    call: Call, folder: Path, files: Files, read_bytes: Callable[[str], bytes | None]
) -> bytes | Refusal:
    """What the call's verb hands for the change in `folder`."""
    if call.verb is Verb.TASKS:
        return task_list(read_bytes(str(folder / PLAN_FILE)))
    documents = {name: read_bytes(str(folder / name)) for name in DOCUMENTS}
    plan = documents[PLAN_FILE]
    cited = {source: documents[source.file] for source in Source}
    if call.verb is Verb.CHANGE_LEVEL:
        return change_level(plan)
    if call.verb is Verb.COVERAGE:
        line = design_coverage(plan, cited[Source.DESIGN])
        return line if isinstance(line, Refusal) else line.encode()
    found = (
        unit_slice(cited) if call.verb is Verb.UNIT else task_slice(plan, cited, call.number)
    )
    if isinstance(found, Refusal):
        return found
    result_file = str(folder / RESULT_FILE)
    # Judged over the text `review_result.py check` reads, so the two give one verdict; handed
    # over from the bytes, so the saved lines stay as saved.
    counts = standing(files.read_text(result_file), documents) is Standing.COUNTS
    return render(found, coverage_part(read_bytes(result_file), counts))


def cli() -> int:
    """The one place the real collaborators are built."""
    return main(
        sys.argv[1:],
        files=Files(),
        read_bytes=read_file_bytes,
        stdout=sys.stdout.buffer,
        stderr=sys.stderr,
    )


if __name__ == "__main__":
    sys.exit(cli())
