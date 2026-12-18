#!/usr/bin/env python3
"""The commit hook's checker of the queue of unmoved modules.

`run` writes one line for every reason the commit being made is refused, then once what those lines
hold a person to, and returns the exit status. `main` builds the real git adapter and hands it to
`run`. The judgment itself is `kensai.domain.queue_check`.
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
from kensai.domain.queue_check import check_staged  # noqa: E402
from kensai.domain.unmoved_modules import QUEUE_PATH  # noqa: E402
from kensai.ports.git import Git, GitError  # noqa: E402

_CLOSING = (
    "Each line above is a reason this commit is refused. The queue of unmoved modules, {queue}, "
    "lists every Python and shell module under core/tools/, core/launchers/ and .claude/hooks/ "
    "that sits outside core/tools/kensai/ and core/tools/testing/, and it only shrinks. A listed "
    "module may be changed where it stands. Where a commit changes a listed module and leaves it "
    "over its budget and no smaller than at its base, the size guard refuses that commit. A piece "
    "lifted out of a listed module under core/tools/kensai/ shrinks it while it stays on the "
    "queue. Where that piece goes is core/doctrine/engineering/languages/developer_standards.md, "
    "§ Topology and layout. A listed module leaves the queue by moving under one of those two "
    "folders, every caller naming its new path and nothing left at its old path, or by being "
    "deleted. The doctor, doctor.sh in core/tools/, may also leave by moving to exactly "
    "onboarding/doctor.sh on the same terms, with no other file carrying it. That permission is "
    "the doctor's alone. However a module leaves, its entry is removed, and its part's count and "
    "the total are each lowered by one. A new module goes under core/tools/kensai/ or "
    "core/tools/testing/, never onto the queue. A merge whose commit is refused is left in "
    "progress, and git merge --abort undoes it. The queue's opening lines say the rest."
)
_GIT_FAILED = (
    "check_unmoved_modules: git could not read this commit or the last commit, "
    "so the commit is refused: {error}"
)
_NO_GIT = "check_unmoved_modules: no git program was found on PATH, so the commit is refused."


def run(argv: list[str], *, git: Git, stderr: TextIO) -> int:
    """Judge what the index of `--repo` would commit; return 1 when it is refused, else 0.

    A refusal writes its lines to `stderr`. So does a git that cannot be read or started, as one
    message, and that commit is refused too. A usage error exits 2.
    """
    parser = argparse.ArgumentParser(
        prog="check_unmoved_modules.py", description=__doc__.splitlines()[0]
    )
    parser.add_argument(
        "--staged", action="store_true", required=True,
        help="judge the commit the index would make; exit 1 when it is refused",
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
    print(f"\n{_CLOSING.format(queue=QUEUE_PATH)}", file=stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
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
