#!/usr/bin/env python3
"""Hand a developer run the prompt of one phase, when the run's state says it is in that phase.

WHY THIS EXISTS: a launched developer run read the prompt of a phase it had not reached, because
it opened the files under the skill's `prompts/` folder itself and nothing stopped it. This command
is the one way a run gets a prompt: it reads the run's state, asks the domain whether the phase's
prompt may be handed over, and either prints the prompt's bytes and logs the hand-over to the run's
ledger, or prints one line saying why not and touches nothing.

Usage: `phase_prompt.py <phase> --instance-root <main checkout> --project <project> --key <key>`.
Exit 0 hands the prompt over, exit 1 refuses it, exit 2 means the call itself was wrong.
On `review` alone, what the run takes for its language rules is printed before the prompt: a counting
saved result's language block, else the packets of the languages the project card declares, else
nothing. A prompt that holds the closing commit's slot line is printed with that phase's part of
the closing commit's forms and record in its place: the whole of them come with `close`, and the
other phases get the part they use (`prompts/closing_commit.md`, with the few pieces `SKILL.md`
keeps).
A prompt the command cannot read whole is refused, so no phase is handed over with a piece missing.
The run's
ledger is the file `KENSAIAPP_PHASE_LEDGER` names; with none set the prompt is handed over and
nothing is written anywhere.

`main` is the composition root: every collaborator — the environment, the file reader, git, the
clock, the ledger append and the streams — is handed to it, and `cli` is the one place the real
ones are built.
"""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, TextIO

_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from chain import Files  # noqa: E402
from chain_development import (  # noqa: E402
    _INTEGRITY_REPORT,
    _TASK_HEADING,
    CHANGE_STEPS,
    ChangeLayout,
    DiskReader,
    Git,
    QaAskStore,
    card_product_path,
)

from kensai.domain import closing_text  # noqa: E402
from kensai.domain.declared_packets import declared_languages, pick_packets  # noqa: E402
from kensai.domain.language_registry import REGISTRY_FILE  # noqa: E402
from kensai.domain.phase_ledger import handed_line, read_ledger  # noqa: E402
from kensai.domain.phase_prompts import (  # noqa: E402
    Handed,
    Phase,
    PhaseState,
    verdict,
)
from kensai.domain.review_hand_over import (  # noqa: E402
    above_prompt,
    picked_packets,
    saved_lines,
)
from kensai.domain.review_result import (  # noqa: E402
    DOCUMENTS,
    RESULT_FILE,
    Standing,
    language_block,
    standing,
)

__version__ = "1.3.0"

LEDGER_VARIABLE = "KENSAIAPP_PHASE_LEDGER"
RESUME_VARIABLE = "KENSAIAPP_RESUME_AFTER"
_SKILL_FOLDER = Path("skills/developer/.claude/skills/development-implementation/prompts")
_LOGS = ("system", "logs")
_FLAGS = ("--instance-root", "--project", "--key")
_USAGE = (
    "usage: phase_prompt.py <phase> --instance-root <main checkout> --project <project> --key <key>"
)
_IMPLEMENTATION_STEP = next(
    step.id for step in CHANGE_STEPS if step.skill == "development-implementation"
)


_SKILL_FILE = "SKILL.md"
_CLOSING_SOURCE = "closing_commit.md"


@dataclass(frozen=True)
class Printed:
    """The whole text a phase prints."""

    text: bytes


@dataclass(frozen=True)
class Unreadable:
    """The one path a phase's text could not be read from."""

    path: str


