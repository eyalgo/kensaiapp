"""Tests of the commit builder's command line: what its parser accepts, refuses and defaults.

The parser is `kensai.entrypoints.commit_builder.arg_parser.build_arg_parser`. The tests here call
it directly, so no process starts and no repository is made.

WHY THIS FILE EXISTS: these tests sat in `test_commit_builder_trailers.py`,
`test_commit_builder_staged_set_guard.py` and `test_commit_builder_workflow_version.py`, which
reach the builder through `main`. They call the parser alone, so they moved here with their helpers
and every assertion unchanged.
"""

from __future__ import annotations

import pytest

import agent_run
from kensai.domain.commit_builder.message_format import build_message
from kensai.entrypoints.commit_builder import arg_parser

CO_AUTHORED_BY = "Claude Sonnet 5 <noreply@anthropic.com>"


@pytest.mark.parametrize("operation", ("commit", "merge", "advance"))
def test_every_builder_operation_refuses_an_unknown_reasoning_effort_before_git(operation):
    parser = arg_parser.build_arg_parser()
    with pytest.raises(SystemExit) as raised:
        parser.parse_args([operation, "--reasoning-effort", "extreme"])
    assert raised.value.code == 2


# The smallest argv each operation's parser accepts, so a level can be offered to the real
# `--reasoning-effort` flag rather than handed to `build_message` past the parser that admits it.
_PARSEABLE_ARGV = {
    "commit": [
        "commit", "--subject", "s", "--actor", "developer",
        "--directional", "Shukuba: proto — progress: x", "--surface", "Codex",
    ],
    "merge": [
        "merge", "--branch", "topic", "--target-branch", "main", "--description", "d",
        "--actor", "pm", "--merge-context", "ctx", "--surface", "Codex",
    ],
    "advance": ["advance", "--from", "main", "--actor", "developer", "--surface", "Codex"],
}


_MESSAGE_FIELDS = {
    "commit": dict(
        subject="s", actor="developer", directional="Shukuba: proto — progress: x",
    ),
    "merge": dict(
        actor="pm", branch="topic", target_branch="main", description="d", merge_context="ctx",
    ),
    "advance": dict(actor="developer", from_ref="main", branch="topic", taken_sha="a" * 40),
}


def _admitted_reasoning_effort(operation, level):
    """The level as the operation's own parser hands it on — `SystemExit` when it refuses it."""
    parser = arg_parser.build_arg_parser()
    return parser.parse_args(
        [*_PARSEABLE_ARGV[operation], "--reasoning-effort", level]
    ).reasoning_effort


@pytest.mark.parametrize("operation", ("commit", "merge", "advance"))
@pytest.mark.parametrize(
    "co_authored_by,line_before",
    (
        (CO_AUTHORED_BY, f"Co-Authored-By: {CO_AUTHORED_BY}"),
        (None, "Surface: Codex"),
    ),
    ids=("after-co-authored-by", "after-surface"),
)
def test_every_operation_accepts_max_and_writes_one_max_trailer(
    operation, co_authored_by, line_before
):
    message = build_message(
        operation, surface="Codex", co_authored_by=co_authored_by,
        reasoning_effort=_admitted_reasoning_effort(operation, "max"),
        **_MESSAGE_FIELDS[operation],
    )
    lines = message.split("\n\n")[-1].splitlines()

    assert lines.count("Reasoning-Effort: max") == 1
    assert sum(line.startswith("Reasoning-Effort:") for line in lines) == 1
    assert lines[lines.index("Reasoning-Effort: max") - 1] == line_before


@pytest.mark.parametrize("operation", ("commit", "merge", "advance"))
@pytest.mark.parametrize("effort", list(agent_run.Effort), ids=lambda effort: effort.value)
def test_every_agent_run_effort_value_is_admitted_by_each_operation(operation, effort):
    # The builder states its own set rather than importing the launcher's vocabulary
    # (`agent_run.Effort`), so this is what holds the two together: a level a launch can
    # resolve is a level the builder can record.
    assert _admitted_reasoning_effort(operation, effort.value) == effort.value


def test_omitted_staging_and_hatch_flags_default_to_empty_and_off(tmp_path):
    # An omitted flag still defaults to [] (and --take-index defaults off) —
    # locks the argparse wiring directly, independent of the accumulate fix
    # (Task 2) that also touches these declarations.
    args = arg_parser.build_arg_parser().parse_args([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "work",
        "--actor", "developer",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])
    assert args.add_paths == []
    assert args.rm_paths == []
    assert args.staged_paths == []
    assert args.take_index is False


def test_directional_wiring_merge_op_still_takes_no_directional():
    # The merge parser never grew a --directional — this wiring lives on the
    # commit branch of main() only.
    args = arg_parser.build_arg_parser().parse_args([
        "merge",
        "--branch", "x", "--target-branch", "y", "--description", "z",
        "--actor", "pm", "--merge-context", "m",
        "--surface", "s", "--co-authored-by", "c",
    ])
    assert not hasattr(args, "directional")


def test_the_help_description_ends_with_the_merge_format_owners_new_path():
    """CP-2833: the description names the module that owns the merge format by its path, not
    as "this module"."""
    description = " ".join(arg_parser.build_arg_parser().description.split())

    assert description.endswith(
        "the merge format is defined by "
        "core/tools/kensai/domain/commit_builder/message_format.py) and run the git op."
    )


def test_the_markers_help_line_is_printed_word_for_word():
    """The help the builder prints is its output, so the shared-names rename leaves it word for
    word, even where it names a function the rename gave a new spelling."""
    help_text = " ".join(arg_parser.build_arg_parser().format_help().split())

    assert (
        "print each path's version marker (form, line, semver), out of _locate_marker"
        in help_text
    )
