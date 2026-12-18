"""Tests of `commit_builder.py`: the `--reasoning-effort` levels, and a commit with no
`Co-Authored-By:`, through its command.

The tests of what a message says are `core/tools/tests/unit/test_message_format.py`'s, which
holds the characterization of the commit, merge and advance formats. The tests here reach the
builder's own `main`. The tests of the parser alone are `test_commit_builder_arg_parser.py`'s.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import _init_repo


@pytest.mark.parametrize("operation", ("commit", "merge", "advance"))
def test_every_builder_operation_exposes_the_reasoning_effort_choices(operation, capsys):
    with pytest.raises(SystemExit) as raised:
        commit_builder.main([operation, "--help"])
    assert raised.value.code == 0
    assert "--reasoning-effort {low,medium,high,xhigh,max}" in capsys.readouterr().out


_REPO_ROOT = Path(__file__).resolve().parents[4]


# A statement of the level set that stops at `xhigh`. The gaps are the ones the five statements
# found on 2026-09-30 needed (`", "`, `` `, ` ``, ` | `, `, or `), with room to spare; `max` is
# looked for within the same reach after `xhigh`, so `xhigh | max` and ``xhigh`, or `max`` pass.
_FOUR_LEVEL_STATEMENT = re.compile(r"low.{1,12}medium.{1,12}high.{1,14}xhigh(?!.{0,14}max)")
_SWEPT_ROOTS = (Path("core"),)


def _four_level_statements():
    """Every `path:line` under the swept roots that states the level set as four — walked from
    disk, so a statement added tomorrow is held to the rule the day it lands."""
    found = []
    for root in _SWEPT_ROOTS:
        for path in sorted((_REPO_ROOT / root).rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.name.startswith("test_"):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for number, line in enumerate(text.splitlines(), start=1):
                if _FOUR_LEVEL_STATEMENT.search(line):
                    found.append(f"{path.relative_to(_REPO_ROOT)}:{number}")
    return found


def test_no_statement_of_the_level_set_names_four_levels():
    assert _four_level_statements() == []


def test_the_four_level_sweep_reads_a_five_level_statement_as_complete():
    # The sweep's own discrimination: it must catch each spelling the tree used for four levels
    # and pass the same spelling once `max` follows, or a clean result above proves nothing.
    four = (
        'choices=("low", "medium", "high", "xhigh"),',
        "exactly one of `low`, `medium`, `high`, or `xhigh`.",
        "Reasoning-Effort: <low | medium | high | xhigh>",
    )
    five = (
        'choices=("low", "medium", "high", "xhigh", "max"),',
        "exactly one of `low`, `medium`, `high`, `xhigh`, or `max`.",
        "Reasoning-Effort: <low | medium | high | xhigh | max>",
    )

    assert all(_FOUR_LEVEL_STATEMENT.search(statement) for statement in four)
    assert not any(_FOUR_LEVEL_STATEMENT.search(statement) for statement in five)


def test_the_cli_accepts_a_commit_with_no_co_authored_by(tmp_path):
    repo = tmp_path
    _init_repo(repo)
    (repo / "a.txt").write_text("hi\n")

    code = commit_builder.main(
        [
            "--repo", str(repo), "commit",
            "--add", "a.txt",
            "--subject", "skeleton: the frame",
            "--role", "Product",
            "--directional", "Finish-line: example-product — progress: it",
            "--surface", "product-skeleton",
        ]
    )

    assert code == 0
    message = subprocess.run(
        ["git", "-C", str(repo), "log", "-1", "--format=%B"],
        capture_output=True, text=True,
    ).stdout
    assert "Surface: product-skeleton" in message
    assert "Co-Authored-By:" not in message
