#!/usr/bin/env python3
"""fold.py — the validity half of `development-specs`' fold run.

WHY THIS EXISTS
    The fold run reads a change's `spec-review.md`, fixes each finding in `change_spec.md` or says
    there why it stands, and marks the spec folded. Everything a program can decide is decided
    here instead, so it holds by construction and not by the model's care: which change folder is
    meant, whether the fold may run from where the run stands, exactly which files it reads, the
    review's numbered findings, the number a new rule takes, the mark, and whether the folded spec
    holds. This is `change-blind-review`'s split — a validity program and a model that reads and
    writes — and the program writes one thing only, `change_spec.md`, in `mark`, with the text
    `<CORE>/tools/seed_route.py` returned; it composes and parses no folded-mark line of its own.

THE COMMANDS
    fold.py check <project> <key> [--root <checkout>]
        Exit 0 and one JSON object on standard output: `folder`, `repo`, `spec`, `review`, `read`,
        `missing`, `findings`, `next_rule` and `found_digest`. A refusal exits 1 with one
        `REFUSED:` line on standard error and nothing on standard output.
    fold.py mark <project> <key> [--root <checkout>]
        Writes the spec marked folded against the review, and prints the mark line. It may run
        before or after the edits, and again. A refusal writes nothing.
    fold.py verify <project> <key> [--root <checkout>]
        Exit 0 and no output when the folded spec holds; else exit 1 and one line on standard
        error for each thing to fix. It writes nothing.
    A usage error exits 64. `--root` is an absolute path to a checkout, and defaults to the top
    level of the checkout the current directory is in.

Stdlib only, plus `<CORE>/tools/seed_route.py`, which owns the digest of a whole document and the
folded mark, and `<CORE>/tools/development_path.py`, which owns how a project card's
`Product path:` line is read. Both are reached through this file's own path, as `review.py`
reaches them.

The git port and the file port, and the home folder, are given to `run_command`; `main` alone
builds them, so every check is testable at its seams. A function below `run_command` raises
`Refused`, and `run_command`, the entry point `main` calls, turns it into a message and an exit
status.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# <root>/skills/product-owner/.claude/skills/development-specs/scripts/fold.py
# → <root>/core/tools
sys.path.insert(0, str(Path(__file__).resolve().parents[6] / "core" / "tools"))
import development_path  # noqa: E402
import seed_route  # noqa: E402

__version__ = "1.0.0"

REVIEW_FILE = "spec-review.md"
SPEC_FILE = "change_spec.md"
CARD_FILE = "project.md"
USAGE = "usage: fold.py check|mark|verify <project> <key> [--root <checkout>]"
EXIT_REFUSED = 1
EXIT_USAGE = 64

_COMMANDS = ("check", "mark", "verify")
_SECTION = "## Review fold"
_NONE_LINE = "None."
_READ_LABEL = "**Read:**"
_COVERAGE_MAP = "Coverage map"
_FINDING_HEADING = re.compile(r"^### (\d+)\.(?: (.*))?$")
_RULE_NUMBER = re.compile(r"CP-(\d+)")
_RULE_LABEL = re.compile(r"^- \*\*CP-(\d+):\*\*")
_SPEC_UNCOMMITTED = ("change_spec.md is not committed as it stands — commit it first, so the "
                     "review's digest is checked against the spec its commit holds")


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
class Finding:
    """One numbered finding of the review: its number and the heading text after it."""

    number: int
    heading: str


@dataclass(frozen=True)
class Plan:
    """What `check` decides: the change folder, the checkout holding it, the two documents, the
    files the fold reads, in order, with the name the review's `**Read:**` line gives each, the
    names that resolve to no file, the review's findings, the next rule number and the digest of
    the spec as it stands."""

    folder: Path
    repo: Path
    spec: Path
    review: Path
    read: list[Path]
    names: list[str]
    missing: list[str]
    findings: list[Finding]
    next_rule: int
    found_digest: str


class Git:
    """Every question this program asks git. Each one reads; none changes a repository."""

    def _run(self, directory: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(["git", "-C", str(directory), *args], capture_output=True)

    def toplevel(self, path: Path) -> Path | None:
        """The top level of the checkout `path` is in, or `None` when it is in none."""
        done = self._run(path, "rev-parse", "--show-toplevel")
        return Path(done.stdout.decode("utf-8").strip()) if done.returncode == 0 else None

    def branch(self, repo: Path) -> str:
        """The branch checked out in `repo`; an empty string for a detached `HEAD`."""
        done = self._run(repo, "symbolic-ref", "--short", "-q", "HEAD")
        if done.returncode not in (0, 1):
            raise GitError(_said(done) or f"git could not name the branch in {repo}")
        return done.stdout.decode("utf-8").strip()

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
            raise GitError(_said(done) or f"git could not read the status of {path}")
        return _spelled_under(path, top, _porcelain(done.stdout.decode("utf-8")))

    def head_text(self, repo: Path, path: Path) -> str | None:
        """The file as the commit `HEAD` names in `repo` holds it, every character as it is;
        `None` when that commit holds no such file or not as UTF-8."""
        relative = path.resolve().relative_to(repo.resolve()).as_posix()
        done = self._run(repo, "show", f"HEAD:{relative}")
        if done.returncode != 0:
            return None
        try:
            return done.stdout.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def rule_numbers(self, directory: Path, paths: list[Path],
                     exclude: list[Path]) -> list[int]:
        """Every `CP-<n>` number the commit `HEAD` names in `directory`'s checkout holds in the
        tracked files under `paths`, leaving out the files in `exclude`."""
        base = directory.resolve()

        def relative(path: Path) -> str:
            return os.path.relpath(path.resolve(), base)

        specs = [relative(path) for path in paths] + [f":(exclude){relative(path)}"
                                                      for path in exclude]
        done = self._run(directory, "grep", "-I", "-h", "-o", "-E", r"CP-[0-9]+", "HEAD",
                         "--", *specs)
        if done.returncode not in (0, 1):
            raise GitError(_said(done) or f"git could not search {directory}")
        return [int(number) for number in _RULE_NUMBER.findall(done.stdout.decode("utf-8"))]


class Files:
    """Every file this program reads, writes or lists — the one place it touches the disk."""

    def read_text(self, path: Path) -> str | None:
        """The file's exact characters, UTF-8 and with no newline translated; `None` when it is
        not there or not readable."""
        try:
            return path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return None

    def write_text(self, path: Path, text: str) -> None:
        """Write `text` as UTF-8, every character as it is, with no newline translated."""
        path.write_bytes(text.encode("utf-8"))

    def is_file(self, path: Path) -> bool:
        return path.is_file()

    def is_dir(self, path: Path) -> bool:
        return path.is_dir()

    def entries(self, folder: Path) -> list[Path]:
        """The folder's children, sorted; none when the folder is not there."""
        return sorted(folder.iterdir()) if folder.is_dir() else []


