"""The command-line parser the commit builder reads every operation's options with. It declares
every subcommand but `commit`, whose options are in `arg_parser_commit.py`."""

from __future__ import annotations

import argparse

from kensai.domain.commit_builder.role_tables import INTERACTIVE_MERGE_AUTHORIZERS
from kensai.entrypoints.commit_builder.arg_parser_attribution import add_attribution_arguments
from kensai.entrypoints.commit_builder.arg_parser_commit import add_commit_parser


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="commit_builder.py",
        description=(
            "Assemble a canonical commit or merge message (commit trailers in "
            "canonical order per core/doctrine/governance/commit_format.md; the "
            "merge format is defined by "
            "core/tools/kensai/domain/commit_builder/message_format.py) and run the git op."
        ),
    )
    parser.add_argument(
        "--repo", default=".", help="repo to run the git op in (default: cwd)"
    )

    subparsers = parser.add_subparsers(dest="op", required=True)

    add_commit_parser(subparsers)
    _add_merge_parser(subparsers)
    _add_advance_parser(subparsers)
    _add_check_directional_parser(subparsers)
    _add_markers_parser(subparsers)

    return parser


def _add_merge_parser(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Declare the `merge` subcommand: `--check-only`, `--branch`, `--target-branch`,
    `--description`, `--branch-commits`, then the `--authorizer` / `--actor` group, the landing
    options and the attribution options."""
    merge_parser = subparsers.add_parser("merge", help="assemble + run a git merge --no-ff")
    merge_parser.add_argument(
        "--check-only", action="store_true",
        help=(
            "validate merge metadata, bumps, the --user-invisible reason and, for a merge into "
            "main, the changelog entry, without any repository effects"
        ),
    )
    merge_parser.add_argument("--branch", required=True, help="the branch being merged")
    merge_parser.add_argument("--target-branch", required=True)
    merge_parser.add_argument("--description", required=True, help="one-line change description")
    merge_parser.add_argument(
        "--branch-commits",
        nargs="*",
        action="extend",
        default=[],
        help=(
            "each branch commit line (git log <target>..<branch> --oneline); "
            "the builder prefixes each with '-> '. Repeats accumulate "
            "(`--branch-commits a --branch-commits b` == `--branch-commits a b`)."
        ),
    )
    _add_merge_identity(merge_parser)
    _add_merge_landing_arguments(merge_parser)
    add_attribution_arguments(
        merge_parser,
        claude_session_help=(
            "URL of the session that made this merge; placed after Reasoning-Effort: when "
            "present, otherwise after Co-Authored-By:. Optional — omit it and no line is "
            "written."
        ),
    )


def _add_merge_identity(merge_parser: argparse.ArgumentParser) -> None:
    """Declare the `--authorizer` / `--actor` group, of which exactly one is required."""
    # Exactly one of --actor (an agent: derive the authorizer from MERGE_AUTHORIZER) or
    # --authorizer (interactive: the human-gated authorizer, verbatim but validated). Mirrors the
    # commit path's --actor/--role split, which the merge path did not have.
    merge_identity = merge_parser.add_mutually_exclusive_group(required=True)
    merge_identity.add_argument(
        "--authorizer",
        help=(
            "the Merge-Authorized: value for an INTERACTIVE, human-gated merge, with no subagent "
            f"identity to derive from. Allowed: {sorted(INTERACTIVE_MERGE_AUTHORIZERS)}"
        ),
    )
    merge_identity.add_argument(
        "--actor",
        help=(
            "the merge actor; mapped through MERGE_AUTHORIZER to derive the Merge-Authorized: "
            "authorizer"
        ),
    )


def _add_merge_landing_arguments(merge_parser: argparse.ArgumentParser) -> None:
    """Declare `--merge-context`, `--bump` and `--user-invisible`, which say how the merge lands."""
    merge_parser.add_argument(
        "--merge-context",
        required=True,
        help=(
            "the authorization context after the authorizer, e.g. "
            "'tobiishi-seal <key> (PoC: green suite)' — builder emits "
            "'Merge-Authorized: <authorizer> — <merge-context>'"
        ),
    )
    merge_parser.add_argument(
        "--bump",
        action="extend",
        nargs="*",
        default=[],
        dest="bump_specs",
        metavar="PATH=LEVEL",
        help=(
            "bump a file's version marker one level (major|minor|patch) and "
            "land it INSIDE the merge commit — e.g. "
            "core/doctrine/setup/kensaiapp_structure.md=minor. All five forms "
            "`versioning.md` names are moved: a frontmatter `version:`, a "
            "Python `__version__`, a workflow `// Version:`, a plugin "
            "manifest's `\"version\"` and a shell "
            "`# Version:` header (which gains a new entry above the current "
            "one, carrying --description, rather than being rewritten in "
            "place). Per `versioning.md` §Bump semantics a branch never edits "
            "a version marker; the commit that lands the edit on main sets "
            "the number, and for branch work that commit is this merge. "
            "Repeats accumulate. An unusable spec refuses before the merge "
            "runs."
        ),
    )
    merge_parser.add_argument(
        "--user-invisible",
        metavar="REASON",
        help=(
            "declare that this merge changes nothing a user sees, with a one-line REASON. The "
            "merge commit's body ends with 'User-invisible: REASON'. Without it, a merge into "
            "main is refused unless the branch adds an entry under '## [Unreleased]' in a "
            "CHANGELOG.md."
        ),
    )


def _add_advance_parser(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Declare the `advance` subcommand: `--from`, the `--actor` / `--authorizer` group and the
    attribution options."""
    advance_parser = subparsers.add_parser(
        "advance",
        help=(
            "merge --from <ref>'s commit into the checked-out branch as a --no-ff merge "
            "authorized by the branch's own actor — a branch taking main's advance"
        ),
    )
    advance_parser.add_argument(
        "--from",
        required=True,
        dest="from_ref",
        help=(
            "the ref whose commit is merged into the checked-out branch. No default — "
            "never assumed to be main."
        ),
    )
    # Exactly one of --actor (any commit actor; mapped through AGENT_ROLE directly, never
    # MERGE_AUTHORIZER — an advance lands nothing on main) or --authorizer (interactive: the
    # same closed INTERACTIVE_MERGE_AUTHORIZERS set the merge path uses).
    advance_identity = advance_parser.add_mutually_exclusive_group(required=True)
    advance_identity.add_argument(
        "--actor",
        help=(
            "the caller's own agent_type; mapped through AGENT_ROLE to derive "
            "Merge-Authorized: — any commit actor may authorize an advance"
        ),
    )
    advance_identity.add_argument(
        "--authorizer",
        help=(
            "the Merge-Authorized: value for an INTERACTIVE, human-gated advance, with no "
            f"subagent identity to derive from. Allowed: {sorted(INTERACTIVE_MERGE_AUTHORIZERS)}"
        ),
    )
    add_attribution_arguments(
        advance_parser,
        claude_session_help=(
            "URL of the session that made this advance; placed after Reasoning-Effort: "
            "when present, otherwise after Co-Authored-By:. Optional — omit it and no line "
            "is written."
        ),
    )


def _add_check_directional_parser(
    subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]",
) -> None:
    """Declare the `check-directional` subcommand."""
    check_parser = subparsers.add_parser(
        "check-directional",
        help="judge a --directional line as commit would, and commit nothing",
    )
    check_parser.add_argument(
        "--directional",
        required=True,
        help="the full Shukuba:/Finish-line:/Michi: line a later commit will carry. Exits 0 when "
             "commit would take it, else prints commit's refusal and exits 1 — for a caller "
             "that commits only after an effect it cannot undo, such as the seal's product merge",
    )


def _add_markers_parser(subparsers: "argparse._SubParsersAction[argparse.ArgumentParser]") -> None:
    """Declare the `markers` subcommand: the paths and `--base`."""
    markers_parser = subparsers.add_parser(
        "markers",
        help="print each path's version marker (form, line, semver), out of _locate_marker",
    )
    markers_parser.add_argument(
        "paths",
        nargs="*",
        help="one or more file paths to resolve a marker for, in the order to report them. "
             "Omit when --base is given — that mode discovers the changed set itself",
    )
    markers_parser.add_argument(
        "--base",
        help="a ref — walk the files that differ between it and the working tree and name "
             "every one whose version marker moved (gained, lost, or changed semver), "
             "exiting non-zero when at least one did. A clean comparison prints nothing "
             "and exits 0, so a gate reads the exit code rather than the text. Mutually "
             "exclusive with explicit paths, which this mode discovers on its own.",
    )

