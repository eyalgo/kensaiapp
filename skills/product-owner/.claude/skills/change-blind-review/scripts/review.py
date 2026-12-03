#!/usr/bin/env python3
"""review.py — the validity half of `change-blind-review`.

WHY THIS EXISTS
    The model reads a change's spec blind and puts its findings into `spec-review.md`. Everything
    a program can decide is decided here instead, so it holds by construction and not by the
    model's care: which change folder is meant, whether a review may be committed from where the
    run stands, exactly which files the run reads, the review's head with the spec's digest, and
    whether the written review keeps its head, its findings count and its kinds. This is
    `shukuba-open`'s split — a validity program and a model that composes the text — and the
    program is read-only: the review is the one file the skill produces, and the model alone puts
    it in the folder.

THE COMMANDS
    review.py check <project> <key> [--root <checkout>]
        Exit 0 and one JSON object on standard output: `folder`, `repo`, `head` and `read`.
        A refusal exits 1 with one `REFUSED:` line on standard error and nothing on standard output.
    review.py verify <project> <key> [--root <checkout>]
        Runs `check`'s derivation again, then reads the review in the folder. Exit 0 and no output
        when it holds; exit 1 with one line on standard error for each thing to fix.
    A usage error exits 64. `--root` is an absolute path to a checkout, and defaults to the top
    level of the checkout the current directory is in.

Stdlib only, plus `<CORE>/tools/seed_route.py`, which owns the digest of a whole document, and
`<CORE>/tools/development_path.py`, which owns how a project card's `Product path:` line is read.
Both are reached through this file's own path, as `shukuba-open`'s script reaches them.

The git port and the file port, and the home folder, are given to `run_command`; `main` alone
builds them, so every check is testable at its seams. A function below `run_command` raises
`Refused`, and `run_command`, the entry point `main` calls, turns it into a message and an exit
status.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# <root>/skills/product-owner/.claude/skills/change-blind-review/scripts/review.py
# → <root>/core/tools
sys.path.insert(0, str(Path(__file__).resolve().parents[6] / "core" / "tools"))
import development_path  # noqa: E402
import seed_route  # noqa: E402

__version__ = "1.0.0"

REVIEW_FILE = "spec-review.md"
REQUEST_FILE = "change_request.md"
SPEC_FILE = "change_spec.md"
DEFERRED_FILE = "deferred_decisions.md"
CARD_FILE = "project.md"
KINDS = ("Not carried", "Contradicted", "Not checkable")
MAP_HEADING = "Coverage map"
NONE_LINE = "None."
HEAD_BREAK = "\n\n"
USAGE = "usage: review.py check|verify <project> <key> [--root <checkout>]"
EXIT_REFUSED = 1
EXIT_USAGE = 64

_COMMANDS = ("check", "verify")
_FINDING_HEADING = re.compile(r"^### (\d+)\. ")
_COMPANION_SUFFIX = "_open_issues.md"
_WHAT_LEFT = "what_left.md"


class Refused(Exception):
    """A run that may not go on, with the reason `run_command` prints after `REFUSED:`."""


class GitError(Exception):
    """A question git could not answer; `run_command` turns it into a refusal."""


@dataclass(frozen=True)
class Change:
    """One path git reports as differing from its commit, with its two-letter porcelain code."""

    code: str
    path: Path


@dataclass(frozen=True)
class Plan:
    """What `check` decides: the change folder, the checkout holding it, the review's head, and
    the files the run reads, in order, with the name the head gives each."""

    folder: Path
    repo: Path
    head: str
    read: list[Path]
    names: list[str]


class Git:
    """Every question this program asks git. Each one reads; none changes a repository."""

    def _run(self, directory: Path, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(["git", "-C", str(directory), *args], capture_output=True, text=True)

    def toplevel(self, path: Path) -> Path | None:
        """The top level of the checkout `path` is in, or `None` when it is in none."""
        done = self._run(path, "rev-parse", "--show-toplevel")
        return Path(done.stdout.strip()) if done.returncode == 0 else None

    def branch(self, repo: Path) -> str:
        """The branch checked out in `repo`; an empty string for a detached `HEAD`."""
        done = self._run(repo, "symbolic-ref", "--short", "-q", "HEAD")
        if done.returncode not in (0, 1):
            raise GitError(done.stderr.strip() or f"git could not name the branch in {repo}")
        return done.stdout.strip()

    def short_head(self, repo: Path) -> str:
        """The short commit `HEAD` names in `repo`."""
        done = self._run(repo, "rev-parse", "--short", "HEAD")
        if done.returncode != 0:
            raise GitError(done.stderr.strip() or f"git could not name HEAD in {repo}")
        return done.stdout.strip()

    def changes(self, path: Path) -> list[Change]:
        """The paths at or below `path` that differ from their commit, untracked ones included,
        each under `path`'s own spelling."""
        anchor = path if path.is_dir() else path.parent
        top = self.toplevel(anchor)
        if top is None:
            raise GitError(f"{path} is in no git checkout")
        done = self._run(anchor, "status", "--porcelain", "-z", "--untracked-files=all",
                         "--", str(path))
        if done.returncode != 0:
            raise GitError(done.stderr.strip() or f"git could not read the status of {path}")
        return _spelled_under(path, top, _porcelain(done.stdout))


