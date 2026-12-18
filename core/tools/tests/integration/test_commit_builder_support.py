"""The helpers that more than one `test_commit_builder_*.py` file shares."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from kensai.entrypoints.commit_builder import body_file, commit_builder
from kensai.adapters.marker_files import DiskMarkerFiles
from kensai.adapters.neutrality_check import VendorNeutralityCheck
from kensai.adapters.referent_tree import DiskReferentTree
from kensai.adapters.terminal import FileDescriptors, StandardStreams
from kensai.domain.commit_builder.branch_observer import GitBranchObserver
from kensai.domain.commit_builder.marker_observer import GitMarkerObserver


BUILDER = (Path(__file__).resolve().parents[2]
           / "kensai/entrypoints/commit_builder/commit_builder.py")

CO_AUTHORED_BY = "Claude Sonnet 5 <noreply@anthropic.com>"


# ── the version resolvers — explicit-only, in the builder's package ─────────
# Provenance is stamped IFF the caller passes an explicit skill name; the retired
# actor-derivation (`ACTOR_SKILL`) is gone. The resolver lives in the package and reaches the
# machine through the ports it is handed, so `build_message` stays pure. Uses the same
# throwaway-repo helpers (_init_repo, defined further down) the execution-half tests already use.

def _add_skill_fixture(path: Path, name: str, version: str | None = "1.8.0") -> None:
    """Create and commit a `.claude/skills/<name>/SKILL.md` fixture inside a
    throwaway repo — the shape `resolve_skill_version` reads. `version=None`
    writes frontmatter with no `version:` line, for the unresolvable case."""
    skill_dir = path / ".claude" / "skills" / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    version_line = f'  version: "{version}"\n' if version is not None else ""
    (skill_dir / "SKILL.md").write_text(
        "---\n"
        f"name: {name}\n"
        "description: fixture skill for resolve_skill_version tests\n"
        "metadata:\n"
        f"{version_line}"
        "---\n\n"
        f"# {name}\n\nFixture only.\n"
    )
    subprocess.run(
        ["git", "-C", str(path), "add", str(skill_dir.relative_to(path))],
        check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["git", "-C", str(path), "commit", "-q", "-m", f"fixture: add {name} skill"],
        check=True, capture_output=True, text=True,
    )


# ── resolve_prompt_version — the same resolver shape, one directory over ───
# A prompt is a FILE (`core/prompts/<name>.md`) where a skill is a directory,
# so only the SHA read differs; the frontmatter reader is already generic and
# is reused as-is. The flag takes a bare NAME, not a path: --repo is often not
# the instance, and there is exactly one core/prompts/ on the machine, so a
# name has one resolution from anywhere.

def _add_prompt_fixture(path: Path, name: str, version: str | None = "1.4.0") -> None:
    """Create and commit a `core/prompts/<name>.md` fixture inside a throwaway
    repo — the shape `resolve_prompt_version` reads. `version=None` writes
    frontmatter with no `version:` line, for the unresolvable case."""
    prompts_dir = path / "core" / "prompts"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    version_line = f'version: "{version}"\n' if version is not None else ""
    (prompts_dir / f"{name}.md").write_text(
        "---\n"
        f"{version_line}"
        "---\n\n"
        f"# {name}\n\nFixture only.\n"
    )
    subprocess.run(
        ["git", "-C", str(path), "add", f"core/prompts/{name}.md"],
        check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["git", "-C", str(path), "commit", "-q", "-m", f"fixture: add {name} prompt"],
        check=True, capture_output=True, text=True,
    )


# ── a prompt that lives inside a skill folder — `<skill>/<prompt>` ─────────
# The slash selects it: the skill resolves through skill_path, the prompt is
# `<skill dir>/prompts/<prompt>.md`. A bare name keeps core/prompts/ exactly.

def _commit_all(path: Path, message: str) -> str:
    subprocess.run(["git", "-C", str(path), "add", "-A"],
                   check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(path), "commit", "-q", "-m", message],
                   check=True, capture_output=True, text=True)
    return subprocess.run(["git", "-C", str(path), "rev-parse", "HEAD"],
                          check=True, capture_output=True, text=True).stdout.strip()


# ── the builder RUNS the git op (execution half, both ops) ──────────────────
# Intent: change_spec §Request/§Structural Goal + tl_instruction §Task 1 —
# "one code path serves both `git commit` and `git merge --no-ff` … and runs
# the git op." The assembly tests above pin the *message*; these pin that the
# builder actually invokes git end-to-end and the constructed commit/merge
# lands with the canonical trailers. This is also the verifiable proof-of-done
# (a real commit constructed *through* the builder), which prose assertion
# alone could not give a downstream reader.

# The builder's real ports, handed to every function under test that reaches git or the disk.
# These tests run real git in their own temporary folders, so the real adapters are their
# subject's collaborators; a unit test of the guard hands it a checked mock instead.
_MARKER_FILES = DiskMarkerFiles()
_READ_TEXT = _MARKER_FILES.read_text


def _real_marker_observer() -> GitMarkerObserver:
    return GitMarkerObserver(git=commit_builder._index_git(), files=_MARKER_FILES)


def _real_collaborators(**replaced) -> dict:
    """Every collaborator `_main` is handed, the real ones, but for those `replaced`."""
    return {
        "index_git": commit_builder._index_git(),
        "referent_tree": DiskReferentTree(),
        "marker_files": _MARKER_FILES,
        "neutrality": VendorNeutralityCheck(),
        "source_files": commit_builder._source_files(),
        "read_body_file": body_file.read_body_file,
        "marker_observer": _real_marker_observer(),
        "branch_observer": GitBranchObserver(commit_builder._index_git()),
        "instance_root": commit_builder.instance_repo_root,
        "remove_file": os.remove,
        "program": commit_builder._own_program(),
        "terminal": StandardStreams(stdout=sys.stdout, stderr=sys.stderr),
        "git_terminal": FileDescriptors(write=os.write),
        **replaced,
    }


def _main_in_instance(instance: Path, argv: list[str], **replaced) -> int:
    """The builder run with provenance resolved against `instance`, never the real instance."""
    return commit_builder._main(
        argv, **_real_collaborators(instance_root=lambda: instance, **replaced)
    )


def _init_repo(path: Path) -> str:
    """Init a throwaway git repo with a first commit; return its branch name."""
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    git("init", "-q")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.com")
    git("config", "commit.gpgsign", "false")
    (path / "seed.txt").write_text("seed\n")
    # An instance's identity: what makes the tree's `core/`, `.claude/`,
    # `skills/` and `system/` kensaiapp's own artifacts (`is_kensaiapp_path`).
    (path / "kensaiapp.md").write_text("# throwaway instance\n")
    git("add", "seed.txt", "kensaiapp.md")
    git("commit", "-q", "-m", "seed")
    return git("rev-parse", "--abbrev-ref", "HEAD")


def _commit_body(path: Path, ref: str = "HEAD") -> str:
    return subprocess.run(
        ["git", "-C", str(path), "log", "-1", "--format=%B", ref],
        capture_output=True, text=True, check=True,
    ).stdout


def _feature_repo_with_versioned_file(tmp_path: Path, version: str = "1.0.0") -> Path:
    _init_repo(tmp_path)
    subprocess.run(
        ["git", "-C", str(tmp_path), "branch", "-M", "main"], check=True
    )
    target = tmp_path / "core/versioned.py"
    target.parent.mkdir(exist_ok=True)
    target.write_text(f'__version__ = "{version}"\n', encoding="utf-8")
    subprocess.run(
        ["git", "-C", str(tmp_path), "add", "core/versioned.py"], check=True
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "commit", "-q", "-m", "add versioned file"],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(tmp_path), "checkout", "-q", "-b", "feature"],
        check=True,
    )
    return target


def _product_commit(repo: Path, *paths: str) -> int:
    return commit_builder.main([
        "--repo", str(repo),
        "commit",
        "--subject", "product: change the artifact",
        "--role", "Product",
        "--directional", "Michi: none — exercise the branch marker gate",
        "--surface", "Codex",
        "--add", *paths,
    ])


# ── --rm / --add: staging inside the builder, via `git -C` ──────────────────
# The builder stages the commit itself so a caller emits ONE allow-listed
# `python3 commit_builder.py` call — never a `cd <repo> && git rm && git add`
# compound. That compound tripped the harness's "cd-then-git can run untrusted
# hooks" guard and halted an autonomous product-prd run mid-commit (the exact
# regression these tests pin against). All staging is `git -C <repo> …`, which
# does not trip the guard.

def _name_status(path: Path, ref: str = "HEAD") -> str:
    """The name-status of a single commit — `D\\tpath`, `M\\tpath`, `A\\tpath`."""
    return subprocess.run(
        ["git", "-C", str(path), "show", "--name-status", "--format=", ref],
        capture_output=True, text=True, check=True,
    ).stdout


def _working_tree_clean(path: Path) -> bool:
    return subprocess.run(
        ["git", "-C", str(path), "status", "--porcelain"],
        capture_output=True, text=True, check=True,
    ).stdout.strip() == ""


# ── the staged-set guard: the builder commits only what its caller declared ─
# Before this task, `run_git_commit` ran a plain, unscoped `git commit` —
# every entry sitting in the index at commit time landed, including a path a
# concurrent session staged moments earlier in the same worktree (the
# recorded incident, `docs/proposals/commit-builder-index-scope/rationale.md`
# § The observed incidents). The guard below closes the pre-staged class:
# every staged path must be covered by --add ∪ --rm ∪ --staged, or the
# commit refuses, commits nothing, and names the uncovered path(s).
# `--take-index` is the owner-decided escape hatch for interactive
# hand-staging (rationale.md § Owner decisions, 1) — it accepts the whole
# index as-is and skips the check entirely, for that one call.

def _git_raw(path: Path, *args: str) -> str:
    """Run a raw git op directly against the repo — used to simulate content
    staged OUTSIDE the builder: a concurrent session's `git add` (the
    incident shape), or a `git mv` the caller is about to declare via
    --staged (the sanctioned pre-stage pattern)."""
    return subprocess.run(
        ["git", "-C", str(path), *args],
        capture_output=True, text=True, check=True,
    ).stdout


def _tracked_paths(path: Path, ref: str = "HEAD") -> set[str]:
    """The full set of paths tracked in `ref`'s tree — used to prove a
    rename actually landed (old path gone, new path present) without
    depending on git's rename-detection heuristic in `--name-status`.

    `-z` for the same reason `Git.staged_paths` needs it: git's default
    output is for display, so it C-quotes any non-ASCII name (and a plain
    `.split()` would additionally break a path containing a space). NUL
    separation gives the raw paths these assertions compare against."""
    return set(
        subprocess.run(
            ["git", "-C", str(path), "ls-tree", "-r", "--name-only", "-z", ref],
            capture_output=True, text=True, check=True,
        ).stdout.split("\0")
    ) - {""}


# ── `--bump`: the version lands INSIDE the merge commit ─────────────────────
# `versioning.md` § *Bump semantics* moved the bump off the branch:
# a branch never edits a `version:` line, and the commit that *lands* the edit
# on main sets the number. For branch work that commit is the merge — and it
# has to be the merge itself, because `tobiishi-seal/SKILL.md:50` requires that
# "Nothing commits to `main` after the merge" (first-parent history stays at 2
# commits per change). So the builder merges with `--no-commit`, bumps, and
# commits — one merge commit carrying both the branch and the bump.

def _versioned(path: Path, version: str, body: str = "body\n") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'---\nversion: "{version}"\n---\n\n{body}')


# ── the resume applies each bump exactly once, and merges what it names ─────
# `2026-08-21_a-conflicted-merge-ends-somewhere-stated` § Guardrail: "Do not
# weaken the `--bump` contract to dodge the problem. Dropping the bump on a
# conflict, or making it idempotent, is the deviation `versioning.md` says a
# merge must surface rather than absorb." Idempotence being off the table is
# what makes bump-once a *control-flow* obligation: `apply_bumps` reads the
# version currently in the file and writes one level up, so every extra time
# it runs moves the marker another level. A resume is a second run of the
# same command by construction — so the invariant these tests pin is that a
# bump exists on disk only inside a merge commit that landed. A resume that
# does not land must leave the marker exactly where it found it, or the next
# re-run bumps from the moved value and the marker ends two levels up, which
# is the silent wrong number § What it is calls "the exposure".
#
# And § Reached when 2 — "a caller following the tool's own output lands a
# merge commit carrying the correct trailers **and** the bump" — is a claim
# about a *correct* record. `merge_in_progress` keys on repository state
# alone, so it says nothing about whether the merge in progress is the one
# this invocation names; a merge commit whose subject names one branch while
# its second parent is another is not the correct trailers, and no hook can
# catch it because the format is valid.

def _merge_probe_repo(tmp_path, extra_branch: bool = False) -> tuple[str, callable]:
    """A repo whose `feature` (and optionally `other`) branch conflicts with
    the checked-out branch on `registry.md`, plus a clean versioned
    `doctrine.md` for the `--bump` to land in."""
    main_branch = _init_repo(tmp_path)

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=check,
        )

    _versioned(tmp_path / "core/doctrine.md", "1.42.0")
    (tmp_path / "core/registry.md").write_text("base row\n")
    git("add", "core/doctrine.md", "core/registry.md")
    git("commit", "-q", "-m", "seed the doctrine + registry files")

    git("checkout", "-q", "-b", "feature")
    (tmp_path / "core/registry.md").write_text("feature's row\n")
    git("commit", "-qam", "feature: add a row")
    git("checkout", "-q", main_branch)
    if extra_branch:
        git("checkout", "-q", "-b", "other")
        (tmp_path / "core/registry.md").write_text("other's row\n")
        git("commit", "-qam", "other: add a row")
        git("checkout", "-q", main_branch)
    (tmp_path / "core/registry.md").write_text("main's row\n")
    git("commit", "-qam", "main: add a different row to the same spot")
    return main_branch, git


def _merge_argv(tmp_path, main_branch: str, branch: str = "feature") -> list[str]:
    return [
        "--repo", str(tmp_path),
        "merge",
        "--branch", branch,
        "--target-branch", main_branch,
        "--description", "bring in the row",
        "--branch-commits", f"{branch}: add a row",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--bump", "core/doctrine.md=minor",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ]


def _write_michi(system_dir: Path, slugs: list[str]) -> None:
    system_dir.mkdir(parents=True, exist_ok=True)
    body = "# 道 Michi\n\n"
    for i, slug in enumerate(slugs, start=1):
        body += f"## Way {i} — a Way  (slug: `{slug}`)\n\n"
    (system_dir / "michi.md").write_text(body)


def _write_finish_line(projects_root: Path, name: str) -> None:
    project_dir = projects_root / name
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / "finish_line.md").write_text(f"# Finish line — {name}\n")


# ── `_resolve_shukuba` (`core/tools/kensai/domain/commit_builder/directional_check.py`) —
#    the referent that legitimately sits in three
#    different folders (root/trail/parked) under any project, written two
#    different ways (bare slug or the full <date>_<slug> stem). Never
#    searches system/shukuba/, the instance router. ─────────────────────────

def _write_station(
    shukuba_dir: Path, stem: str, lifecycle: str | None = None
) -> None:
    """Write a station `.md` file at `shukuba_dir` (root) or one of its
    lifecycle subfolders (`trail`, `parked`)."""
    target_dir = shukuba_dir if lifecycle is None else shukuba_dir / lifecycle
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / f"{stem}.md").write_text(f"# station — {stem}\n")


# ── `commit_directional_refusal` (`core/tools/kensai/domain/commit_builder/directional_check.py`) —
#    the parser and the three resolvers composed into
#    the builder's house refusal shape: a message to print, or None to
#    proceed. Refuses on MISSING, and on a Shukuba:/Finish-line: line with a
#    reading where its station or project belongs; RESOLVES, UNCHECKABLE and
#    an unparseable directional all proceed. ─────────────────────────────────

_REFUSAL_PREFIX = "commit_builder: refusing to commit —"


# ── --bump reaches every marker form, not frontmatter alone ─────────────────
# `2026-08-28_a-rule-with-no-surface-for-43-files` / station
# `the-merge-can-move-every-marker`. `versioning.md` binds every versioned
# artifact to the same rule — "A branch never edits a version marker" (:100-104)
# — and says the digits are "one set whatever the marker's form" (:130-131).
# The tool reached one form of four, so the rule reached no executable in the
# instance: 23 Python files carrying `__version__`, 22 carrying a `# Version:`
# header comment, and 4 workflows carrying `// Version:`.
#
# THE SHELL FORM IS A CHANGELOG STACK, AND THAT IS WHY IT PREPENDS. Measured on
# `ce4ecb63`: 19 of the 22 header-comment files carry two or more `# Version:`
# lines, newest-first (`core/launchers/tests/e2e/test_cold_read.py:199-201`
# states the convention), and 20 of 22 topmost lines carry an `— description`
# naming what THAT version changed. Rewriting the digits in place would relabel
# an old note with a new number in 20 files, unreviewed, at merge time. So a
# shell bump prepends a new entry above the current one and leaves the stack
# below it untouched — which is what `cd669155` did by hand. Python and
# workflow markers are one bare line each and rewrite in place.

def _python_module(path: Path, version: str, preamble: str = "") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'"""A module."""\n{preamble}\n__version__ = "{version}"\n\n'
        "def f():\n    return 1\n"
    )


def _shell_script(path: Path, entries: list[tuple[str, str]]) -> None:
    """A shell file with its `# Version:` stack, newest-first."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["#!/usr/bin/env bash", "#", "# thing.sh — a thing.", "#"]
    lines += [f"# Version: {v} — {d}" for v, d in entries]
    lines += ["", 'echo "hi"']
    path.write_text("\n".join(lines) + "\n")