def _said(done: subprocess.CompletedProcess[bytes]) -> str:
    return done.stderr.decode("utf-8", errors="replace").strip()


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
            f"the checkout holding {key} has main checked out, and a fold is never committed on "
            "main — run it from the change's worktree, or from a copy with a branch checked out")
    if not branch:
        raise Refused(
            f"the checkout holding {key} has no branch checked out, and a fold is committed on "
            "a branch — check one out first")


def _documents(folder: Path, *, files: Files) -> tuple[str, str]:
    """The spec's text and the review's, refusing a folder missing either."""
    spec = files.read_text(folder / SPEC_FILE)
    review = files.read_text(folder / REVIEW_FILE)
    if spec is None and review is None:
        raise Refused(f"the change folder holds neither {REVIEW_FILE} nor {SPEC_FILE} — "
                      "there is nothing to fold")
    if review is None:
        raise Refused(f"the change folder holds no {REVIEW_FILE} — there is no review to fold, "
                      "so run change-blind-review on this change first")
    if spec is None:
        raise Refused(f"the change folder holds no {SPEC_FILE} — there is no spec to fold the "
                      "review into")
    return spec, review


def _refuse_review_uncommitted(folder: Path, *, git: Git) -> None:
    if git.changes(folder / REVIEW_FILE):
        raise Refused(f"{REVIEW_FILE} is not committed as it stands — commit it first, so the "
                      "fold names the review its commit holds")


