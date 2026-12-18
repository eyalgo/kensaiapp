"""The attribution options the `commit`, `merge` and `advance` subcommands declare alike."""

from __future__ import annotations

import argparse

from kensai.entrypoints.commit_builder.effort_levels import REASONING_EFFORT_LEVELS


def add_attribution_arguments(
    subparser: argparse.ArgumentParser, *, claude_session_help: str
) -> None:
    """Declare `--surface`, `--co-authored-by`, `--reasoning-effort` and `--claude-session` on
    `subparser`, in that order. `claude_session_help` is the `--claude-session` help text, which
    names the commit, the merge or the advance the session produced."""
    subparser.add_argument("--surface", required=True)
    subparser.add_argument("--co-authored-by")
    subparser.add_argument(
        "--reasoning-effort", choices=REASONING_EFFORT_LEVELS,
        help="resolved runtime reasoning effort; never inferred by the builder",
    )
    subparser.add_argument("--claude-session", help=claude_session_help)
