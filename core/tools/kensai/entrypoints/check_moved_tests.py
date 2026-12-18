#!/usr/bin/env python3
"""The commit hook's moved-tests check, run as a command.

`run` writes one line for every move the commit being made (`--staged`), or a branch's merge into
`main` (`--branch`), is refused for, then once what those lines hold a person to, and returns the
exit status. `branch_refusals` returns a branch's lines to a caller. `main` builds the real git
adapter and hands it to `run`. Both are read by `kensai.domain.staged_change` and judged by
`kensai.domain.moved_tests`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from collections.abc import Sequence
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
from kensai.domain.moved_tests import judge  # noqa: E402
from kensai.domain.size_guard import Reading  # noqa: E402
from kensai.domain.staged_change import (  # noqa: E402
    BranchUnreadable,
    ConfigurationError,
    read_branch_change,
    read_change,
)
from kensai.entrypoints.check_size_guard import merged_heads  # noqa: E402
from kensai.ports.git import Git, GitError  # noqa: E402

__version__ = "1.1.0"

# A full path in the core this check runs from: the check also runs in repositories that hold no
# `core/` of their own.
_TESTING = Path(__file__).resolve().parents[3] / "doctrine" / "engineering" / "testing_doctrine.md"

_DESCRIPTION = (
    "The commit hook's moved-tests check: a piece moved out of a production file takes its tests "
    "with it."
)
_CLOSING = (
    "Each line above is a piece this commit moves out of a production file without its "
    "tests. When a piece moves out of a production file, its tests move with it, in the "
    "commit that moves it, into the test file named for the piece's new file. That holds "
    "whether or not the old file still re-exports the piece, and a moved test's assertions "
    "do not change. {testing}, § Layers 1–5, \"A moved piece's tests move with it\", states "
    "the rule. A commit moves a piece when a top-level definition the old file holds at the"
    " base and in the last commit is gone from it in this commit, and a production file of "
    "the same language that the base does not hold defines it. A piece that only an earlier"
    " commit on the branch moved is not judged again until the branch is merged into main. "
    "A test file holds a piece's tests when it names the piece as a whole word, bare, "
    "through the old file's module name, or through a name it binds to that module by "
    "import. The module name of a file named __init__, index or mod is its folder's name. "
    "Each line names the tests to move by the name each test's definition gives it, and a "
    "mention outside every test by its line. A piece the old file's test file did not name "
    "at the base has no tests to move, and the check does not judge it. A Shell file is "
    "never judged. The check refuses whatever a product's size_budget setting in "
    "code-quality.json reads. Where the repository has a code-quality.json at its top "
    "level, its test patterns and exclusions decide which files are test files, and an "
    "excluded file is never judged. Elsewhere each language's conventions.md, § File and "
    "function budget, decides. On a branch, the base is the merge base of main and the "
    "commit being made, the branch a merge brings in included. For a commit made on main, a"
    " merge landing there included, and in a repository with no main, the base is the last "
    "commit. A merge into main is therefore judged on every piece the branch moved. A merge"
    " whose commit is refused is left in progress, and git merge --abort undoes it. "
    "check_moved_tests.py --branch <branch> --repo <repo> lists every piece the branch's "
    "merge into main would be refused for."
)
_BRANCH_CLOSING = (
    "Each line above is a piece that this branch's merge into main would move out of a "
    "production file without its tests. That merge is judged on every piece moved between "
    "the base and the branch's tip, and the base is the merge base of main and the branch. "
    "A piece is moved when a top-level definition the old file holds at the base is gone "
    "from it at the branch's tip, and a production file of the same language that the base "
    "does not hold defines it. When a piece moves out of a production file, its tests move "
    "with it into the test file named for the piece's new file. That holds whether or not "
    "the old file still re-exports the piece, and a moved test's assertions do not change. "
    "{testing}, § Layers 1–5, \"A moved piece's tests move with it\", states the rule. A test"
    " file holds a piece's tests when it names the piece as a whole word, bare, through the"
    " old file's module name, or through a name it binds to that module by import. The "
    "module name of a file named __init__, index or mod is its folder's name. Each line "
    "names the tests to move by the name each test's definition gives it, and a mention "
    "outside every test by its line. A piece the old file's test file did not name at the "
    "base has no tests to move, and the check does not judge it. A Shell file is never "
    "judged. The check refuses whatever a product's size_budget setting in "
    "code-quality.json reads. Where the repository has a code-quality.json at its top "
    "level, its test patterns and exclusions decide which files are test files, and an "
    "excluded file is never judged. Elsewhere each language's conventions.md, § File and "
    "function budget, decides. The tests are moved in a commit on the branch, before the "
    "branch is merged into main."
)
_CONFIGURATION = (
    "moved-tests check: this commit changes a file the check judges by the code-quality.json at "
    "the top of this repository, and that file could not be read, so the commit is refused: "
    "{reason}"
)
_GIT_FAILED = (
    "moved-tests check: git could not read this commit or its base, so the commit is refused: "
    "{error}"
)
_BRANCH_CONFIGURATION = (
    "moved-tests check: the branch {branch} changes a file the check judges by the "
    "code-quality.json at the top of this repository, and that file could not be read, so the "
    "branch is refused: {reason}"
)
_BRANCH_GIT_FAILED = (
    "moved-tests check: git could not read the branch {branch}, its merge base with main or "
    "main itself, so the branch is refused: {error}"
)
_NO_GIT = (
    "moved-tests check: no git program was found on PATH, so nothing could be read and the "
    "check refuses."
)


def branch_refusals(repo: Path, *, git: Git, branch: str) -> list[str]:
    """Return one line for each move `branch`'s merge into `main` would be refused for.

    `BranchUnreadable`, a `GitError`, when the branch cannot be judged; its text is the one-line
    message the command writes.
    """
    try:
        return judge(read_branch_change(repo, git=git, branch=branch), Reading.BRANCH)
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
            lines = judge(read_change(args.repo, git=git, merge_heads=merge_heads))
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
    print(f"\n{closing.format(testing=_TESTING)}", file=stderr)
    return 1


def _arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="check_moved_tests.py", description=_DESCRIPTION)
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