def _refuse_folder_uncommitted(folder: Path, *, git: Git) -> None:
    """Refuse any path in the change folder differing from its commit, the spec first, then the
    review, then another file."""
    names = [change.path.relative_to(folder).as_posix() for change in git.changes(folder)]
    if SPEC_FILE in names:
        raise Refused(_SPEC_UNCOMMITTED)
    if REVIEW_FILE in names:
        _refuse_review_uncommitted(folder, git=git)
    if names:
        raise Refused(f"{names[0]} in the change folder is not committed as it stands — commit "
                      "it, or put it back as its commit holds it, so the fold can show it "
                      f"edited no file but {SPEC_FILE}")


def _product(repo: Path, project: str, *, files: Files, home: str) -> Path:
    """The product's root, from the card's `Product path:`."""
    card = files.read_text(repo / "system" / "projects" / project / CARD_FILE)
    if card is None:
        raise Refused(f"{CARD_FILE} gives no usable Product path — the card is not in {repo}")
    try:
        kind, value = development_path.parse_product_path(card, home)
    except development_path.ToolError as failure:
        raise Refused(
            f"{CARD_FILE} gives no usable Product path — {failure.message}") from failure
    return Path(value) if kind == development_path.FIXED else repo / value


def _read_names(review_text: str) -> list[str]:
    """The names the review's `**Read:**` line gives, each between backticks, in its order."""
    for line in review_text.splitlines():
        if line.startswith(_READ_LABEL):
            return re.findall(r"`([^`]+)`", line)
    return []


def _resolve(name: str, folder: Path, card: Path, product: Path) -> Path:
    """Where a name on the `**Read:**` line is: a bare name is the change folder's, `project.md`
    is the project's card, and a name with a folder in it is under the product root."""
    if name == CARD_FILE:
        return card
    return product / name if "/" in name else folder / name


def _read_set(folder: Path, repo: Path, project: str, review_text: str, product: Path, *,
              files: Files) -> tuple[list[Path], list[str], list[str]]:
    """The files the fold reads, the name each is read under, and the names that resolve to no
    file: the review, then each document the `**Read:**` line names, in its order, with the spec
    always among them, straight after the review when the line does not name it."""
    card = repo / "system" / "projects" / project / CARD_FILE
    read, names, missing = [folder / REVIEW_FILE], [REVIEW_FILE], []
    wanted = list(dict.fromkeys(_read_names(review_text)))
    if SPEC_FILE not in wanted:
        wanted.insert(0, SPEC_FILE)
    for name in wanted:
        path = _resolve(name, folder, card, product)
        if files.is_file(path):
            read.append(path)
            names.append(name)
        else:
            missing.append(name)
    return read, names, missing


def _refuse_read_set_uncommitted(folder: Path, read: list[Path], names: list[str], *,
                                 git: Git) -> None:
    for path, name in zip(read, names):
        if folder not in path.parents and git.changes(path):
            raise Refused(f"{name}, which the review read, is not committed as it stands — "
                          "commit it, or put it back as its commit holds it, so the fold can "
                          "show it changed nothing it reads")


def _findings(review_text: str) -> list[Finding]:
    """The review's numbered findings, in its order: each `### <n>. ` heading outside the coverage
    map. The `**Findings:**` line decides nothing."""
    found, section = [], None
    for line in review_text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif section != _COVERAGE_MAP and (match := _FINDING_HEADING.match(line.rstrip())):
            found.append(Finding(int(match.group(1)), (match.group(2) or "").strip()))
    return found


def _record_numbers(repo: Path, project: str, product: Path, exclude: list[Path], *,
                    git: Git, files: Files) -> list[int]:
    """Every rule number the project's record holds at the commit `HEAD` names: its change
    folders, open and sealed, in `repo`, and the product root in the checkout that holds it."""
    journey = repo / "system" / "projects" / project / "journey" / "tobiishi"
    numbers = git.rule_numbers(repo, [journey], exclude)
    if files.is_dir(product):
        top = git.toplevel(product)
        if top is not None:
            inside = [path for path in exclude if top.resolve() in path.resolve().parents]
            numbers += git.rule_numbers(top, [product], inside)
    return numbers