def _merge_with_bump(tmp_path, main_branch, spec, description="bring it in"):
    """Merge `feature` into the checked-out branch with one --bump spec."""
    return commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", main_branch,
        "--description", description,
        "--branch-commits", "feature: the edit",
        "--actor", "pm",
        "--merge-context", "manual",
        "--user-invisible", "fixture only, no changelog entry",
        "--bump", spec,
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])


def _branch_with_edit(tmp_path, filename: str, edit) -> str:
    """Seed `filename`, branch, apply `edit` on the branch, return to the
    target branch. The branch never touches the marker — that is the rule."""
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=True,
        ).stdout.strip()

    main_branch = _init_repo(tmp_path)
    git("add", filename)
    git("commit", "-q", "-m", f"seed {filename}")
    git("checkout", "-q", "-b", "feature")
    edit()
    git("commit", "-qam", "feature: the edit, marker untouched")
    git("checkout", "-q", main_branch)
    return main_branch


def _plugin_manifest(path: Path, version: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "{\n"
        '  "name": "sample-mod",\n'
        f'  "version": "{version}",\n'
        '  "description": "an invented mod"\n'
        "}\n"
    )


# ── Task 2 — `markers --base <ref>`: name what moved, exit non-zero ─────────
# station `2026-09-08_the-builder-answers-what-a-branch-moved`, Reached-when
# 1, 2 and 5: a file's marker being edited is what counts — gained, lost, or
# a changed semver — never merely the file changing; the exit code is the
# load-bearing half, since a gate reads it rather than parsing text.