class Files:
    """Every file this program reads or lists — the one place it touches the filesystem."""

    def read_text(self, path: Path) -> str | None:
        """The file's exact characters, UTF-8 and with no newline translated; `None` when it is
        not there or not readable."""
        try:
            return path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    def is_file(self, path: Path) -> bool:
        return path.is_file()

    def is_dir(self, path: Path) -> bool:
        return path.is_dir()

    def entries(self, folder: Path) -> list[Path]:
        """The folder's children, sorted; none when the folder is not there."""
        return sorted(folder.iterdir()) if folder.is_dir() else []


def _porcelain(output: str) -> list[tuple[str, str]]:
    """`(code, path relative to the top level)` for each entry of `git status --porcelain -z`.
    A rename or copy carries its origin as one more field, which is skipped."""
    fields = output.split("\0")
    entries, at = [], 0
    while at < len(fields):
        field = fields[at]
        at += 1
        if not field:
            continue
        code = field[:2]
        entries.append((code, field[3:]))
        if "R" in code or "C" in code:
            at += 1
    return entries


def _spelled_under(path: Path, top: Path, entries: list[tuple[str, str]]) -> list[Change]:
    requested = path.resolve()
    found = []
    for code, relative in entries:
        real = top / relative
        under = path if real == requested else path / real.relative_to(requested)
        found.append(Change(code, under))
    return found


def _find_folder(root: Path, project: str, key: str, *, files: Files) -> tuple[Path, Path]:
    """The change folder and the checkout holding it: the change's worktree, then the open folder,
    then the project's `trail/`."""
    under = Path("system") / "projects" / project / "journey" / "tobiishi"
    places = [
        (root / ".worktrees" / key / under / key, root / ".worktrees" / key),
        (root / under / key, root),
        (root / under / "trail" / key, root),
    ]
    for folder, repo in places:
        if files.is_dir(folder):
            return folder, repo
    looked = ", ".join(str(folder) for folder, _ in places[:2]) + f" and {places[2][0]}"
    raise Refused(f"no change folder {key} in project {project} — looked in {looked}")


def _refuse_branch(repo: Path, key: str, *, git: Git) -> None:
    branch = git.branch(repo)
    if branch == "main":
        raise Refused(
            f"the checkout holding {key} has main checked out, and a review is never committed on "
            "main — run it from the change's worktree, or from a copy with a branch checked out")
    if not branch:
        raise Refused(
            f"the checkout holding {key} has no branch checked out, and a review is committed on "
            "a branch — check one out first")


def _refuse_documents(folder: Path, *, git: Git, files: Files) -> str:
    """Refuse a folder missing either document or holding either uncommitted; the spec's text."""
    texts = {name: files.read_text(folder / name) for name in (REQUEST_FILE, SPEC_FILE)}
    missing = [name for name, text in texts.items() if text is None]
    if len(missing) == 2:
        raise Refused(f"the change folder holds neither {REQUEST_FILE} nor {SPEC_FILE} — "
                      "there is nothing to review")
    if missing:
        raise Refused(f"the change folder holds no {missing[0]} — "
                      "there is nothing to review without it")
    loose = [name for name in texts if git.changes(folder / name)]
    if len(loose) == 2:
        raise Refused(f"{REQUEST_FILE} and {SPEC_FILE} are not committed as they stand — commit "
                      "them first, so the review names a commit that holds what it read")
    if loose:
        raise Refused(f"{loose[0]} is not committed as it stands — commit it first, so the "
                      "review names a commit that holds what it read")
    return texts[SPEC_FILE] or ""


