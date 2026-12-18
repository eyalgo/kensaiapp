#!/usr/bin/env python3
"""List the biggest changes a project sealed, for a change not yet built to be set beside.

Usage: `sealed_sizes.py --project <project> [--whole-instance] [--limit <n>]
[--instance-root <main checkout>]`.

WHY THIS EXISTS: the PM's size check compares a new change with what one walk has already sealed.
A run that searched history for itself would read a different set each time.

It reads and never writes. Exit 0 prints the list, or says in the same text that there is nothing to
compare with or what could not be read, so a run goes on from every such answer. Exit 2 means the
call itself was wrong, with one line saying how on stderr.

`cli` is the composition root: the one place the real git, disk and product home are built.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

_TOOLS_ROOT = str(Path(__file__).resolve().parents[2])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

import development_path  # noqa: E402

from kensai.adapters.filesystem import DiskFileSystem  # noqa: E402
from kensai.adapters.git import CommandLineGit  # noqa: E402
from kensai.adapters.process_runner import SubprocessRunner  # noqa: E402
from kensai.adapters.product_home import DeclaredProductHome  # noqa: E402
from kensai.domain.sealed_sizes.history import SealedHistory  # noqa: E402
from kensai.domain.sealed_sizes.report import report  # noqa: E402

DEFAULT_LIMIT = 10


def _positive(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise argparse.ArgumentTypeError(f"'{text}' is not a positive whole number")
    return int(text)


def parse_call(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="sealed_sizes")
    parser.add_argument("--project", required=True, help="a folder name under system/projects/")
    parser.add_argument(
        "--whole-instance", action="store_true",
        help="list every project's changes, also when the project has sealed changes of its own")
    parser.add_argument(
        "--instance-root", type=Path, default=Path.cwd(),
        help="the instance's main checkout (default: the working directory)")
    parser.add_argument(
        "--limit", type=_positive, default=DEFAULT_LIMIT,
        help="how many changes to list (default: %(default)s)")
    return parser.parse_args(argv)


def main(
    project: str, *, whole_instance: bool, limit: int, history: SealedHistory, stdout: TextIO,
    stderr: TextIO,
) -> int:
    """The command's whole behaviour once its call is read."""
    projects = history.projects()
    if project not in projects:
        print(
            f"sealed_sizes: error: no project '{project}' under system/projects/; "
            f"the projects are: {', '.join(projects) or 'none'}", file=stderr)
        return 2
    yardstick = history.yardstick(project, whole_instance=whole_instance)
    stdout.write(report(yardstick, limit=limit))
    return 0


def cli() -> int:
    call = parse_call(sys.argv[1:])
    git = CommandLineGit(
        runner=SubprocessRunner(), program=Path(shutil.which("git") or "git"), env=os.environ)
    product_home = DeclaredProductHome(
        repos=development_path.GitRepos(development_path.Git()), user_home=os.environ.get("HOME"))
    history = SealedHistory(
        git=git, files=DiskFileSystem(), product_home=product_home,
        instance=call.instance_root.resolve())
    return main(
        call.project, whole_instance=call.whole_instance, limit=call.limit, history=history,
        stdout=sys.stdout, stderr=sys.stderr)


if __name__ == "__main__":
    sys.exit(cli())