def _base_sha(repo: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


def _stage(repo: Path, *paths: str) -> None:
    subprocess.run(["git", "-C", str(repo), "add", *paths], check=True)


# ── the `advance` op — a branch takes a named ref's advance ─────────────────
# CP-115..CP-125 (change_spec.md). A branch-authorized `--no-ff` merge of a
# named ref's commit into the checked-out branch, via `commit_builder.py
# advance --from <ref>`.

def _advance_repo(tmp_path: Path) -> tuple[str, callable]:
    """`main_branch` at one commit, `feature` checked out with no commits of its own —
    the base fixture most advance tests build on."""
    main_branch = _init_repo(tmp_path)

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["git", "-C", str(tmp_path), *args],
            capture_output=True, text=True, check=check,
        )

    git("checkout", "-q", "-b", "feature")
    return main_branch, git


def _advance_argv(tmp_path: Path, from_ref: str, actor: str = "developer") -> list[str]:
    return [
        "--repo", str(tmp_path),
        "advance",
        "--from", from_ref,
        "--actor", actor,
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ]


# ── a verified verbatim copy keeps its version (--copied-from) ─────────────

_COPY_BYTES = '__version__ = "2.3.0"\nVALUE = 1\n'


def _copy_source_repo(tmp_path: Path, files: dict[str, str]) -> tuple[Path, str]:
    """A second throwaway repository holding `files`; returns it and its commit sha."""
    source = tmp_path / "source"
    source.mkdir()
    _init_repo(source)
    for relative, text in files.items():
        (source / relative).parent.mkdir(parents=True, exist_ok=True)
        (source / relative).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(source), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(source), "commit", "-q", "-m", "source files"], check=True)
    return source, _base_sha(source)