def printed_text(
    phase: Phase, core_root: Path, read_bytes: Callable[[str], bytes | None]
) -> Printed | Unreadable:
    """What `phase` prints: its prompt, with the slot line replaced by the phase's closing text.

    The source is read only when the prompt holds the slot, and `SKILL.md` only when a chosen part
    is a piece kept there. A source that cannot be read as marked text is unreadable under its own
    path, and so is a kept piece `SKILL.md` lacks, under `SKILL.md`'s."""
    folder = core_root.parent / _SKILL_FOLDER
    prompt_path = str(folder / phase.prompt_file)
    prompt = read_bytes(prompt_path)
    if prompt is None:
        return Unreadable(prompt_path)
    if not closing_text.has_slot(prompt):
        return Printed(prompt)
    source_path = str(folder / _CLOSING_SOURCE)
    source = read_bytes(source_path)
    parts = closing_text.parts_for(source, phase) if source is not None else None
    if parts is None:
        return Unreadable(source_path)
    skill_path = str(folder.parent / _SKILL_FILE)
    pieces: list[bytes] = []
    for part in parts:
        if isinstance(part, closing_text.Text):
            pieces.append(part.data)
            continue
        kept = closing_text.kept_piece(read_bytes(skill_path) or b"", part.name)
        if kept is None:
            return Unreadable(skill_path)
        pieces.append(kept)
    return Printed(closing_text.filled(prompt, b"".join(pieces)))


class UsageError(Exception):
    """A call that cannot be answered; the message is the whole stderr line."""


@dataclass(frozen=True)
class Call:
    """What a call asked for."""

    phase: Phase
    instance_root: str
    project: str
    key: str


def parse_call(argv: Sequence[str]) -> Call:
    """The call `argv` makes. Raises `UsageError` with the line to print for a call that names an
    unknown phase, leaves an argument out, ends on a flag with no value, or carries a word the
    command does not take."""
    phase_word: str | None = None
    given: dict[str, str] = {}
    index = 0
    while index < len(argv):
        word = argv[index]
        if word in _FLAGS:
            if index + 1 >= len(argv):
                raise UsageError(f"phase_prompt: {word} needs a value — {_USAGE}")
            given[word] = argv[index + 1]
            index += 2
        elif phase_word is None:
            phase_word = word
            index += 1
        else:
            raise UsageError(f"phase_prompt: unexpected argument '{word}' — {_USAGE}")
    if phase_word is None:
        raise UsageError(f"phase_prompt: <phase> is required — {_USAGE}")
    for flag in _FLAGS:
        if flag not in given:
            raise UsageError(f"phase_prompt: {flag} is required — {_USAGE}")
    phases = {phase.value: phase for phase in Phase}
    if phase_word not in phases:
        raise UsageError(
            f"phase_prompt: unknown phase '{phase_word}' — the phases are review, resume, "
            "landing, deferral, build, pause, close, ask-qa and ask-architect"
        )
    return Call(phases[phase_word], given["--instance-root"], given["--project"], given["--key"])


def _positive_whole(value: str | None) -> bool:
    return value is not None and re.fullmatch(r"[0-9]+", value) is not None and int(value) > 0


def gather_state(
    call: Call,
    environ: Mapping[str, str],
    *,
    files: Files,
    git: Git,
    home: str,
    read_bytes: Callable[[str], bytes | None],
) -> PhaseState:
    """The facts the checks read about the run: its environment, the change's files on its branch,
    the chain's own reading of the plan, the QA ask record and the run's ledger."""
    change = ChangeLayout(call.instance_root, call.project, call.key)
    reader = DiskReader(files=files, git=git)
    product_path = card_product_path(files, call.instance_root, call.project, home) or ""
    ledger_path = environ.get(LEDGER_VARIABLE) or None
    ledger = read_ledger(files.read_text(ledger_path) or "") if ledger_path else None
    folder = Path(change.branch_change_folder)
    plan = files.read_text(str(folder / "tl_instruction.md"))
    qa_asks = QaAskStore(files, str(Path(call.instance_root, *_LOGS)))
    documents = {name: read_bytes(str(folder / name)) for name in DOCUMENTS}
    result = files.read_text(str(folder / RESULT_FILE))
    return PhaseState(
        resume_after_positive=_positive_whole(environ.get(RESUME_VARIABLE)),
        review=standing(result, documents),
        plan_has_tasks=not reader.writes_no_plan(change) and bool(_TASK_HEADING.findall(plan or "")),
        all_tasks_done=reader.has_no_task_left(change, product_path),
        integrity_report=files.is_file(str(folder / _INTEGRITY_REPORT)),
        qa_ask_owed=qa_asks.load(call.project, call.key).step_owed() == _IMPLEMENTATION_STEP,
        ledger_present=ledger is not None,
        ledger_phases=ledger.handed if ledger else (),
        cap_fired=ledger.cap_fired if ledger else False,
    )