def check(root: Path, project: str, key: str, *, git: Git, files: Files, home: str) -> Plan:
    """Decide the run: refuse it, or return what the fold needs. The refusals come in the order
    the case is named: folder, branch, documents, the folder's uncommitted paths, the card, the
    read set's uncommitted files, and last a review that does not describe the spec."""
    folder, repo = _find_folder(root, project, key, files=files)
    _refuse_branch(repo, key, git=git)
    spec_text, review_text = _documents(folder, files=files)
    _refuse_folder_uncommitted(folder, git=git)
    product = _product(repo, project, files=files, home=home)
    read, names, missing = _read_set(folder, repo, project, review_text, product, files=files)
    _refuse_read_set_uncommitted(folder, read, names, git=git)
    try:
        seed_route.check_review(review_text, spec_text)
    except seed_route.ReviewMismatch as mismatch:
        raise Refused(str(mismatch)) from mismatch
    numbers = _record_numbers(repo, project, product, [], git=git, files=files)
    return Plan(folder, repo, folder / SPEC_FILE, folder / REVIEW_FILE, read, names, missing,
                _findings(review_text), max(numbers, default=0) + 1,
                seed_route.document_digest(spec_text))


def mark(root: Path, project: str, key: str, *, git: Git, files: Files) -> str:
    """Write the spec on disk marked folded against the review, taking the spec as the commit
    `HEAD` names holds it for the text the review must describe, and return the mark line. The
    mark itself is written by `seed_route`; the refusals come before any write."""
    folder, repo = _find_folder(root, project, key, files=files)
    _refuse_branch(repo, key, git=git)
    text, review_text = _documents(folder, files=files)
    _refuse_review_uncommitted(folder, git=git)
    found = git.head_text(repo, folder / SPEC_FILE)
    if found is None:
        raise Refused(_SPEC_UNCOMMITTED)
    try:
        marked = seed_route.mark_folded(text, review_text, found=found)
    except seed_route.ReviewMismatch as mismatch:
        raise Refused(str(mismatch)) from mismatch
    files.write_text(folder / SPEC_FILE, marked)
    return next(line for line in marked.splitlines() if line.startswith(seed_route.FOLDED_LABEL))


def _section(spec_text: str) -> tuple[int, list[str]]:
    """How many `## Review fold` headings the spec has and, when it has one, the non-blank lines
    of its section, each stripped."""
    lines = spec_text.splitlines()
    at = [number for number, line in enumerate(lines) if line.rstrip() == _SECTION]
    if len(at) != 1:
        return len(at), []
    body = []
    for line in lines[at[0] + 1:]:
        if line.startswith("## "):
            break
        if line.strip():
            body.append(line.strip())
    return 1, body


def _accounts(line: str, finding: Finding) -> bool:
    """Whether `line` is the finding's account: its number and heading, `fixed` or `stands`, and a
    reason of at least one character."""
    for verdict in ("fixed", "stands"):
        prefix = f"{finding.number}. {finding.heading} — {verdict}: "
        if line.startswith(prefix) and line[len(prefix):].strip():
            return True
    return False


def _section_failures(spec_text: str, findings: list[Finding]) -> list[str]:
    count, lines = _section(spec_text)
    if count == 0:
        return ["change_spec.md has no ## Review fold section — write it as the spec's last "
                "section, one line per finding in the review's order, or None. when the review "
                "lists no numbered finding"]
    if count > 1:
        return [f"change_spec.md has {count} ## Review fold sections — keep one, as the spec's "
                "last section"]
    if not findings:
        return [] if lines == [_NONE_LINE] else [
            "spec-review.md lists no numbered finding, and ## Review fold holds a line other "
            "than None. — make None. the section's one line"]
    failures = []
    for position, finding in enumerate(findings, 1):
        n, heading = finding.number, finding.heading
        form = (f"{n}. {heading} — fixed: <the rules or sections changed>, or "
                f"{n}. {heading} — stands: <why>")
        if position > len(lines):
            failures.append(f'## Review fold has no line for finding {n}, "{heading}" — add '
                            f"{form}, in the review's order")
        elif not _accounts(lines[position - 1], finding):
            failures.append(f'## Review fold line {position} reads "{lines[position - 1]}", and '
                            f'finding {n} is "{heading}" — write it as '
                            f"{form.replace(', or ', ', or as ', 1)}")
    for position in range(len(findings) + 1, len(lines) + 1):
        failures.append(f'## Review fold line {position} reads "{lines[position - 1]}", and no '
                        "finding of spec-review.md is left for it — take the line out")
    return failures


def _rule_labels(text: str) -> list[int]:
    return [int(match.group(1)) for line in text.splitlines()
            if (match := _RULE_LABEL.match(line))]