def _add_to_branch(repo: Path, relative: str, text: str) -> None:
    (repo / relative).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", relative], check=True)


_COPY_CONFIG_KEY = "branch.feature.kensaiappCopySource"


# ── whose markers these are — kensaiapp's, never a product's ────────────────
# `versioning.md` § Whose artifacts. 2026-10-19: a product's change unit was
# refused the fix its task asked for — setting two `__version__` strings to the
# distribution's own — and every seal before it had bumped those lines as if
# they were kensaiapp markers. The guard, `--bump` and `markers --base` judge
# kensaiapp's four layers of an instance only.

def _scope_repo(tmp_path: Path, files: dict[str, str], instance: bool) -> None:
    """A repo on `main` holding `files` — an instance, or with `kensaiapp.md`
    removed a product repository — then checked out on `feature`."""
    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(tmp_path), *args], check=True,
                       capture_output=True)

    _init_repo(tmp_path)  # seeds `kensaiapp.md`: every throwaway repo starts as an instance
    git("branch", "-M", "main")
    if not instance:
        git("rm", "-q", "kensaiapp.md")
    for relative, text in files.items():
        (tmp_path / relative).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / relative).write_text(text, encoding="utf-8")
    git("add", *files)
    git("commit", "-q", "-m", "seed the scope fixture")
    git("checkout", "-q", "-b", "feature")