def _product(repo: Path, project: str, *, files: Files, home: str) -> tuple[Path, str]:
    """The product's root and its `Product path:` as the card gives it."""
    card = files.read_text(repo / "system" / "projects" / project / CARD_FILE)
    if card is None:
        raise Refused(f"{CARD_FILE} gives no usable Product path — the card is not in {repo}")
    try:
        kind, value = development_path.parse_product_path(card, home)
    except development_path.ToolError as failure:
        raise Refused(
            f"{CARD_FILE} gives no usable Product path — {failure.message}") from failure
    return (Path(value) if kind == development_path.FIXED else repo / value), value


def _records(product: Path, *, files: Files) -> list[Path]:
    """The product's records: each document directly in `docs/` that is neither a companion nor
    the what-left file, then each decision record in `docs/adr/`."""
    docs = product / "docs"
    top = [p for p in files.entries(docs) if p.name.endswith(".md") and files.is_file(p)
           and not p.name.endswith(_COMPANION_SUFFIX) and p.name != _WHAT_LEFT]
    decisions = [p for p in files.entries(docs / "adr") if p.name.endswith(".md")
                 and files.is_file(p)]
    return sorted(top, key=lambda p: p.name) + sorted(decisions, key=lambda p: p.name)


def _head(folder: Path, short: str, names: list[str], product_value: str,
          has_records: bool, spec_text: str) -> str:
    read = "**Read:** " + ", ".join(f"`{name}`" for name in names)
    lines = [f"# Spec review: {folder.name}", f"Read at {short}.", read]
    if not has_records:
        lines.append(f"No product records: {product_value.rstrip('/')}/docs holds none.")
    lines.append(f"**Spec digest:** {seed_route.document_digest(spec_text)}")
    return HEAD_BREAK.join(lines)


def check(root: Path, project: str, key: str, *, git: Git, files: Files, home: str) -> Plan:
    """Decide the run: refuse it, or return its folder, checkout, head and read set."""
    folder, repo = _find_folder(root, project, key, files=files)
    _refuse_branch(repo, key, git=git)
    spec_text = _refuse_documents(folder, git=git, files=files)
    product, product_value = _product(repo, project, files=files, home=home)
    card = repo / "system" / "projects" / project / CARD_FILE
    read = [folder / REQUEST_FILE, folder / SPEC_FILE]
    names = [REQUEST_FILE, SPEC_FILE]
    if files.is_file(folder / DEFERRED_FILE):
        read.append(folder / DEFERRED_FILE)
        names.append(DEFERRED_FILE)
    read.append(card)
    names.append(CARD_FILE)
    records = _records(product, files=files)
    read += records
    names += [record.relative_to(product).as_posix() for record in records]
    head = _head(folder, git.short_head(repo), names, product_value, bool(records), spec_text)
    return Plan(folder, repo, head, read, names)


def _sections(text: str) -> list[tuple[str, list[str]]]:
    """The `## ` sections of the review, as `(title, lines)`; lines before the first are dropped."""
    sections: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        if line.startswith("## "):
            sections.append((line[3:].strip(), []))
        elif sections:
            sections[-1][1].append(line)
    return sections


def _finding_numbers(lines: list[str]) -> list[int]:
    return [int(match.group(1)) for line in lines if (match := _FINDING_HEADING.match(line))]


def _findings_failures(text: str, plan: Plan) -> list[str]:
    """What is wrong with the review's head, its `**Findings:**` line and its numbering."""
    opening = plan.head + HEAD_BREAK
    if not text.startswith(plan.head):
        return [f"{REVIEW_FILE} does not open with the head check printed — copy the head "
                "exactly, every line in its order, as the file's first lines"]
    if not text.startswith(opening + seed_route.FINDINGS_LABEL):
        return [f"{REVIEW_FILE} has no **Findings:** line straight after the head — add "
                "**Findings:** none, or **Findings:** and the number of findings"]
    line = text[len(opening):].split("\n", 1)[0]
    value = line[len(seed_route.FINDINGS_LABEL):].strip()
    kinds = [lines for title, lines in _sections(text) if title != MAP_HEADING]
    numbers = [number for lines in kinds for number in _finding_numbers(lines)]
    failures = []
    stated = None
    if value == seed_route.NO_FINDINGS:
        stated = 0
    elif value.isdecimal() and int(value) == 0:
        failures.append(f"{REVIEW_FILE} reads **Findings:** {value} — write **Findings:** none "
                        "when the review raises no finding")
    elif value.isdecimal():
        stated = int(value)
    else:
        failures.append(f"{REVIEW_FILE} reads **Findings:** {value} — write none, or the number "
                        "of findings as a decimal")
    if stated is not None and stated != len(numbers):
        failures.append(f"{REVIEW_FILE} reads **Findings:** {value}, and the count of numbered "
                        f"findings below the first kind heading is {len(numbers)} — make the "
                        "line and the findings agree")
    if numbers != list(range(1, len(numbers) + 1)):
        listed = ", ".join(str(number) for number in numbers)
        failures.append(f"{REVIEW_FILE} numbers its findings {listed} — number them 1, 2, 3 and "
                        "on through the whole review, with no gap and no repeat")
    return failures


