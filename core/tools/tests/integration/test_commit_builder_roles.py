"""Tests of `commit_builder.py`: the identity flags through its command."""

from __future__ import annotations

import subprocess

import pytest

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    CO_AUTHORED_BY,
    _commit_body,
    _init_repo,
    _merge_argv,
)


def test_actor_skill_map_is_deleted():
    # The actor->skill derivation is retired; provenance is explicit --skill
    # only. The map's continued existence would mean the derivation could be
    # reintroduced silently, so its absence is asserted directly.
    assert not hasattr(commit_builder, "ACTOR_SKILL")


# ── the resolver tracks the NAMED skill, not another present on disk ─────────
# Two producing skills exist on disk; the resolver must resolve the NAMED one,
# never whichever it happens to find. (Formerly framed as "explicit --skill
# overrides the actor default"; the actor derivation is retired, so what remains
# worth pinning is that the value tracks the passed name exactly.)

def test_unknown_actor_cli_exits_nonzero(tmp_path):
    # Coverage add (Step 1b): the CLI-level refusal path, not just the raise.
    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "work",
        "--actor", "some-future-agent",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])
    assert exit_code != 0


def test_role_flag_lands_verbatim_through_cli(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "retire: shukuba/thing → trail/",
        "--role", "Product",
        "--add", "work.txt",
        "--directional", "Shukuba: thing — progress: reached, retired to trail",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    trailer_block = _commit_body(tmp_path).strip().split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: thing — progress: reached, retired to trail",
        "Role: Product",
        "Surface: Claude Code",
        f"Co-Authored-By: {CO_AUTHORED_BY}",
    ]


def test_actor_and_role_are_mutually_exclusive(tmp_path):
    # The CLI forbids passing both — exactly one identity channel.
    with pytest.raises(SystemExit):
        commit_builder.main([
            "--repo", str(tmp_path),
            "commit",
            "--subject", "work",
            "--actor", "pm",
            "--role", "Product",
            "--directional", "Shukuba: x — none — y",
            "--surface", "Claude Code",
            "--co-authored-by", CO_AUTHORED_BY,
        ])


def test_neither_actor_nor_role_errors(tmp_path):
    # The identity group is required — omitting both is a CLI error.
    with pytest.raises(SystemExit):
        commit_builder.main([
            "--repo", str(tmp_path),
            "commit",
            "--subject", "work",
            "--directional", "Shukuba: x — none — y",
            "--surface", "Claude Code",
            "--co-authored-by", CO_AUTHORED_BY,
        ])


def test_a_content_editor_commit_lands_its_role_through_the_cli(tmp_path):
    # The seat is committable end to end: the CLI, not only build_message, lands a real commit
    # whose trailer names the seat — the spec's own scratch-repo example.
    _init_repo(tmp_path)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "content-editor: the change's text",
        "--actor", "content-editor",
        "--allow-empty",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert "Role: Content Editor" in _commit_body(tmp_path).splitlines()


def test_a_content_editor_merge_is_refused_through_the_cli(tmp_path, capsys):
    # The refusal as the spec states it: the exact line on stderr, exit 1, and no merge made.
    main_branch = _init_repo(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args], capture_output=True, text=True, check=True,
        ).stdout.strip()

    git("checkout", "-qb", "feature")
    git("commit", "-q", "--allow-empty", "-m", "feature: work")
    git("checkout", "-q", main_branch)
    head_before = git("rev-parse", "HEAD")
    argv = _merge_argv(tmp_path, main_branch)
    argv[argv.index("--actor") + 1] = "content-editor"
    bump = argv.index("--bump")
    del argv[bump:bump + 2]

    exit_code = commit_builder.main(argv)

    assert exit_code == 1
    assert capsys.readouterr().err.strip() == (
        "commit_builder: unknown merge actor 'content-editor' has no MERGE_AUTHORIZER mapping — "
        "refusing to build a merge with no derivable Merge-Authorized:"
    )
    assert git("rev-parse", "HEAD") == head_before  # no merge was made
    assert not (tmp_path / ".git" / "MERGE_HEAD").exists()


def test_a_qa_commit_lands_its_role_through_the_cli(tmp_path):
    # QA is a seat that may originate a commit: the CLI, not only the table, lands a real commit
    # whose trailer names the seat. On the base commit the same call exits 1 with the unknown-actor
    # line, because `AGENT_ROLE` holds no `qa` key.
    _init_repo(tmp_path)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "qa: the change's scenarios",
        "--actor", "qa",
        "--allow-empty",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert "Role: QA" in _commit_body(tmp_path).splitlines()


def test_a_qa_merge_is_refused_through_the_cli(tmp_path, capsys):
    # The refusal as it stands today, pinned in the commit that seats QA: the exact line on stderr,
    # exit 1, and no merge made. It passes on the base commit too, as a characterization.
    main_branch = _init_repo(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args], capture_output=True, text=True, check=True,
        ).stdout.strip()

    git("checkout", "-qb", "feature")
    git("commit", "-q", "--allow-empty", "-m", "feature: work")
    git("checkout", "-q", main_branch)
    head_before = git("rev-parse", "HEAD")
    argv = _merge_argv(tmp_path, main_branch)
    argv[argv.index("--actor") + 1] = "qa"
    bump = argv.index("--bump")
    del argv[bump:bump + 2]

    exit_code = commit_builder.main(argv)

    assert exit_code == 1
    assert capsys.readouterr().err.strip() == (
        "commit_builder: unknown merge actor 'qa' has no MERGE_AUTHORIZER mapping — "
        "refusing to build a merge with no derivable Merge-Authorized:"
    )
    assert git("rev-parse", "HEAD") == head_before  # no merge was made
    assert not (tmp_path / ".git" / "MERGE_HEAD").exists()
