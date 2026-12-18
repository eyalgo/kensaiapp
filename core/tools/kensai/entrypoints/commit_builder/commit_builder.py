#!/usr/bin/env python3
"""The commit builder's program: runs one builder command line on the collaborators `main` builds.

The command's reasoning is the docstring of `kensai.entrypoints.commit_builder`.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

# Run as a script, only this file's own folder is on the path. The folder that holds `kensai` is
# added from the file's own place, so the repository's core and a pinned copy of it each import
# their own.
_TOOLS_ROOT = str(Path(__file__).resolve().parents[3])
if _TOOLS_ROOT not in sys.path:
    sys.path.insert(0, _TOOLS_ROOT)

from kensai.adapters.filesystem import DiskFileSystem  # noqa: E402
from kensai.adapters.git import CommandLineGit  # noqa: E402
from kensai.adapters.marker_files import DiskMarkerFiles  # noqa: E402
from kensai.adapters.neutrality_check import VendorNeutralityCheck  # noqa: E402
from kensai.adapters.pinned_source import ManifestPinnedSources  # noqa: E402
from kensai.adapters.process_runner import SubprocessRunner  # noqa: E402
from kensai.adapters.referent_tree import DiskReferentTree  # noqa: E402
from kensai.adapters.skill_folders import SkillPathFolders  # noqa: E402
from kensai.adapters.terminal import FileDescriptors, StandardStreams  # noqa: E402
from kensai.domain.commit_builder.advance_op import AdvanceCall, advance  # noqa: E402
from kensai.domain.commit_builder.branch_observer import GitBranchObserver  # noqa: E402
from kensai.domain.commit_builder.changelog_contract import (  # noqa: E402
    changelog_refusal,
    user_invisible_refusal,
)
from kensai.domain.commit_builder.directional_check import commit_directional_refusal  # noqa: E402
from kensai.domain.commit_builder.marker_at_ref import UnknownRefError  # noqa: E402
from kensai.domain.commit_builder.marker_bump import bump_refusal  # noqa: E402
from kensai.domain.commit_builder.marker_observer import GitMarkerObserver  # noqa: E402
from kensai.domain.commit_builder.marker_report import markers_report, moved_markers_report  # noqa: E402
from kensai.domain.commit_builder.merge_op import run_git_merge  # noqa: E402
from kensai.domain.commit_builder.message_format import build_message  # noqa: E402
from kensai.domain.commit_builder.version_source import SourceFiles  # noqa: E402
from kensai.entrypoints.commit_builder.arg_parser import build_arg_parser  # noqa: E402
from kensai.entrypoints.commit_builder.body_file import read_body_file  # noqa: E402
from kensai.entrypoints.commit_builder.commit_builder_commit import run_commit  # noqa: E402
from kensai.entrypoints.commit_builder.program_path import builder_command  # noqa: E402
from kensai.ports.git import Git  # noqa: E402
from kensai.ports.marker_files import MarkerFiles  # noqa: E402
from kensai.ports.neutrality_check import NeutralityCheck  # noqa: E402
from kensai.ports.referent_tree import ReferentTree  # noqa: E402
from kensai.ports.terminal import Terminal  # noqa: E402

# The builder runs no git process and touches no disk of its own. `main()` is the one place that
# builds its real collaborators (`conventions.md` § Constructs: "A module is given its
# collaborators; it constructs none"), and the git and output work of `commit`, `merge` and
# `advance` lives in `core/tools/kensai/domain/commit_builder/`, on the `Git` port and the
# `Terminal` port.


def instance_repo_root() -> Path:
    """The kensaiapp instance root that owns this builder and its skills — the
    folder that holds `core/`, derived from this file's own location. Skill
    source resolves through `core/tools/kensai/domain/commit_builder/skill_version.py`,
    under either the flat or the grouped layout, against this instance root — whichever repo a
    commit actually lands in. For an external product the commit-target repo
    holds no skill source at all, so `Skill-Version:` provenance must resolve
    against the instance, never the commit target — that is why the call site
    hands this path (not `--repo`) to `resolve_skill_version`.

    **Not always a git repo itself.** Under a pin (`pin.py`), this file's own
    location is inside the pin's frozen copy, so this returns the pin's root —
    a plain directory tree, not something `git -C <this path>` can query. The
    resolvers turn to the pin's recorded `source_host_root` in
    `core/tools/kensai/domain/commit_builder/version_source.py`; nothing here needs
    to know the difference."""
    return Path(__file__).resolve().parents[5]


def _main(
    argv: list[str],
    *,
    index_git: Git,
    referent_tree: ReferentTree,
    source_files: SourceFiles,
    read_body_file: Callable[[str], str],
    marker_files: MarkerFiles,
    neutrality: NeutralityCheck,
    marker_observer: GitMarkerObserver,
    branch_observer: GitBranchObserver,
    instance_root: Callable[[], Path],
    remove_file: Callable[[str], None],
    program: Sequence[str],
    terminal: Terminal,
    git_terminal: Terminal,
) -> int:
    args = build_arg_parser().parse_args(argv)

    if args.op == "commit":
        return run_commit(
            args, argv=argv, index_git=index_git, referent_tree=referent_tree,
            source_files=source_files, read_body_file=read_body_file,
            marker_observer=marker_observer, instance_root=instance_root,
            remove_file=remove_file, program=program, terminal=terminal,
        )

    if args.op == "check-directional":
        return _run_check_directional(args, referent_tree=referent_tree)

    if args.op == "markers":
        return _run_markers(args, index_git=index_git, marker_files=marker_files)

    if args.op == "advance":
        return advance(
            _advance_call(args),
            git=index_git, referent_tree=referent_tree, terminal=terminal,
            git_terminal=git_terminal,
        )

    return _run_merge(
        args, index_git=index_git, marker_files=marker_files, neutrality=neutrality,
        branch_observer=branch_observer, terminal=terminal, git_terminal=git_terminal,
    )


def _run_check_directional(args: argparse.Namespace, *, referent_tree: ReferentTree) -> int:
    """Run `check-directional`: 0 when `commit` would take the line, else print its refusal and
    return 1."""
    refusal = commit_directional_refusal(args.repo, args.directional, files=referent_tree)
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 1
    return 0


def _run_markers(
    args: argparse.Namespace, *, index_git: Git, marker_files: MarkerFiles
) -> int:
    """Run `markers`: with `--base`, report the markers that moved since it, and otherwise report
    the markers of the given paths. Refused when neither is given or both are."""
    if args.base is not None:
        if args.paths:
            print(
                "commit_builder: refusing — markers --base takes no explicit "
                "paths; it discovers the changed set itself from the diff "
                "against --base",
                file=sys.stderr,
            )
            return 1
        try:
            report, exit_code = moved_markers_report(
                args.repo, args.base, git=index_git, files=marker_files
            )
        except UnknownRefError as exc:
            print(f"commit_builder: {exc}", file=sys.stderr)
            return 1
        if report:
            print(report)
        return exit_code
    if not args.paths:
        print(
            "commit_builder: markers needs --base <ref> or at least one path",
            file=sys.stderr,
        )
        return 1
    print(markers_report(args.paths, read_marker_text=marker_files.read_text))
    return 0


def _advance_call(args: argparse.Namespace) -> AdvanceCall:
    """The `AdvanceCall` the parsed command line describes."""
    return AdvanceCall(
        repo=args.repo, from_ref=args.from_ref, actor=args.actor,
        authorizer=args.authorizer, surface=args.surface,
        co_authored_by=args.co_authored_by, reasoning_effort=args.reasoning_effort,
        claude_session=args.claude_session,
    )


def _run_merge(
    args: argparse.Namespace,
    *,
    index_git: Git,
    marker_files: MarkerFiles,
    neutrality: NeutralityCheck,
    branch_observer: GitBranchObserver,
    terminal: Terminal,
    git_terminal: Terminal,
) -> int:
    """Run `merge`: build its message, return the first refusal it meets, stop there on
    `--check-only`, and otherwise run the git merge."""
    try:
        message = build_message(
            "merge",
            actor=args.actor,
            authorizer=args.authorizer,
            branch=args.branch,
            target_branch=args.target_branch,
            description=args.description,
            branch_commits=args.branch_commits,
            merge_context=args.merge_context,
            surface=args.surface,
            co_authored_by=args.co_authored_by,
            reasoning_effort=args.reasoning_effort,
            claude_session=args.claude_session,
            user_invisible=args.user_invisible,
        )
    except ValueError as exc:
        print(f"commit_builder: {exc}", file=sys.stderr)
        return 1
    refusal = _merge_refusal(
        args, index_git=index_git, marker_files=marker_files, branch_observer=branch_observer
    )
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return 1
    if args.check_only:
        return 0
    return run_git_merge(
        args.repo, args.branch, message, args.bump_specs, args.description,
        verbatim=args.user_invisible is not None, git=index_git, marker_files=marker_files,
        neutrality=neutrality, terminal=terminal, git_terminal=git_terminal,
    )


def _merge_refusal(
    args: argparse.Namespace,
    *,
    index_git: Git,
    marker_files: MarkerFiles,
    branch_observer: GitBranchObserver,
) -> str | None:
    """The first refusal a merge meets before it runs — the bump's, then the user-invisible
    reason's, then the changelog's — or None."""
    refusal = bump_refusal(
        args.repo, args.bump_specs, args.branch, git=index_git, files=marker_files
    )
    if refusal is None:
        refusal = user_invisible_refusal(args.branch, args.target_branch, args.user_invisible)
    if refusal is None:
        refusal = changelog_refusal(
            args.repo, args.branch, args.target_branch, args.user_invisible, branch_observer
        )
    return refusal


def _index_git() -> Git:
    """The real git port: the whole environment, so a call made inside a hook keeps the index git
    named there, and the bare name when `PATH` holds no git, so such a host fails at the run."""
    program = Path(shutil.which("git") or "git")
    return CommandLineGit(runner=SubprocessRunner(), program=program, env=os.environ)


def _source_files() -> SourceFiles:
    """The real source collaborators the version resolvers reach the machine through."""
    return SourceFiles(
        disk=DiskFileSystem(), pins=ManifestPinnedSources(), skills=SkillPathFolders()
    )


def _own_program() -> tuple[str, str]:
    """The command that runs this builder: its runner, then this program file, each by absolute
    path, so the put-back's rerun command and every caller name one path."""
    return builder_command(str(Path(__file__).resolve().parents[4]))


def main(argv: list[str] | None = None) -> int:
    """The composition root: the one place the builder's real collaborators are built, handed to
    `_main`, which reaches git and the disk through nothing else."""
    index_git = _index_git()
    marker_files = DiskMarkerFiles()
    return _main(
        sys.argv[1:] if argv is None else argv,
        index_git=index_git,
        referent_tree=DiskReferentTree(),
        source_files=_source_files(),
        read_body_file=read_body_file,
        marker_files=marker_files,
        neutrality=VendorNeutralityCheck(),
        marker_observer=GitMarkerObserver(git=index_git, files=marker_files),
        branch_observer=GitBranchObserver(index_git),
        instance_root=instance_repo_root,
        remove_file=os.remove,
        program=_own_program(),
        terminal=StandardStreams(stdout=sys.stdout, stderr=sys.stderr),
        git_terminal=FileDescriptors(write=os.write),
    )


if __name__ == "__main__":
    sys.exit(main())