# ── --body-file: a body that belongs to the run that wrote it ───────────────
# `commit` reads its body from a file the run made, and removes that file once the commit lands.
# Every refusal, a failed staging and a rejected commit leave it where it was.

def _git_out(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=True
    ).stdout


def _head(repo: Path) -> str:
    return _git_out(repo, "rev-parse", "HEAD").strip()


def _commit_argv(repo: Path, *extra: str, subject: str = "developer: work",
                 directional: str = "Michi: none — exercise the body file") -> list[str]:
    return [
        "--repo", str(repo),
        "commit",
        "--subject", subject,
        "--actor", "developer",
        "--directional", directional,
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
        *extra,
    ]


def _new_file(repo: Path, name: str = "work.txt") -> str:
    (repo / name).write_text("work\n")
    return name


def _marker_refusal_repo(tmp_path: Path) -> Path:
    _scope_repo(tmp_path, {"core/tools/x.py": '__version__ = "1.0.0"\n'}, instance=True)
    (tmp_path / "core/tools/x.py").write_text('__version__ = "1.1.0"\n')
    return tmp_path


# ── a merge to `main` declares its changelog line ───────────────────────────
# Each test builds real disposable repositories and runs `merge` through the CLI entry point
# (`commit_builder.main`). A refusal is judged by the target tip, the index, every working-tree
# byte and MERGE_HEAD; a landing by the two ordered parents of `main`'s head. A positive scenario
# the previous builder already accepts carries an independent refusing control, so the test is red
# on that builder too.

