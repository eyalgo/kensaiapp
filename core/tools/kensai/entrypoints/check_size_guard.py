#!/usr/bin/env python3
"""The size guard: a big file a commit or a branch changes ends it smaller.

`run` writes one line for every file the commit being made (`--staged`), or a branch's merge into
`main` (`--branch`), is refused for, then once what those lines hold a person to, and returns the
exit status. `branch_refusals` returns a branch's lines to a caller. `main` builds the real git
adapter and hands it to `run`. Both are read by `kensai.domain.staged_change` and judged by
`kensai.domain.size_guard`.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import TextIO

# The hook runs this file as a script, which puts only this file's folder on the path. The folder
# that holds `kensai` is added from the file's own place, so the repository's core and a pinned
# copy of it each import their own.
_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from kensai.adapters.git import CommandLineGit  # noqa: E402
from kensai.adapters.process_runner import SubprocessRunner  # noqa: E402
from kensai.domain.size_guard import Reading, judge  # noqa: E402
from kensai.domain.staged_change import (  # noqa: E402
    BranchUnreadable,
    ConfigurationError,
    read_branch_files,
    read_touched_files,
)
from kensai.ports.git import Git, GitError  # noqa: E402

__version__ = "1.2.0"

# A full path in the core this check runs from: the guard also runs in repositories that hold no
# `core/` of their own.
_STANDARDS = (
    Path(__file__).resolve().parents[3]
    / "doctrine" / "engineering" / "languages" / "developer_standards.md"
)
# While a one-step merge runs its hook, git has written no `MERGE_HEAD`; it names each commit being
# merged only by a variable of this shape.
_MERGED_HEAD = re.compile(r"GITHEAD_([0-9a-f]{40}(?:[0-9a-f]{24})?)")

_CLOSING = (
    "Each line above is a file this commit changes that the size guard refuses. A commit is "
    "judged only on the files whose content it changes from the last commit and that also differ "
    "from the base. A file that only an earlier commit on the branch changed is not judged until "
    "a commit changes it again, or until the branch is merged into main. A production file this "
    "commit changes ends the commit within its budget of 400 counted lines, or with fewer counted"
    " lines than it has at the base. A test file this commit changes ends the commit within its "
    "budget of 800 counted lines, or with fewer counted lines than it has at the base. A file "
    "over its budget need not come within it. Moving one piece out of it, or splitting it, is how"
    " it shrinks. A test file shrinks in more than one way: a piece moves out of the production "
    "file it tests, the piece's tests moving with it into that piece's own test file, or the test"
    " file is split by topic into test files of its own, among other ways. {standards}, § One "
    "job, within a budget and § Topology and layout, says where a moved piece and its tests go. "
    "The guard refuses whatever a product's size_budget setting in code-quality.json reads. What "
    "a counted line is and which files are test files are in each language's conventions.md "
    "beside it, § File and function budget. Where the repository has a code-quality.json at its "
    "top level, its test patterns and exclusions decide which files are production files and "
    "which are test files instead, and an excluded file is never judged. A file moved whole to a "
    "new path, byte for byte, with nothing left at its old path, is not changed. On a branch, the"
    " base is the file at the merge base of main and the commit being made, the branch a merge "
    "brings in included. For a commit made on main, a merge landing there included, and in a "
    "repository with no main, the base is the file in the last commit. A merge into main is "
    "therefore judged on every file the branch changed. On a branch with no commit yet there is "
    "no base. A file the base does not hold counts as 0 lines there. A merge whose commit is "
    "refused is left in progress, and git merge --abort undoes it. check_size_guard.py --branch "
    "<branch> --repo <repo> lists every file the branch's merge into main would be refused for."
)
_BRANCH_CLOSING = (
    "Each line above is a file that the size guard refuses in what this branch's merge into main "
    "would land. That merge is judged on every file whose content differs between the base and "
    "the branch's tip, and the base is the merge base of main and the branch. A production file "
    "ends the branch within its budget of 400 counted lines, or with fewer counted lines than it "
    "has at the base. A test file ends the branch within its budget of 800 counted lines, or with"
    " fewer counted lines than it has at the base. A file over its budget need not come within "
    "it. Moving one piece out of it, or splitting it, is how it shrinks. A test file shrinks in "
    "more than one way: a piece moves out of the production file it tests, the piece's tests "
    "moving with it into that piece's own test file, or the test file is split by topic into test"
    " files of its own, among other ways. {standards}, § One job, within a budget and § Topology "
    "and layout, says where a moved piece and its tests go. A commit on the branch is judged on "
    "fewer files than the merge: only the files whose content that commit changes from the last "
    "commit and that also differ from the base. The guard refuses whatever a product's "
    "size_budget setting in code-quality.json reads. What a counted line is and which files are "
    "test files are in each language's conventions.md beside it, § File and function budget. "
    "Where the repository has a code-quality.json at its top level, its test patterns and "
    "exclusions decide which files are production files and which are test files instead, and an "
    "excluded file is never judged. A file moved whole to a new path, byte for byte, with nothing"
    " left at its old path, is not changed. A file the base does not hold counts as 0 lines "
    "there. Each file is shrunk in a commit on the branch, before the branch is merged into main."
)
_CONFIGURATION = (
    "size guard: this commit changes a file the guard judges by the code-quality.json at the top "
    "of this repository, and that file could not be read, so the commit is refused: {reason}"
)
_GIT_FAILED = (
    "size guard: git could not read this commit or its base, so the commit is refused: {error}"
)
_BRANCH_CONFIGURATION = (
    "size guard: the branch {branch} changes a file the guard judges by the code-quality.json at "
    "the top of this repository, and that file could not be read, so the branch is refused: "
    "{reason}"
)
_BRANCH_GIT_FAILED = (
    "size guard: git could not read the branch {branch}, its merge base with main or main "
    "itself, so the branch is refused: {error}"
)
_NO_GIT = (
    "size guard: no git program was found on PATH, so nothing could be read and the check refuses."
)


def merged_heads(environ: Mapping[str, str]) -> tuple[str, ...]:
    """The commits a one-step merge is bringing in, as git names them in `environ`, sorted."""
    matches = (_MERGED_HEAD.fullmatch(name) for name in environ)
    return tuple(sorted(match.group(1) for match in matches if match))


def branch_refusals(repo: Path, *, git: Git, branch: str) -> list[str]:
    """Return one line for each file `branch`'s merge into `main` would be refused for.

    `BranchUnreadable`, a `GitError`, when the branch cannot be judged; its text is the one-line
    message the command writes.
    """
    try:
        return judge(read_branch_files(repo, git=git, branch=branch), Reading.BRANCH)
    except ConfigurationError as error:
        raise BranchUnreadable(
            _BRANCH_CONFIGURATION.format(branch=branch, reason=_one_line(error.reason))
        ) from error
    except (GitError, OSError) as error:
        raise BranchUnreadable(
            _BRANCH_GIT_FAILED.format(branch=branch, error=_one_line(str(error)))
        ) from error


def run(argv: list[str], *, git: Git, merge_heads: Sequence[str], stderr: TextIO) -> int:
    """Judge what `--repo` would commit, or merge from `--branch`; return 1 when refused, else 0.

    `merge_heads` are the commits a merge is bringing in that git has not recorded yet. A refusal
    writes its lines to `stderr`. So does a configuration or a git that cannot be read, as one
    message, and that is refused too. A usage error exits 2.
    """
    args = _arguments(argv)
    try:
        if args.staged:
            lines = _staged_refusals(args.repo, git=git, merge_heads=merge_heads)
            closing = _CLOSING
        else:
            lines = branch_refusals(args.repo, git=git, branch=args.branch)
            closing = _BRANCH_CLOSING
    except BranchUnreadable as error:
        print(error, file=stderr)
        return 1
    except ConfigurationError as error:
        print(_CONFIGURATION.format(reason=_one_line(error.reason)), file=stderr)
        return 1
    except (GitError, OSError) as error:
        print(_GIT_FAILED.format(error=_one_line(str(error))), file=stderr)
        return 1
    if not lines:
        return 0
    for line in lines:
        print(line, file=stderr)
    print(f"\n{closing.format(standards=_STANDARDS)}", file=stderr)
    return 1


def _arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="check_size_guard.py", description=__doc__.splitlines()[0]
    )
    judged = parser.add_mutually_exclusive_group(required=True)
    judged.add_argument(
        "--staged", action="store_true",
        help="judge the commit the index would make; exit 1 when it is refused",
    )
    judged.add_argument(
        "--branch",
        help="judge what this branch's merge into main would land; exit 1 when it is refused",
    )
    parser.add_argument("--repo", type=Path, required=True, help="the repository to read")
    return parser.parse_args(argv)


def _staged_refusals(repo: Path, *, git: Git, merge_heads: Sequence[str]) -> list[str]:
    return judge(read_touched_files(repo, git=git, merge_heads=merge_heads))


def _one_line(text: str) -> str:
    return " ".join(text.split())


def main(argv: list[str] | None = None) -> int:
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
        merge_heads=merged_heads(os.environ),
        stderr=sys.stderr,
    )


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
