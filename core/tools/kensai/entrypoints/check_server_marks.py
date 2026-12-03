#!/usr/bin/env python3
"""The commit hooks' checker that no file of the kensaiapp server returns below core/tools/kensai/.

`run` writes one line for each mark a refused file carries, then once what those lines hold a
person to, and returns the exit status. `main` builds the real git adapter and hands it to `run`.
The judgment itself is `kensai.domain.server_marks`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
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
from kensai.domain.server_marks import check_staged  # noqa: E402
from kensai.ports.git import Git, GitError  # noqa: E402

_CLOSING = (
    "Each line above names a file below core/tools/kensai/ and one sign that it may be a file of "
    "the kensaiapp server. The kensaiapp server lives in core/mcp/, and no file of it may return "
    "to core/tools/kensai/. The check reads every file git holds below core/tools/kensai/, not "
    "only those a commit adds or changes. A file of the server belongs under core/mcp/. A file "
    "that is not the server's is renamed, moved or changed until no line above names it. A merge "
    "whose commit is refused is left in progress, and git merge --abort undoes it."
)
_GIT_FAILED = (
    "check_server_marks: git could not be read, so the files below core/tools/kensai/ are not "
    "judged and the check refuses: {error}"
)
_NO_GIT = (
    "check_server_marks: no git program was found on PATH, so the files below core/tools/kensai/ "
    "are not judged and the check refuses."
)


def run(argv: list[str], *, git: Git, stderr: TextIO) -> int:
    """Judge what the index of `--repo` holds; return 1 when it is refused, else 0.

    A refusal writes its lines to `stderr`. So does a git that cannot be read or started, as one
    message, and that is refused too. A usage error exits 2.
    """
    parser = argparse.ArgumentParser(
        prog="check_server_marks.py", description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "--staged", action="store_true", required=True,
        help="judge the files the index holds; exit 1 when one is refused",
    )
    parser.add_argument("--repo", type=Path, required=True, help="the repository to read")
    args = parser.parse_args(argv)

    try:
        lines = check_staged(args.repo, git=git)
    except (GitError, OSError) as error:
        print(_GIT_FAILED.format(error=" ".join(str(error).split())), file=stderr)
        return 1
    if not lines:
        return 0
    for line in lines:
        print(line, file=stderr)
    print(f"\n{_CLOSING}", file=stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    """Run the check with the machine's git; return 1 when it refuses or finds no git, else 0."""
    program = shutil.which("git")
    if program is None:
        print(_NO_GIT, file=sys.stderr)
        return 1
    # The whole environment: for `git commit -a` and `git commit <paths>`, git points
    # `GIT_INDEX_FILE` at a temporary index, and a filtered environment would read another one.
    git = CommandLineGit(runner=SubprocessRunner(), program=Path(program), env=os.environ)
    return run(sys.argv[1:] if argv is None else argv, git=git, stderr=sys.stderr)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
