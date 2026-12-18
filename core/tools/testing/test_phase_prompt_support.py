"""The temporary instance the phase command's tests run on.

It lays out a main checkout, a change worktree on the key's branch with a plan and developer
commits on it, and a `core/` with the skill's prompts beside it. `ask` runs the command's `main` on
the real file readers, git, clock and ledger append, with in-memory streams.
"""

from __future__ import annotations

import shutil
import subprocess
from datetime import datetime, timezone
from io import BytesIO, StringIO
from pathlib import Path

from chain import Files
from chain_development import Git

from kensai.domain.phase_ledger import read_ledger
from kensai.domain.review_result import DOCUMENTS, made_from
from kensai.entrypoints.phase_prompt import append_to_ledger, main, read_prompt_bytes

KEY = "2026-12-09_a-change"
PROJECT = "demo"
LEDGER_NAME = "claude-development-implementation-20261209-101010-77.phases.jsonl"
SKILL = Path("skills/developer/.claude/skills/development-implementation")
REAL_SKILL = Path(__file__).resolve().parents[3] / SKILL
PROMPT_FILES = {
    "review": "review.md",
    "resume": "resume.md",
    "landing": "landing.md",
    "deferral": "deferral.md",
    "build": "build.md",
    "pause": "pause.md",
    "close": "close.md",
    "ask-qa": "ask_qa.md",
    "ask-architect": "ask_architect.md",
}
REVIEW_RESULT = (
    "Run: {run}\n\nLanguage resolution:\n- Python — step 3, inferred from extensions\n\n"
    "Step 1b review:\n- Design coverage: the instruction covers the design\n"
)


def prompt_bytes(phase: str) -> bytes:
    """A prompt's bytes: CRLF, a multi-byte dash and a byte that is not UTF-8, so only a program
    that copies the file whole prints them back unchanged."""
    return f"# {phase}\r\nthe {phase} prompt — text\n".encode() + b"\xff\xfe end\n"


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
         "-c", "commit.gpgsign=false", *args],
        check=True, capture_output=True,
    )


class Instance:
    """One temporary instance: its main checkout, its change worktree and its core."""

    def __init__(self, tmp_path: Path, tasks: int = 2, real_skill: bool = False) -> None:
        self.tmp = tmp_path
        self.root = tmp_path / "inst"
        self.core = tmp_path / "host" / "core"
        self.core.mkdir(parents=True)
        prompts = tmp_path / "host" / SKILL / "prompts"
        if real_skill:
            shutil.copytree(REAL_SKILL, prompts.parent)
        else:
            prompts.mkdir(parents=True)
            for phase, name in PROMPT_FILES.items():
                (prompts / name).write_bytes(prompt_bytes(phase))
        self.prompts = prompts
        self.root.mkdir()
        project = self.root / "system" / "projects" / PROJECT
        project.mkdir(parents=True)
        (project / "project.md").write_text("# demo\n\n**Product path:** skills\n")
        _git(self.root, "init", "-q", "-b", "main")
        _git(self.root, "add", "-A")
        _git(self.root, "commit", "-q", "-m", "initial")
        _git(self.root, "worktree", "add", "-q", f".worktrees/{KEY}", "-b", KEY)
        self.worktree = self.root / ".worktrees" / KEY
        self.change = self.worktree / "system" / "projects" / PROJECT / "journey" / "tobiishi" / KEY
        self.change.mkdir(parents=True)
        plan = "".join(f"### Task {number}: a task\n\nbody\n\n" for number in range(1, tasks + 1))
        (self.change / "tl_instruction.md").write_text(plan)
        (self.change / "change_design.md").write_text("# design\n")
        (self.change / "change_spec.md").write_text("# spec\n")
        _git(self.worktree, "add", "-A")
        _git(self.worktree, "commit", "-q", "-m", "tech-lead: plan")
        self.ledger = tmp_path / "logs" / LEDGER_NAME
        self.ledger.parent.mkdir()

    def commit(self, subject: str) -> None:
        _git(self.worktree, "commit", "-q", "--allow-empty", "-m", subject)

    def land(self, number: int) -> None:
        self.commit(f"developer: task {number} a-task — green")

    def record(self) -> str:
        """The record of the three documents as they stand."""
        return made_from(
            {name: read_prompt_bytes(str(self.change / name)) for name in DOCUMENTS})

    def save_review(self, run: str | None = None, record: bool = True) -> None:
        text = REVIEW_RESULT.format(run=LEDGER_NAME if run is None else run)
        if record:
            text += "\n" + self.record()
        (self.change / "review_result.md").write_text(text)

    def environ(self, **extra: str) -> dict[str, str]:
        return {"KENSAIAPP_PHASE_LEDGER": str(self.ledger), **extra}

    def ledger_phases(self) -> tuple[str, ...]:
        return read_ledger(self.ledger.read_text() if self.ledger.exists() else "").handed

    def ask(self, phase: str, *, environ: dict[str, str] | None = None,
            argv: list[str] | None = None) -> tuple[int, bytes, str]:
        """Run `main` on the real collaborators: the exit status, stdout's bytes, stderr's text."""
        stdout, stderr = BytesIO(), StringIO()
        arguments = argv if argv is not None else [
            phase, "--instance-root", str(self.root), "--project", PROJECT, "--key", KEY]
        code = main(
            arguments, self.environ() if environ is None else environ,
            core_root=self.core, files=Files(), git=Git(), home=str(self.tmp / "home"),
            clock=lambda: datetime.now(timezone.utc), append=append_to_ledger,
            read_bytes=read_prompt_bytes, stdout=stdout, stderr=stderr,
        )
        return code, stdout.getvalue(), stderr.getvalue()