_CL_REFUSAL_PREFIX = "commit_builder: refusing to merge"
_CL_BASE = "# Changelog\n\n## [Unreleased]\n\n## [0.4.0]\n\n- old entry\n"
_CL_WITH_ENTRY = "# Changelog\n\n## [Unreleased]\n\n- new entry\n\n## [0.4.0]\n\n- old entry\n"


def _cl_git(repo: Path, *args: str, check: bool = True) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, text=True, check=check,
    ).stdout.strip()


def _cl_apply(repo: Path, edits) -> None:
    for edit in edits:
        if edit[0] == "w":
            target = repo / edit[1]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(edit[2])
        elif edit[0] == "rm":
            (repo / edit[1]).unlink()
        elif edit[0] == "mv":
            (repo / edit[2]).parent.mkdir(parents=True, exist_ok=True)
            (repo / edit[1]).rename(repo / edit[2])
    _cl_git(repo, "add", "-A")


def _cl_repo(tmp_path: Path, name: str, *, base=(), branch=(), on_main=()) -> Path:
    """A repo whose `main` holds `base` and whose `feature` carries `branch` as one commit."""
    repo = tmp_path / name
    repo.mkdir()
    _cl_git(repo, "init", "-q", "-b", "main")
    _cl_git(repo, "config", "user.name", "Test")
    _cl_git(repo, "config", "user.email", "test@example.com")
    _cl_git(repo, "config", "commit.gpgsign", "false")
    (repo / "seed.txt").write_text("seed\n")
    (repo / "kensaiapp.md").write_text("# throwaway instance\n")
    _cl_apply(repo, [("w", path, text) for path, text in base])
    _cl_git(repo, "add", "-A")
    _cl_git(repo, "commit", "-q", "-m", "seed")
    _cl_git(repo, "checkout", "-q", "-b", "feature")
    _cl_apply(repo, branch)
    _cl_git(repo, "commit", "-q", "--allow-empty", "-m", "feature: edit")
    _cl_git(repo, "checkout", "-q", "main")
    if on_main:
        _cl_apply(repo, on_main)
        _cl_git(repo, "commit", "-q", "-m", "main: edit")
    return repo


