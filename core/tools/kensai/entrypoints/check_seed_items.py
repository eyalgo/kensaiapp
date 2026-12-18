#!/usr/bin/env python3
"""The commit hooks' check that a seed's checklist items keep the one item grammar.

`run` writes one line for each item a commit is refused for, then once what those lines hold a
writer to, and returns the exit status. `main` builds the real git adapter and filesystem and
hands them to `run`. What is refused is `kensai.domain.seed_item_judgment`'s to decide.

WHY A MERGE IS TOLD APART
Git writes `MERGE_HEAD` for a merge that is concluded by `git commit`, but not yet when it runs
`pre-merge-commit`. There it names each commit being merged in a `GITHEAD_<id>` variable, whether
the merge was made by `git merge` or by `git pull`; `GIT_REFLOG_ACTION` names no commit for a pull.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import TextIO

# The hook runs this file as a script, which puts only this file's folder on the path. The folder
# that holds `kensai` is added from the file's own place, so the repository's core and a pinned
# copy of it each import their own.
_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from kensai.adapters.filesystem import DiskFileSystem  # noqa: E402
from kensai.adapters.git import CommandLineGit  # noqa: E402
from kensai.adapters.process_runner import SubprocessRunner  # noqa: E402
from kensai.domain.seed_item_commit import UnreadableSeed, check_staged  # noqa: E402
from kensai.domain.seed_item_judgment import StampedItems, stamped_items  # noqa: E402
from kensai.domain.seed_item_refusal_text import printable, refusal_lines  # noqa: E402
from kensai.ports.filesystem import FileSystem  # noqa: E402
from kensai.ports.git import Git, GitError  # noqa: E402

__version__ = "1.0.0"

# The templates a new project's or instance's seed is stamped from, below the core.
SETUP_TEMPLATES = (
    "templates/project-templates/setup_seed_template.md",
    "templates/project-templates/setup_seed_prd_and_finish_line_template.md",
    "templates/instance_setup_seed_template.md",
)

_MERGED_COMMIT_VARIABLE = re.compile(r"GITHEAD_([0-9a-f]{40}|[0-9a-f]{64})")

_CLOSING = (
    "Each line above names a seed, the line where one of its items starts, and why the commit "
    "refuses that item. The check judges only the items a commit adds to a seed or changes "
    "there. An item already committed passes, whatever its form, when the commit only ticks it "
    "from [ ] to [x] or only moves its seed. The grammar every item is held to is stated in "
    "short in the seed template, templates/journey-templates/nemawashi_template.md in the core "
    "these hooks run from, and in full in tools/kensai/domain/seed_items.py in that core, which "
    "owns it. An item named above is rewritten or removed until no line above names it. A merge "
    "whose commit is refused is left in progress, and git merge --abort undoes it."
)
_GIT_FAILED = (
    "check_seed_items: git could not be read, so the seeds this commit records are not judged "
    "and the commit is refused: {error}"
)
_NO_GIT = (
    "check_seed_items: no git program was found on PATH, so the seeds this commit records are "
    "not judged and the commit is refused."
)
_NO_MERGED_COMMIT = (
    "check_seed_items: the commits this merge brings in could not be found, so its seeds are "
    "not judged against them and the merge's commit is refused. The merge is left in progress, "
    "and git merge --abort undoes it."
)
_UNREADABLE_SEED = (
    "check_seed_items: {path} is not UTF-8 text, so its items cannot be read and the commit is "
    "refused."
)


def run(
    argv: list[str],
    *,
    git: Git,
    files: FileSystem,
    core: Path,
    environ: Mapping[str, str],
    stderr: TextIO,
) -> int:
    """Judge the seeds the index of `--repo` records; return 1 when the commit is refused, else 0.

    A refusal writes its lines to `stderr`. So does a git that cannot be read, a merge whose
    commits cannot be found and a seed that is not UTF-8, each as one message. A usage error
    exits 2.
    """
    args = _arguments(argv)
    try:
        merged = _merge_head_commits(args.repo, git=git, files=files)
        if args.merging:
            merged += _commits_being_merged(args.repo, git=git, environ=environ)
            if not merged:
                print(_NO_MERGED_COMMIT, file=stderr)
                return 1
        refused = check_staged(
            args.repo, git=git, merged=merged, stamped=_stamped(core, files=files)
        )
    except UnreadableSeed as error:
        print(_UNREADABLE_SEED.format(path=printable(error.path)), file=stderr)
        return 1
    # A `MERGE_HEAD` that is not UTF-8 is git's own file unreadable, so it is refused the same way.
    except (GitError, OSError, UnicodeDecodeError) as error:
        print(_GIT_FAILED.format(error=" ".join(str(error).split())), file=stderr)
        return 1
    if not refused:
        return 0
    for line in refusal_lines(refused):
        print(line, file=stderr)
    print(f"\n{_CLOSING}", file=stderr)
    return 1


def _arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="check_seed_items.py")
    parser.add_argument("--staged", action="store_true", required=True)
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--merging", action="store_true")
    return parser.parse_args(argv)


def _merge_head_commits(repo: Path, *, git: Git, files: FileSystem) -> list[str]:
    """The commits of a merge that `git commit` concludes; none for an ordinary commit."""
    merge_head = git.git_path(repo, "MERGE_HEAD")
    return files.read(merge_head).split() if files.exists(merge_head) else []


def _commits_being_merged(repo: Path, *, git: Git, environ: Mapping[str, str]) -> list[str]:
    """The commits git names in its environment while it runs `pre-merge-commit`."""
    commits = []
    for name in environ:
        named = _MERGED_COMMIT_VARIABLE.fullmatch(name)
        if named is None:
            continue
        try:
            commits.append(git.rev_parse(repo, f"{named[1]}^{{commit}}"))
        except GitError:
            continue
    return commits


def _stamped(core: Path, *, files: FileSystem) -> StampedItems:
    """The items of the setup templates under `core`.

    A template that cannot be read stamps nothing, so it can only refuse more and never pass more.
    """
    texts = []
    for template in SETUP_TEMPLATES:
        try:
            texts.append(files.read(core / template))
        except (OSError, UnicodeDecodeError):
            continue
    return stamped_items(texts)


def main(argv: list[str] | None = None) -> int:
    """Run the check with the machine's git; return 1 when it refuses or finds no git, else 0."""
    program = shutil.which("git")
    if program is None:
        print(_NO_GIT, file=sys.stderr)
        return 1
    # The whole environment: for `git commit -a` and `git commit <paths>`, git points
    # `GIT_INDEX_FILE` at a temporary index, and a filtered environment would read another one.
    git = CommandLineGit(runner=SubprocessRunner(), program=Path(program), env=os.environ)
    return run(
        sys.argv[1:] if argv is None else argv,
        git=git,
        files=DiskFileSystem(),
        core=Path(__file__).resolve().parents[3],
        environ=os.environ,
        stderr=sys.stderr,
    )


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