def _kind_failures(text: str) -> list[str]:
    sections = dict(_sections(text))
    failures = []
    for kind in KINDS:
        if kind not in sections:
            failures.append(f"{REVIEW_FILE} has no ## {kind} heading — every review carries "
                            "## Not carried, ## Contradicted and ## Not checkable, each reading "
                            "None. when it has no finding")
        elif not _finding_numbers(sections[kind]) and NONE_LINE not in sections[kind]:
            failures.append(f"{REVIEW_FILE}: ## {kind} holds neither a finding nor None. — write "
                            "None. under it when it holds no finding")
    return failures


def _changed_failures(plan: Plan, *, git: Git) -> list[str]:
    """Every file in the change folder but the review, and every file the run read, still as its
    commit holds it."""
    read_names = dict(zip(plan.read, plan.names))
    failures = []
    for change in git.changes(plan.folder):
        name = change.path.relative_to(plan.folder).as_posix()
        if name != REVIEW_FILE and change.path not in read_names:
            failures.append(f"{name} in the change folder has changed — the review writes "
                            f"{REVIEW_FILE} alone, so put {name} back as its commit holds it, or "
                            "remove it if it has no commit")
    for path, name in read_names.items():
        if git.changes(path):
            failures.append(f"{name} has changed since its commit, and the review edits nothing "
                            "it reads — put it back as its commit holds it")
    return failures


def verify(root: Path, project: str, key: str, *, git: Git, files: Files, home: str) -> list[str]:
    """The lines saying what to fix in the written review; none when it holds."""
    plan = check(root, project, key, git=git, files=files, home=home)
    text = files.read_text(plan.folder / REVIEW_FILE)
    if text is None:
        return [f"{REVIEW_FILE} is not in the change folder — write the review there, opening "
                "with the head check printed"]
    return (_findings_failures(text, plan) + _kind_failures(text)
            + _changed_failures(plan, git=git))


def _parse(argv: list[str]) -> tuple[str, str, str, Path | None] | None:
    """`(command, project, key, root)` from the command line, or `None` for a usage error."""
    args = list(argv)
    root = None
    if "--root" in args:
        at = args.index("--root")
        if at + 1 >= len(args) or not Path(args[at + 1]).is_absolute():
            return None
        root = Path(args[at + 1])
        del args[at:at + 2]
    if len(args) != 3 or args[0] not in _COMMANDS:
        return None
    return args[0], args[1], args[2], root


def run_command(argv: list[str], *, git: Git, files: Files, home: str,
                default_root: Path | None) -> int:
    """Run one command line with every collaborator handed in; the one place a refusal becomes a
    message on standard error and an exit status."""
    parsed = _parse(argv)
    if parsed is None:
        print(USAGE, file=sys.stderr)
        return EXIT_USAGE
    command, project, key, root = parsed
    try:
        root = root or default_root
        if root is None:
            raise Refused("no checkout to read — run from inside one, or pass --root <checkout>")
        if command == "check":
            plan = check(root, project, key, git=git, files=files, home=home)
            print(json.dumps({"folder": str(plan.folder), "repo": str(plan.repo),
                              "head": plan.head, "read": [str(path) for path in plan.read]},
                             ensure_ascii=False))
            return 0
        failures = verify(root, project, key, git=git, files=files, home=home)
    except Refused as refusal:
        print(f"REFUSED: {refusal}", file=sys.stderr)
        return EXIT_REFUSED
    except GitError as failure:
        print(f"REFUSED: git could not answer — {failure}", file=sys.stderr)
        return EXIT_REFUSED
    for failure in failures:
        print(failure, file=sys.stderr)
    return EXIT_REFUSED if failures else 0


def main(argv: list[str] | None = None) -> int:
    """The composition root: the one place the real collaborators are built."""
    git = Git()
    return run_command(sys.argv[1:] if argv is None else argv, git=git, files=Files(),
                       home=str(Path.home()), default_root=git.toplevel(Path.cwd()))


if __name__ == "__main__":
    sys.exit(main())