def _cl_state(repo: Path) -> tuple:
    """Everything a refused merge must leave alone: the tip, the index, every worktree byte."""
    tree = {}
    for path in sorted(repo.rglob("*")):
        relative = path.relative_to(repo)
        if ".git" in relative.parts or not path.is_file():
            continue
        tree[str(relative)] = path.read_bytes()
    return (
        _cl_git(repo, "rev-parse", "refs/heads/main"),
        _cl_git(repo, "ls-files", "-s"),
        (repo / ".git" / "index").read_bytes(),
        tree,
        (repo / ".git" / "MERGE_HEAD").exists(),
    )


def _cl_argv(repo: Path, *extra: str, branch="feature", target="main", check=False,
             commits=("feature: edit",), actor=("--actor", "pm")) -> list[str]:
    argv = ["--repo", str(repo), "merge"]
    if check:
        argv.append("--check-only")
    argv += [
        "--branch", branch, "--target-branch", target, "--description", "bring it in",
        *actor, "--merge-context", "manual", "--surface", "Claude Code",
    ]
    for commit in commits:
        argv += ["--branch-commits", commit]
    return argv + list(extra)


def _cl_run(repo: Path, capsys, *extra: str, **options) -> tuple[int, str, str]:
    expected_parents = [
        _cl_git(repo, "rev-parse", "HEAD"),
        _cl_git(repo, "rev-parse", options.get("branch", "feature")),
    ]
    capsys.readouterr()
    try:
        code = commit_builder.main(_cl_argv(repo, *extra, **options))
    except SystemExit as refusal:  # argparse rejecting an option is a verdict, not a crash
        code = refusal.code
    captured = capsys.readouterr()
    if code == 0 and not options.get("check", False):
        parents = _cl_git(repo, "rev-list", "--parents", "-n", "1", "HEAD").split()[1:]
        assert parents == expected_parents
    return code, captured.out, captured.err


def _cl_assert_landed(repo: Path, branch: str = "feature", into: str = "main") -> None:
    parents = _cl_git(repo, "rev-list", "--parents", "-n", "1", into).split()[1:]
    assert len(parents) == 2
    assert parents[1] == _cl_git(repo, "rev-parse", branch)


_CL_CONTROL_BRANCH = (("w", "a.txt", "a\n"),)


# ── commit --only: the declared paths and nothing else ───────────────────────

def _staged_set(repo: Path) -> set[str]:
    return set(_git_raw(repo, "diff", "--cached", "--name-only").split())


def _only_argv(repo: Path, *extra: str) -> list[str]:
    return _commit_argv(repo, "--only", *extra)