def language_hand_over(
    call: Call,
    review: Standing,
    *,
    core_root: Path,
    files: Files,
    read_bytes: Callable[[str], bytes | None],
) -> bytes:
    """What stands before the review prompt. Empty when no result counts and the card of the main
    checkout declares no language."""
    if review is Standing.COUNTS:
        folder = Path(ChangeLayout(call.instance_root, call.project, call.key).branch_change_folder)
        return saved_lines(language_block(read_bytes(str(folder / RESULT_FILE)) or b""))
    card = Path(call.instance_root, "system", "projects", call.project, "project.md")
    languages = declared_languages(files.read_text(str(card)))
    if not languages:
        return b""
    pick = pick_packets(
        languages,
        files.read_text(str(core_root / REGISTRY_FILE)),
        has_file=lambda readme: files.is_file(str(core_root / readme)),
    )
    return picked_packets(pick, str(core_root))


def call_with_worktree(argv: Sequence[str], files: Files) -> Call:
    """The parsed call, or `UsageError` when the change it names has no worktree there."""
    call = parse_call(argv)
    if not files.is_dir(str(Path(call.instance_root, ".worktrees", call.key))):
        raise UsageError(
            f"phase_prompt: no worktree for {call.key} under {call.instance_root} — "
            f"--instance-root is the main checkout that holds .worktrees/{call.key}"
        )
    return call


def main(
    argv: Sequence[str],
    environ: Mapping[str, str],
    *,
    core_root: Path,
    files: Files,
    git: Git,
    home: str,
    clock: Callable[[], datetime],
    append: Callable[[str, str], None],
    read_bytes: Callable[[str], bytes | None],
    stdout: BinaryIO,
    stderr: TextIO,
) -> int:
    """The command's whole behaviour. `core_root` is the `core/` folder this file sits in; the
    prompts are the skill's, beside it."""
    try:
        call = call_with_worktree(argv, files)
    except UsageError as error:
        print(error, file=stderr)
        return 2
    state = gather_state(
        call, environ, files=files, git=git, home=home, read_bytes=read_bytes
    )
    decision = verdict(call.phase, state)
    if not isinstance(decision, Handed):
        print(decision.line, file=stderr)
        return 1
    printed = printed_text(call.phase, core_root, read_bytes)
    if isinstance(printed, Unreadable):
        print(
            f"phase_prompt: cannot read the {call.phase.value} prompt at {printed.path}",
            file=stderr,
        )
        return 1
    hand_over = b""
    if call.phase is Phase.REVIEW:
        hand_over = language_hand_over(
            call, state.review, core_root=core_root, files=files, read_bytes=read_bytes
        )
    stdout.write(above_prompt(hand_over, printed.text))
    stdout.flush()
    ledger_path = environ.get(LEDGER_VARIABLE)
    if ledger_path:
        append(ledger_path, handed_line(call.phase.value, clock()))
    return 0


def append_to_ledger(path: str, line: str) -> None:
    """Add one line to the end of a ledger, creating the file when it is not there yet."""
    with open(path, "a", encoding="utf-8") as ledger:
        ledger.write(line)


def read_prompt_bytes(path: str) -> bytes | None:
    """A file's bytes, whole, or `None` when it cannot be read."""
    try:
        return Path(path).read_bytes()
    except OSError:
        return None


def cli() -> int:
    """The one place the real collaborators are built."""
    return main(
        sys.argv[1:],
        os.environ,
        core_root=Path(__file__).resolve().parents[3],
        files=Files(),
        git=Git(),
        home=str(Path.home()),
        clock=lambda: datetime.now(timezone.utc),
        append=append_to_ledger,
        read_bytes=read_prompt_bytes,
        stdout=sys.stdout.buffer,
        stderr=sys.stderr,
    )


if __name__ == "__main__":
    sys.exit(cli())
