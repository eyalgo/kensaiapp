"""Tests of `commit_builder.py`: model and provenance trailers end to end through a real commit."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    CO_AUTHORED_BY,
    _add_prompt_fixture,
    _add_skill_fixture,
    _commit_body,
    _git_raw,
    _init_repo,
    _main_in_instance,
    _name_status,
    _working_tree_clean,
)


# ── Codex model attribution — real commit and merge carry the assigned model ─
# `codex-assigned-model-attribution` changes what the runtime hands the
# builder, never the builder itself: `build_message` already places a
# caller-supplied `co_authored_by` in canonical order for both operations
# (§ Blast Radius). These prove a concrete Codex model reaches a real commit
# and a real merge unchanged, alongside the retained Claude and model-less
# real-operation paths and the staged-set guard.

def test_codex_model_commit_lands_canonical_trailers(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: real commit through the builder",
        "--body", "Proof a Codex model reaches a real commit.",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Shukuba: commit-builder — progress: builds it",
        "--surface", "Codex",
        "--co-authored-by", "gpt-5.6-terra <noreply@openai.com>",
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    assert body.count("Surface: Codex") == 1
    assert body.count("Co-Authored-By: gpt-5.6-terra <noreply@openai.com>") == 1
    trailer_block = body.strip().split("\n\n")[-1]
    assert trailer_block.splitlines() == [
        "Shukuba: commit-builder — progress: builds it",
        "Role: Developer",
        "Surface: Codex",
        "Co-Authored-By: gpt-5.6-terra <noreply@openai.com>",
    ]


def test_codex_model_merge_lands_canonical_trailers(tmp_path):
    main_branch = _init_repo(tmp_path)

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    git("checkout", "-q", "-b", "feature")
    (tmp_path / "feature.txt").write_text("feature\n")
    git("add", "feature.txt")
    git("commit", "-q", "-m", "feature: add a thing")
    git("checkout", "-q", main_branch)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "bring in the feature",
        "--branch-commits", "feature: add a thing",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--surface", "Codex",
        "--co-authored-by", "gpt-5.6-sol <noreply@openai.com>",
    ])

    assert exit_code == 0
    parents = git("rev-list", "--parents", "-n", "1", "HEAD").split()
    assert len(parents) == 3  # self + two parents
    body = _commit_body(tmp_path)
    assert body.count("Surface: Codex") == 1
    assert body.count("Co-Authored-By: gpt-5.6-sol <noreply@openai.com>") == 1
    trailer_lines = body.strip().splitlines()
    merge_line = next(i for i, line in enumerate(trailer_lines)
                       if line.startswith("Merge-Authorized:"))
    assert trailer_lines[merge_line + 1] == "Surface: Codex"
    assert trailer_lines[merge_line + 2] == "Co-Authored-By: gpt-5.6-sol <noreply@openai.com>"


def test_claude_and_model_less_builder_paths_remain_unchanged(tmp_path):
    main_branch = _init_repo(tmp_path)

    # A real Claude-attributed commit keeps its supplied attribution.
    (tmp_path / "work.txt").write_text("work\n")
    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: real commit through the builder",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Shukuba: commit-builder — progress: builds it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])
    assert exit_code == 0
    assert f"Co-Authored-By: {CO_AUTHORED_BY}" in _commit_body(tmp_path)

    # A real deterministic (model-less) commit still carries no
    # `Co-Authored-By:` at all.
    (tmp_path / "deterministic.txt").write_text("no model\n")
    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "skeleton: the frame",
        "--role", "Product",
        "--add", "deterministic.txt",
        "--directional", "Finish-line: example-product — progress: it",
        "--surface", "product-skeleton",
    ])
    assert exit_code == 0
    assert "Co-Authored-By:" not in _commit_body(tmp_path)

    # A real deterministic (model-less) merge also carries no line.
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    git("checkout", "-q", "-b", "feature")
    (tmp_path / "feature.txt").write_text("feature\n")
    git("add", "feature.txt")
    git("commit", "-q", "-m", "feature: add a thing")
    git("checkout", "-q", main_branch)

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", "bring in the feature",
        "--branch-commits", "feature: add a thing",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--surface", "product-skeleton",
    ])
    assert exit_code == 0
    assert "Co-Authored-By:" not in _commit_body(tmp_path)


def test_codex_model_attribution_does_not_bypass_the_staged_set_guard(tmp_path, capsys):
    # The observed-incident shape, repeated with Codex model attribution
    # supplied: an undeclared foreign path in the index must still refuse the
    # commit, regardless of what attribution the caller passes.
    _init_repo(tmp_path)
    (tmp_path / "foreign.txt").write_text("someone else's work\n")
    _git_raw(tmp_path, "add", "foreign.txt")
    (tmp_path / "own.txt").write_text("mine\n")
    head_before = _git_raw(tmp_path, "rev-parse", "HEAD").strip()
    staged_before = _git_raw(tmp_path, "show", ":foreign.txt")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: my own change",
        "--actor", "developer",
        "--add", "own.txt",
        "--directional", "Shukuba: proto — progress: x",
        "--surface", "Codex",
        "--co-authored-by", "gpt-5.6-terra <noreply@openai.com>",
    ])

    assert exit_code != 0
    assert _git_raw(tmp_path, "rev-parse", "HEAD").strip() == head_before
    assert _git_raw(tmp_path, "show", ":foreign.txt") == staged_before
    stderr = capsys.readouterr().err
    assert "foreign.txt" in stderr


# ── Skill-Version: provenance — end-to-end through main()'s commit path ─────
# main() wires resolve_skill_version into the commit op only; the merge op
# never reads it. Resolution runs against the *instance* repo (where the skill
# source lives), never --repo — for an external product the commit-target repo
# holds no `.claude/skills/`. The main() tests that exercise this pin
# `instance_repo_root` to their throwaway repo via monkeypatch, so tmp_path
# controls skill presence. Under the explicit-only contract, the provenance
# line appears IFF the caller passes --skill AND that skill's source resolves:
# the execution-half tests above pass a producing actor (`developer`) with NO
# --skill and stay at the 4-line trailer block; the with-skill test below adds
# the SKILL.md fixture and passes --skill to make the line appear.

def test_end_to_end_actor_without_skill_omits_line(tmp_path):
    # Explicit-only: a producing actor that passes NO --skill lands no
    # Skill-Version line, even with that actor's former default skill present on
    # disk. This is the exact case the retired actor-derivation stamped falsely.
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "development-implementation", version="1.7.0")
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: real commit through the builder",
        "--body", "No --skill, so no provenance line.",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Shukuba: commit-builder — progress: builds it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert "Skill-Version:" not in _commit_body(tmp_path)


def test_end_to_end_explicit_skill_lands_line(tmp_path):
    # An explicit --skill lands the provenance line last in the trailer block.
    _init_repo(tmp_path)
    # Pin skill resolution to the throwaway repo so the fixture below is the
    # one main() reads — resolution follows the instance repo, not --repo.
    _add_skill_fixture(tmp_path, "development-implementation", version="1.7.0")
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: real commit through the builder",
        "--body", "Explicit --skill wires the provenance line.",
        "--actor", "developer",
        "--skill", "development-implementation",
        "--add", "work.txt",
        "--directional", "Shukuba: commit-builder — progress: builds it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    matches = re.findall(r"^Skill-Version: .*$", body, flags=re.MULTILINE)
    assert len(matches) == 1
    assert re.match(
        r"^Skill-Version: development-implementation@\d+\.\d+\.\d+ [0-9a-f]{40}$",
        matches[0],
    )
    trailer_block = body.strip().split("\n\n")[-1]
    assert trailer_block.splitlines()[-1] == matches[0]


def test_end_to_end_explicit_skill_names_the_producing_skill(tmp_path):
    # --actor cto --skill product-sdd-write must stamp product-sdd-write — the
    # skill actually named — not some other producing skill the cto also owns.
    # This is the exact commit the product-sdd-write check makes: a cto subagent
    # running product-sdd-write against an external product.
    _init_repo(tmp_path)
    # Both skills the cto owns exist on disk, so a wrong resolution would still
    # find *a* skill — the assertion pins the NAME, catching resolution of the
    # wrong one.
    _add_skill_fixture(tmp_path, "product-srs", version="2.0.0")
    _add_skill_fixture(tmp_path, "product-sdd-write", version="1.0.0")
    (tmp_path / "SDD.md").write_text("# SDD\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cto: draft the example-product SDD (round 1)",
        "--body", "Proof --skill names the producing skill exactly.",
        "--actor", "cto",
        "--skill", "product-sdd-write",
        "--add", "SDD.md",
        "--directional", "Shukuba: product-sdd-write — progress: checks it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    matches = re.findall(r"^Skill-Version: .*$", body, flags=re.MULTILINE)
    assert len(matches) == 1
    assert re.match(
        r"^Skill-Version: product-sdd-write@\d+\.\d+\.\d+ [0-9a-f]{40}$",
        matches[0],
    ), f"expected product-sdd-write, got {matches[0]!r}"


def test_end_to_end_non_producing_actor_omits_line(tmp_path):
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
    body = _commit_body(tmp_path)
    assert "Skill-Version:" not in body


# ── Prompt-Version: provenance — end-to-end through main()'s commit path ───
# Same wiring as Skill-Version:, same instance-not---repo resolution, and the
# two flags are independent — passing one says nothing about the other.

def test_end_to_end_explicit_prompt_lands_line(tmp_path):
    _init_repo(tmp_path)
    _add_prompt_fixture(tmp_path, "cto_create_domain_doctrine", version="1.0.0")
    (tmp_path / "doctrine.md").write_text("# doctrine\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cto: the instance states its domain doctrine",
        "--body", "Explicit --prompt wires the provenance line.",
        "--role", "CTO",
        "--prompt", "cto_create_domain_doctrine",
        "--add", "doctrine.md",
        "--directional", "Shukuba: doctrine — progress: states it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    matches = re.findall(r"^Prompt-Version: .*$", body, flags=re.MULTILINE)
    assert len(matches) == 1
    assert re.match(
        r"^Prompt-Version: cto_create_domain_doctrine@\d+\.\d+\.\d+ [0-9a-f]{40}$",
        matches[0],
    )
    trailer_block = body.strip().split("\n\n")[-1]
    assert trailer_block.splitlines()[-1] == matches[0]
    # Independent facts: a prompt commit that ran no skill carries no skill line.
    assert "Skill-Version:" not in body


def test_end_to_end_both_flags_land_both_lines(tmp_path):
    # The thin-skill-over-fat-prompt shape: both lines, skill then prompt.
    _init_repo(tmp_path)
    _add_skill_fixture(tmp_path, "product-prd", version="4.11.0")
    _add_prompt_fixture(tmp_path, "cpo_create_prd", version="2.5.0")
    (tmp_path / "PRD.md").write_text("# PRD\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cpo: draft the PRD",
        "--body", "Both flags, both lines.",
        "--actor", "cpo",
        "--skill", "product-prd",
        "--prompt", "cpo_create_prd",
        "--add", "PRD.md",
        "--directional", "Finish-line: thing — progress: drafts it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    trailers = _commit_body(tmp_path).strip().split("\n\n")[-1].splitlines()
    assert re.match(r"^Skill-Version: product-prd@\d+\.\d+\.\d+ [0-9a-f]{40}$", trailers[-2])
    assert re.match(r"^Prompt-Version: cpo_create_prd@\d+\.\d+\.\d+ [0-9a-f]{40}$", trailers[-1])


def test_end_to_end_no_prompt_flag_omits_line(tmp_path):
    # A prompt present on disk does not stamp itself — explicit-only.
    _init_repo(tmp_path)
    _add_prompt_fixture(tmp_path, "cto_create_domain_doctrine", version="1.0.0")
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = _main_in_instance(tmp_path, [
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
    assert "Prompt-Version:" not in _commit_body(tmp_path)


def test_end_to_end_prompt_resolves_against_instance_not_repo(tmp_path):
    # The reason the flag takes a name: the commit target is often NOT the
    # instance (an external product), and the prompt source lives only in the
    # instance. The line must resolve from the instance while the commit lands
    # in the product repo.
    instance = tmp_path / "instance"
    product = tmp_path / "product"
    instance.mkdir()
    product.mkdir()
    _init_repo(instance)
    _init_repo(product)
    _add_prompt_fixture(instance, "cto_create_srs", version="3.5.0")
    (product / "SRS.md").write_text("# SRS\n")

    exit_code = _main_in_instance(instance, [
        "--repo", str(product),
        "commit",
        "--subject", "cto: draft the SRS",
        "--body", "Prompt source is in the instance; the commit lands here.",
        "--role", "CTO",
        "--prompt", "cto_create_srs",
        "--add", "SRS.md",
        "--directional", "Finish-line: thing — progress: drafts it",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(product)
    assert re.search(
        r"^Prompt-Version: cto_create_srs@3\.5\.0 [0-9a-f]{40}$", body, flags=re.MULTILINE
    ), body


def test_commit_op_add_stages_unstaged_modification(tmp_path):
    # An unstaged modification the caller never `git add`ed lands in the commit
    # because --add stages it inside the builder.
    _init_repo(tmp_path)
    (tmp_path / "seed.txt").write_text("seed changed\n")  # modified, NOT staged

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cpo: draft the PRD",
        "--actor", "cpo",
        "--add", "seed.txt",
        "--directional", "Shukuba: prd — progress: drafted",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert "M\tseed.txt" in _name_status(tmp_path)
    assert _working_tree_clean(tmp_path)  # nothing left unstaged


def test_commit_op_rm_stages_removal(tmp_path):
    # --rm stages a deletion (and removes the working copy), so the file is gone
    # from the tree in the resulting commit — the open-issues deletion shape.
    _init_repo(tmp_path)
    (tmp_path / "open_issues.md").write_text("open\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "open_issues.md"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add open issues"], check=True
    )

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cpo: close the round clean",
        "--actor", "cpo",
        "--rm", "open_issues.md",
        "--directional", "Shukuba: prd — progress: round closed",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert not (tmp_path / "open_issues.md").exists()
    assert "D\topen_issues.md" in _name_status(tmp_path)


def test_commit_op_rm_and_add_together_is_the_clean_round_commit(tmp_path):
    # The exact product-prd clean-round finishing commit: delete
    # docs/PRD_open_issues.md AND stage the updated docs/PRD.md in ONE builder
    # call. This is what replaces the `cd <repo> && git rm … && git add …`
    # compound that halted the run — both changes land in a single commit.
    _init_repo(tmp_path)
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "PRD.md").write_text("v1\n")
    (docs / "PRD_open_issues.md").write_text("open\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "docs"], check=True)
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "seed prd + open issues"],
        check=True,
    )
    (docs / "PRD.md").write_text("v2\n")  # round's PRD update, unstaged

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cpo: fold owner answers, close round clean",
        "--actor", "cpo",
        "--rm", "docs/PRD_open_issues.md",
        "--add", "docs/PRD.md",
        "--directional", "Shukuba: prd — progress: round closed",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert not (docs / "PRD_open_issues.md").exists()
    names = _name_status(tmp_path)
    assert "D\tdocs/PRD_open_issues.md" in names
    assert "M\tdocs/PRD.md" in names
    assert _working_tree_clean(tmp_path)


def test_commit_op_add_stages_only_named_not_other_dirty_files(tmp_path):
    # "Stage only what you touch": a dirty file the caller did NOT pass to --add
    # must stay OUT of the commit and stay dirty. This is the regression guard
    # against a `git add -A` / --add-all shape that sweeps the whole worktree —
    # the reason --add-all was rejected: staging must be by named path only.
    _init_repo(tmp_path)
    (tmp_path / "named.txt").write_text("named\n")      # will be --add-ed
    (tmp_path / "other.txt").write_text("unrelated\n")  # dirty, NOT named

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cpo: draft the PRD",
        "--actor", "cpo",
        "--add", "named.txt",
        "--directional", "Shukuba: prd — progress: drafted",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    names = _name_status(tmp_path)
    assert "A\tnamed.txt" in names            # the named file landed
    assert "other.txt" not in names           # the un-named file did NOT
    assert not _working_tree_clean(tmp_path)  # other.txt is still dirty


def test_commit_op_rm_failure_bails_without_committing(tmp_path):
    # A staging failure (git rm on a nonexistent path) must return non-zero and
    # make NO commit — a staging failure never yields a partial commit.
    _init_repo(tmp_path)

    def head(path: Path) -> str:
        return subprocess.run(
            ["git", "-C", str(path), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    head_before = head(tmp_path)
    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cpo: close the round clean",
        "--actor", "cpo",
        "--rm", "does_not_exist.md",
        "--directional", "Shukuba: prd — progress: round closed",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert head(tmp_path) == head_before  # no commit landed