def _rule_failures(spec_text: str, head_text: str | None, next_rule: int,
                   elsewhere: set[int]) -> list[str]:
    """A rule label new to the spec must be the next in the fold's series and never a number the
    record holds outside this spec."""
    carried = set(_rule_labels(head_text or ""))
    failures, expected = [], next_rule
    for number in (n for n in _rule_labels(spec_text) if n not in carried):
        renumber = f"number it CP-{expected}, and every line of the spec that cites it"
        if number in elsewhere:
            failures.append(f"change_spec.md adds rule CP-{number}, and CP-{number} is already "
                            f"in use in the project's record — a number is never reused, so "
                            f"{renumber}")
        elif number != expected:
            failures.append(f"change_spec.md adds rule CP-{number}, and the fold's new rules "
                            f"take CP-{expected} and upward, in order — {renumber}")
        expected += 1
    return failures


def _file_failures(folder: Path, read: list[Path], names: list[str], *, git: Git) -> list[str]:
    """The review first, then any other change-folder file, then any file the review read outside
    the folder, each differing from its commit."""
    changed = [change.path.relative_to(folder).as_posix() for change in git.changes(folder)]
    others = [name for name in changed if name not in (SPEC_FILE, REVIEW_FILE)]
    failures = []
    if REVIEW_FILE in changed:
        failures.append("spec-review.md has changed since its commit, and the fold never edits "
                        "the review — put it back as its commit holds it")
    failures += [f"{name} in the change folder has changed — the fold edits change_spec.md "
                 f"alone, so put {name} back as its commit holds it, or remove it if it has no "
                 "commit" for name in others]
    failures += [f"{name} has changed since its commit, and the fold edits nothing it reads but "
                 "change_spec.md — put it back as its commit holds it"
                 for path, name in zip(read, names)
                 if folder not in path.parents and git.changes(path)]
    return failures


def verify(root: Path, project: str, key: str, *, git: Git, files: Files, home: str) -> list[str]:
    """What is still to fix in the folded spec, one line each; none when it holds. The folder and
    branch refusals are `check`'s, raised as `Refused`."""
    folder, repo = _find_folder(root, project, key, files=files)
    _refuse_branch(repo, key, git=git)
    spec_text, review_text = _documents(folder, files=files)
    product = _product(repo, project, files=files, home=home)
    read, names, _ = _read_set(folder, repo, project, review_text, product, files=files)
    spec = folder / SPEC_FILE
    whole = _record_numbers(repo, project, product, [], git=git, files=files)
    elsewhere = _record_numbers(repo, project, product, [spec], git=git, files=files)
    failures = []
    if not seed_route.document_folded(spec_text, review_text):
        failures.append("change_spec.md is not marked folded against spec-review.md as it "
                        "stands — run fold.py mark, and never write the mark by hand")
    failures += _section_failures(spec_text, _findings(review_text))
    failures += _rule_failures(spec_text, git.head_text(repo, spec),
                               max(whole, default=0) + 1, set(elsewhere))
    return failures + _file_failures(folder, read, names, git=git)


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


def _printed(plan: Plan) -> str:
    return json.dumps({
        "folder": str(plan.folder), "repo": str(plan.repo), "spec": str(plan.spec),
        "review": str(plan.review), "read": [str(path) for path in plan.read],
        "missing": plan.missing,
        "findings": [{"number": f.number, "heading": f.heading} for f in plan.findings],
        "next_rule": plan.next_rule, "found_digest": plan.found_digest}, ensure_ascii=False)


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
            print(_printed(check(root, project, key, git=git, files=files, home=home)))
        elif command == "mark":
            print(mark(root, project, key, git=git, files=files))
        else:
            failures = verify(root, project, key, git=git, files=files, home=home)
            for failure in failures:
                print(failure, file=sys.stderr)
            return EXIT_REFUSED if failures else 0
        return 0
    except Refused as refusal:
        print(f"REFUSED: {refusal}", file=sys.stderr)
        return EXIT_REFUSED
    except GitError as failure:
        print(f"REFUSED: git could not answer — {failure}", file=sys.stderr)
        return EXIT_REFUSED


def main(argv: list[str] | None = None) -> int:
    """The composition root: the one place the real collaborators are built."""
    git = Git()
    return run_command(sys.argv[1:] if argv is None else argv, git=git, files=Files(),
                       home=str(Path.home()), default_root=git.toplevel(Path.cwd()))


if __name__ == "__main__":
    sys.exit(main())
