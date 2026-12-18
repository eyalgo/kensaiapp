"""Tests of `commit_builder.py` through the command: `--copied-from`, a product's own version
marker, and `--body-file`. The guard's cases over a copy are in `test_branch_marker_guard.py`.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    CO_AUTHORED_BY,
    _COPY_BYTES,
    _COPY_CONFIG_KEY,
    _base_sha,
    _commit_argv,
    _commit_body,
    _copy_source_repo,
    _feature_repo_with_versioned_file,
    _git_out,
    _head,
    _init_repo,
    _marker_refusal_repo,
    _new_file,
    _real_collaborators,
    _scope_repo,
    _stage,
)


def _copy_commit(repo: Path, paths: list[str], *declared: tuple[str, str]) -> int:
    flags = [part for pair in declared for part in ("--copied-from", *pair)]
    return commit_builder.main([
        "--repo", str(repo),
        "commit",
        "--subject", "product: copy a file",
        "--role", "Product",
        "--directional", "Michi: none — exercise the copy declaration",
        "--surface", "Codex",
        "--add", *paths,
        *flags,
    ])


def _recorded_sources(repo: Path, key: str = _COPY_CONFIG_KEY) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(repo), "config", "--get-all", key], capture_output=True, text=True
    )
    return result.stdout.splitlines()


def _copy_fixture(tmp_path: Path) -> tuple[Path, Path, str]:
    """A feature-branch repository, a source repository holding the file, and the source sha."""
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, sha = _copy_source_repo(tmp_path, {"lib/run_usage.py": _COPY_BYTES})
    (receiving / "core/run_usage.py").write_text(_COPY_BYTES, encoding="utf-8")
    return receiving, source, sha


def _staged_names(repo: Path) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "diff", "--cached", "--name-only"],
        capture_output=True, text=True, check=True,
    ).stdout


def _unusable_folder(tmp_path: Path, kind: str) -> Path:
    """A folder git cannot use as a repository: in none, not there, or a plain file."""
    if kind == "not-there":
        return tmp_path / "not-there"
    if kind == "a-file":
        file = tmp_path / "a-file"
        file.write_text("not a folder\n", encoding="utf-8")
        return file
    folder = tmp_path / "in-no-repository"
    folder.mkdir()
    return folder


def test_commit_with_copied_from_lands_a_verified_copy(tmp_path):
    receiving, source, sha = _copy_fixture(tmp_path)

    exit_code = _copy_commit(receiving, ["core/run_usage.py"], (str(source), sha))

    assert exit_code == 0
    shown = subprocess.run(
        ["git", "-C", str(receiving), "show", "HEAD:core/run_usage.py"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert shown == _COPY_BYTES


def test_a_later_commit_on_the_branch_needs_no_redeclaration(tmp_path):
    receiving, source, sha = _copy_fixture(tmp_path)
    assert _copy_commit(receiving, ["core/run_usage.py"], (str(source), sha)) == 0
    (receiving / "other.py").write_text("print('later work')\n", encoding="utf-8")

    assert _copy_commit(receiving, ["other.py"]) == 0


def test_a_later_edit_to_the_copy_is_refused(tmp_path, capsys):
    receiving, source, sha = _copy_fixture(tmp_path)
    assert _copy_commit(receiving, ["core/run_usage.py"], (str(source), sha)) == 0
    (receiving / "core/run_usage.py").write_text(
        _COPY_BYTES.replace("VALUE = 1", "VALUE = 2"), encoding="utf-8"
    )

    exit_code = _copy_commit(receiving, ["core/run_usage.py"])

    assert exit_code == 1
    assert "core/run_usage.py" in capsys.readouterr().err


def test_an_unresolvable_copy_source_is_refused_before_staging(tmp_path, capsys):
    receiving, source, sha = _copy_fixture(tmp_path)
    head_before = _base_sha(receiving)

    for repo_arg, revision, reason in (
        (str(source), "0" * 40, "names no commit in"),
        (str(tmp_path / "not-a-repo"), sha, "is not a git repository"),
    ):
        exit_code = _copy_commit(receiving, ["core/run_usage.py"], (repo_arg, revision))

        assert exit_code == 1
        error = capsys.readouterr().err
        assert f"--copied-from '{repo_arg}' '{revision}' does not resolve" in error
        assert reason in error
        assert _staged_names(receiving) == ""
        assert _base_sha(receiving) == head_before
        assert _recorded_sources(receiving) == []


@pytest.mark.parametrize(
    "kind",
    ["unknown", "empty", "leading-dash", "tree", "file-content"],
)
def test_a_copy_source_revision_that_names_no_commit_is_refused_by_name(tmp_path, capsys, kind):
    receiving, source, sha = _copy_fixture(tmp_path)
    head_before = _base_sha(receiving)
    revision = {
        "unknown": "no-such-revision",
        "empty": "",
        "leading-dash": "-" + sha,
        "tree": "HEAD^{tree}",
        "file-content": "HEAD:lib/run_usage.py",
    }[kind]

    exit_code = _copy_commit(receiving, ["core/run_usage.py"], (str(source), revision))

    assert exit_code == 1
    assert f"names no commit in '{source}'" in capsys.readouterr().err
    assert _staged_names(receiving) == ""
    assert _base_sha(receiving) == head_before
    assert _recorded_sources(receiving) == []


def test_an_annotated_tag_as_the_copy_source_resolves_to_its_commit(tmp_path):
    receiving, source, sha = _copy_fixture(tmp_path)
    subprocess.run(["git", "-C", str(source), "tag", "-a", "-m", "release", "v1", sha], check=True)

    exit_code = _copy_commit(receiving, ["core/run_usage.py"], (str(source), "v1"))

    assert exit_code == 0
    assert _recorded_sources(receiving) == [f"{sha} {source}"]


@pytest.mark.parametrize("kind", ["in-no-repository", "not-there", "a-file"])
def test_a_copy_source_folder_git_cannot_use_is_refused_as_not_a_repository(
    tmp_path, capsys, kind
):
    receiving, _source, sha = _copy_fixture(tmp_path)
    unusable = _unusable_folder(tmp_path, kind)

    exit_code = _copy_commit(receiving, ["core/run_usage.py"], (str(unusable), sha))

    captured = capsys.readouterr().err
    assert exit_code == 1
    assert f"'{unusable}' is not a git repository" in captured
    assert "Traceback" not in captured
    assert _staged_names(receiving) == ""


@pytest.mark.parametrize("kind", ["in-no-repository", "not-there", "a-file"])
def test_a_repo_folder_git_cannot_use_with_copied_from_is_refused_as_a_detached_head(
    tmp_path, capsys, kind
):
    _receiving, source, sha = _copy_fixture(tmp_path)
    unusable = _unusable_folder(tmp_path, kind)

    exit_code = _copy_commit(unusable, ["core/run_usage.py"], (str(source), sha))

    captured = capsys.readouterr().err
    assert exit_code == 1
    assert "needs a branch, and HEAD is detached" in captured
    assert "Traceback" not in captured


def test_a_declaration_git_refuses_to_record_ends_the_call_with_git_reason(tmp_path):
    """The command is run as a process: a record git refuses is not caught in `main`, and the exit
    code 1 and git's own reason on standard error are what the process ends with."""
    receiving, source, sha = _copy_fixture(tmp_path)
    head_before = _base_sha(receiving)
    (receiving / ".git" / "config.lock").write_text("", encoding="utf-8")

    result = subprocess.run(
        [
            sys.executable, commit_builder.__file__, "--repo", str(receiving), "commit",
            "--subject", "product: copy a file", "--role", "Product",
            "--directional", "Michi: none — exercise the copy declaration",
            "--surface", "Codex", "--add", "core/run_usage.py",
            "--copied-from", str(source), sha,
        ],
        capture_output=True, text=True,
    )

    assert result.returncode == 1
    assert "could not lock config file" in result.stderr
    assert _base_sha(receiving) == head_before
    assert _staged_names(receiving) == ""


def test_a_declaration_on_main_is_refused(tmp_path, capsys):
    receiving, source, sha = _copy_fixture(tmp_path)
    subprocess.run(["git", "-C", str(receiving), "checkout", "-q", "main"], check=True)
    head_before = _base_sha(receiving)

    exit_code = _copy_commit(receiving, ["core/run_usage.py"], (str(source), sha))

    assert exit_code == 1
    assert "--copied-from is declared on main" in capsys.readouterr().err
    assert _staged_names(receiving) == ""
    assert _base_sha(receiving) == head_before
    assert _recorded_sources(receiving, "branch.main.kensaiappCopySource") == []


def test_a_declaration_on_a_detached_head_is_refused(tmp_path, capsys):
    receiving, source, sha = _copy_fixture(tmp_path)
    subprocess.run(["git", "-C", str(receiving), "checkout", "-q", "--detach"], check=True)

    exit_code = _copy_commit(receiving, ["core/run_usage.py"], (str(source), sha))

    assert exit_code == 1
    assert "HEAD is detached" in capsys.readouterr().err
    assert _staged_names(receiving) == ""
    assert _recorded_sources(receiving) == []


def test_a_repeated_declaration_is_recorded_once(tmp_path):
    receiving, source, sha = _copy_fixture(tmp_path)
    assert _copy_commit(receiving, ["core/run_usage.py"], (str(source), sha)) == 0
    (receiving / "other.py").write_text("print('later work')\n", encoding="utf-8")

    assert _copy_commit(receiving, ["other.py"], (str(source), sha)) == 0

    assert _recorded_sources(receiving) == [f"{sha} {source}"]


def test_the_declared_revision_is_fixed_at_the_commit_it_named(tmp_path):
    receiving, source, sha = _copy_fixture(tmp_path)
    source_branch = subprocess.run(
        ["git", "-C", str(source), "branch", "--show-current"],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    assert _copy_commit(receiving, ["core/run_usage.py"], (str(source), source_branch)) == 0
    (source / "lib" / "run_usage.py").write_text("changed at the tip\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(source), "commit", "-qam", "tip moves"], check=True)
    (receiving / "other.py").write_text("print('later work')\n", encoding="utf-8")

    assert _copy_commit(receiving, ["other.py"]) == 0
    assert _recorded_sources(receiving) == [f"{sha} {source}"]


def test_deleting_the_branch_drops_its_declaration(tmp_path):
    receiving, source, sha = _copy_fixture(tmp_path)
    assert _copy_commit(receiving, ["core/run_usage.py"], (str(source), sha)) == 0
    assert _recorded_sources(receiving) != []
    subprocess.run(["git", "-C", str(receiving), "checkout", "-q", "main"], check=True)
    subprocess.run(["git", "-C", str(receiving), "branch", "-D", "feature"], check=True)

    assert _recorded_sources(receiving) == []


# ── code integrity: the intent's cases the first pass left untested ────────


def test_a_later_commit_is_judged_by_the_copy_it_carries_not_an_unstaged_edit(tmp_path):
    """A later commit that does not carry an edit to the copy still lands (CP-565): the copy's
    committed bytes are the verified ones."""
    receiving, source, sha = _copy_fixture(tmp_path)
    assert _copy_commit(receiving, ["core/run_usage.py"], (str(source), sha)) == 0
    (receiving / "core/run_usage.py").write_text(
        _COPY_BYTES.replace("VALUE = 1", "VALUE = 2"), encoding="utf-8"
    )
    (receiving / "other.py").write_text("print('later work')\n", encoding="utf-8")

    assert _copy_commit(receiving, ["other.py"]) == 0


def test_one_unresolvable_pair_records_none_of_the_declared_pairs(tmp_path, capsys):
    receiving, source, sha = _copy_fixture(tmp_path)
    head_before = _base_sha(receiving)

    exit_code = _copy_commit(
        receiving, ["core/run_usage.py"], (str(source), sha), (str(source), "0" * 40)
    )

    assert exit_code == 1
    assert f"--copied-from '{source}' '{'0' * 40}' does not resolve" in capsys.readouterr().err
    assert _recorded_sources(receiving) == []
    assert _staged_names(receiving) == ""
    assert _base_sha(receiving) == head_before


def test_the_flag_repeated_on_one_commit_records_each_source(tmp_path):
    receiving, source, sha = _copy_fixture(tmp_path)
    (tmp_path / "second").mkdir()
    other, other_sha = _copy_source_repo(tmp_path / "second", {"unrelated.txt": "x\n"})

    exit_code = _copy_commit(
        receiving, ["core/run_usage.py"], (str(other), other_sha), (str(source), sha)
    )

    assert exit_code == 0
    assert _recorded_sources(receiving) == [f"{other_sha} {other}", f"{sha} {source}"]


def _scope_commit(repo: Path, *paths: str) -> int:
    return commit_builder.main([
        "--repo", str(repo),
        "commit",
        "--subject", "developer: set the version",
        "--role", "Product",
        "--directional", "Michi: none — exercise whose markers these are",
        "--surface", "Codex",
        "--add", *paths,
    ])


def test_a_product_repo_branch_may_set_its_own_version(tmp_path):
    """The recorded case: a product's task sets `__version__` 1.6.0 -> 0.1.0."""
    _scope_repo(tmp_path, {"app/stream.py": '__version__ = "1.6.0"\n'}, instance=False)
    (tmp_path / "app/stream.py").write_text('__version__ = "0.1.0"\n')

    assert _scope_commit(tmp_path, "app/stream.py") == 0


def test_a_product_repo_with_a_core_folder_is_still_a_product(tmp_path):
    _scope_repo(tmp_path, {"core/__init__.py": '__version__ = "2.0.0"\n'}, instance=False)
    (tmp_path / "core/__init__.py").write_text('__version__ = "2.1.0"\n')

    assert _scope_commit(tmp_path, "core/__init__.py") == 0


def test_an_internal_product_under_products_may_set_its_own_version(tmp_path):
    _scope_repo(
        tmp_path, {"products/app/app/__init__.py": '__version__ = "1.0.0"\n'}, instance=True
    )
    (tmp_path / "products/app/app/__init__.py").write_text('__version__ = "3.0.0"\n')

    assert _scope_commit(tmp_path, "products/app/app/__init__.py") == 0


def test_an_instance_layer_marker_is_still_refused_beside_a_product_edit(tmp_path, capsys):
    _scope_repo(tmp_path, {
        "core/tools/tool.py": '__version__ = "1.0.0"\n',
        "products/app/app/__init__.py": '__version__ = "1.0.0"\n',
    }, instance=True)
    (tmp_path / "core/tools/tool.py").write_text('__version__ = "1.1.0"\n')
    (tmp_path / "products/app/app/__init__.py").write_text('__version__ = "0.1.0"\n')

    exit_code = _scope_commit(tmp_path, "core/tools/tool.py", "products/app/app/__init__.py")

    assert exit_code == 1
    error = capsys.readouterr().err
    assert "core/tools/tool.py: 1.0.0 -> 1.1.0" in error
    assert "products/app" not in error


def test_merge_refuses_a_bump_on_a_product_path(tmp_path, capsys):
    _scope_repo(tmp_path, {"app/__init__.py": '__version__ = "1.6.0"\n'}, instance=False)
    (tmp_path / "app/__init__.py").write_text('"""Changed."""\n__version__ = "1.6.0"\n')
    assert _scope_commit(tmp_path, "app/__init__.py") == 0
    subprocess.run(["git", "-C", str(tmp_path), "checkout", "-q", "main"], check=True)
    head_before = _base_sha(tmp_path)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "merge",
        "--branch", "feature",
        "--target-branch", "main",
        "--description", "bring it in",
        "--branch-commits", "feature: the edit",
        "--actor", "pm",
        "--merge-context", "manual",
        "--bump", "app/__init__.py=minor",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert _base_sha(tmp_path) == head_before
    assert "app/__init__.py=minor — not a kensaiapp artifact" in capsys.readouterr().err
    assert '__version__ = "1.6.0"' in (tmp_path / "app/__init__.py").read_text()


def test_markers_base_leaves_a_product_path_out(tmp_path, capsys):
    _scope_repo(tmp_path, {
        "core/tools/tool.py": '__version__ = "1.0.0"\n',
        "products/app/app/__init__.py": '__version__ = "1.0.0"\n',
    }, instance=True)
    base = _base_sha(tmp_path)
    (tmp_path / "core/tools/tool.py").write_text('__version__ = "1.1.0"\n')
    (tmp_path / "products/app/app/__init__.py").write_text('__version__ = "0.1.0"\n')

    exit_code = commit_builder.main(["--repo", str(tmp_path), "markers", "--base", base])

    assert exit_code != 0
    out = capsys.readouterr().out
    assert "core/tools/tool.py: 1.0.0 -> 1.1.0" in out
    assert "products/app" not in out


def test_the_guard_refuses_a_marker_change_renamed_out_of_a_layer(tmp_path, capsys):
    body = "".join(f"line {n}\n" for n in range(40))  # enough shared bytes to read as a rename
    _scope_repo(
        tmp_path, {"core/tools/tool.py": f'__version__ = "1.0.0"\n{body}'}, instance=True
    )
    (tmp_path / "products/app").mkdir(parents=True)
    subprocess.run(["git", "-C", str(tmp_path), "mv", "core/tools/tool.py",
                    "products/app/tool.py"], check=True)
    (tmp_path / "products/app/tool.py").write_text(f'__version__ = "2.0.0"\n{body}')
    _stage(tmp_path, "products/app/tool.py")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: move the tool",
        "--role", "Product",
        "--directional", "Michi: none — exercise whose markers these are",
        "--surface", "Codex",
        "--staged", "core/tools/tool.py", "products/app/tool.py",
    ])

    assert exit_code == 1
    assert "1.0.0 -> 2.0.0" in capsys.readouterr().err


def _body_file(directory: Path, text: str, name: str = "body.txt") -> Path:
    path = directory / name
    path.write_bytes(text.encode())
    return path


@pytest.mark.parametrize("file_text, inline_text", [
    ("Fixes `x`.\n\n", "Fixes `x`."),
    ("a $(echo hi) b\n\n\nc  \n", "a $(echo hi) b\n\n\nc  "),
    ("first\r\nsecond\r\n\r\nthird\n\n\n", "first\r\nsecond\r\n\r\nthird"),
    ("  indented\n\twith a tab\n", "  indented\n\twith a tab"),
    ("", ""),
    ("no final newline", "no final newline"),
])
def test_body_file_commits_the_same_message_as_inline_body(tmp_path, file_text, inline_text):
    inline_repo, file_repo = tmp_path / "inline", tmp_path / "file"
    for repo in (inline_repo, file_repo):
        repo.mkdir()
        _init_repo(repo)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    source = _body_file(scratch, file_text)

    assert commit_builder.main(_commit_argv(
        inline_repo, "--add", _new_file(inline_repo), "--body", inline_text)) == 0
    assert commit_builder.main(_commit_argv(
        file_repo, "--add", _new_file(file_repo), "--body-file", str(source))) == 0

    assert _commit_body(file_repo) == _commit_body(inline_repo)
    if file_text.startswith("Fixes"):
        assert "Fixes `x`.\n\nShukuba" not in _commit_body(file_repo)
        assert _commit_body(file_repo).startswith("developer: work\n\nFixes `x`.\n\n")


@pytest.mark.parametrize("file_text", ["", "x\n", "x", "x\n\n\n"])
def test_successful_commit_removes_only_its_body_file(tmp_path, file_text):
    _init_repo(tmp_path)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    source = _body_file(scratch, file_text)
    other = _body_file(scratch, file_text, name="other.txt")

    assert commit_builder.main(_commit_argv(
        tmp_path, "--add", _new_file(tmp_path), "--body-file", str(source))) == 0

    assert not source.exists()
    assert other.read_bytes() == file_text.encode()


def test_body_flags_conflict_even_when_inline_body_is_empty(tmp_path, capsys):
    _init_repo(tmp_path)
    source = _body_file(tmp_path, "the body\n")
    before = _head(tmp_path)
    _new_file(tmp_path)

    for inline in ("x", ""):
        capsys.readouterr()
        exit_code = commit_builder.main(_commit_argv(
            tmp_path, "--add", "work.txt", "--body", inline, "--body-file", str(source)))
        stderr = capsys.readouterr().err

        assert exit_code != 0
        assert stderr.splitlines()[0] == (
            "commit_builder: refusing to commit — --body and --body-file were both given.")
        assert f"The body file '{source}' is left in place." in stderr
        assert _head(tmp_path) == before
        assert _git_out(tmp_path, "diff", "--cached", "--name-only") == ""
        assert source.read_bytes() == b"the body\n"


def test_missing_or_unreadable_body_file_refuses_before_staging(tmp_path, capsys):
    _init_repo(tmp_path)
    before = _head(tmp_path)
    _new_file(tmp_path)

    missing = tmp_path / "nonexistent" / "body"
    exit_code = commit_builder.main(_commit_argv(
        tmp_path, "--add", "work.txt", "--body-file", str(missing)))
    stderr = capsys.readouterr().err
    assert exit_code != 0
    assert stderr.splitlines()[0] == (
        f"commit_builder: refusing to commit — the body file '{missing}' does not exist.")
    assert "Nothing was staged and no commit was made." in stderr

    def unreadable(path: str) -> str:
        raise PermissionError(13, "Permission denied", path)

    present = _body_file(tmp_path, "text\n")
    exit_code = commit_builder._main(
        _commit_argv(tmp_path, "--add", "work.txt", "--body-file", str(present)),
        **_real_collaborators(read_body_file=unreadable))
    stderr = capsys.readouterr().err
    assert exit_code != 0
    assert stderr.splitlines()[0] == (
        f"commit_builder: refusing to commit — the body file '{present}' cannot be read: "
        "Permission denied.")
    assert "The body file is left in place." in stderr

    exit_code = commit_builder.main(_commit_argv(
        tmp_path, "--add", "work.txt", "--body-file", str(tmp_path)))
    assert exit_code != 0
    assert f"the body file '{tmp_path}' cannot be read: " in capsys.readouterr().err

    assert _head(tmp_path) == before
    assert _git_out(tmp_path, "diff", "--cached", "--name-only") == ""
    assert present.read_bytes() == b"text\n"


def test_an_undecodable_body_file_is_refused_as_unreadable_and_left_in_place(tmp_path, capsys):
    _init_repo(tmp_path)
    source = tmp_path / "body.bin"
    source.write_bytes(b"\xff\xfe not text")
    _new_file(tmp_path)

    exit_code = commit_builder.main(_commit_argv(
        tmp_path, "--add", "work.txt", "--body-file", str(source)))

    assert exit_code != 0
    assert f"the body file '{source}' cannot be read: " in capsys.readouterr().err
    assert source.read_bytes() == b"\xff\xfe not text"


@pytest.mark.parametrize("refusal", ["staged-set guard", "bad directional", "branch marker"])
def test_builder_refusals_retain_body_file(tmp_path, refusal):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    directional = "Michi: none — exercise the body file"
    if refusal == "branch marker":
        _marker_refusal_repo(repo)
        add = "core/tools/x.py"
    else:
        _init_repo(repo)
        add = _new_file(repo)
    if refusal == "staged-set guard":
        (repo / "foreign.txt").write_text("someone else's\n")
        subprocess.run(["git", "-C", str(repo), "add", "foreign.txt"], check=True)
    if refusal == "bad directional":
        (repo / "system" / "projects" / "doctrine").mkdir(parents=True)
        directional = "Finish-line: versioning — progress: x"
    source = _body_file(scratch, "keep me `safe`\n")
    before = _head(repo)

    exit_code = commit_builder.main(_commit_argv(
        repo, "--add", add, "--body-file", str(source), directional=directional))

    assert exit_code != 0
    assert _head(repo) == before
    assert source.read_bytes() == b"keep me `safe`\n"


@pytest.mark.parametrize("staging", ["add", "rm"])
def test_failed_staging_retains_body_file_and_creates_no_commit(tmp_path, staging):
    _init_repo(tmp_path)
    source = _body_file(tmp_path, "body\n")
    before = _head(tmp_path)

    exit_code = commit_builder.main(_commit_argv(
        tmp_path, f"--{staging}", "no-such-path.txt", "--body-file", str(source)))

    assert exit_code != 0
    assert _head(tmp_path) == before
    assert source.read_bytes() == b"body\n"


def test_commit_hook_rejection_retains_body_file(tmp_path):
    _init_repo(tmp_path)
    hook = tmp_path / ".git" / "hooks" / "commit-msg"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    source = _body_file(tmp_path, "rejected body\n")
    before = _head(tmp_path)

    exit_code = commit_builder.main(_commit_argv(
        tmp_path, "--add", _new_file(tmp_path), "--body-file", str(source)))

    assert exit_code != 0
    assert _head(tmp_path) == before
    assert source.read_bytes() == b"rejected body\n"


def test_a_body_file_that_cannot_be_removed_is_reported_after_the_commit_lands(tmp_path, capsys):
    _init_repo(tmp_path)
    source = _body_file(tmp_path, "body\n")

    def refuse(path):
        raise PermissionError(13, "Permission denied", str(path))

    argv = _commit_argv(tmp_path, "--add", _new_file(tmp_path), "--body-file", str(source))
    exit_code = commit_builder._main(argv, **_real_collaborators(remove_file=refuse))

    assert exit_code == 0
    assert _commit_body(tmp_path).startswith("developer: work\n\nbody\n\n")
    assert capsys.readouterr().err.splitlines() == [
        f"commit_builder: the commit landed, but the body file '{source}' could not be removed: "
        "Permission denied.",
        "Remove it by hand. It holds the body of the commit that just landed and is not needed "
        "again.",
    ]


def test_legacy_inline_body_has_no_file_cleanup(tmp_path):
    _init_repo(tmp_path)
    source = _body_file(tmp_path, "from a file the builder was never given\n")

    for index, body_args in enumerate(([], ["--body", ""],
                                       ["--body", source.read_text().rstrip("\n")])):
        name = _new_file(tmp_path, f"work{index}.txt")
        assert commit_builder.main(_commit_argv(tmp_path, "--add", name, *body_args)) == 0

    assert source.read_bytes() == b"from a file the builder was never given\n"
    assert _commit_body(tmp_path).startswith(
        "developer: work\n\nfrom a file the builder was never given\n\n")


@pytest.mark.parametrize("operation", [
    ["merge", "--branch", "b", "--target-branch", "main", "--description", "d",
     "--merge-context", "c", "--actor", "developer", "--surface", "Claude Code"],
    ["advance", "--from", "main", "--actor", "developer", "--surface", "Claude Code"],
    ["markers", "some/path"],
])
def test_body_file_does_not_extend_other_builder_operations(tmp_path, operation, capsys):
    with pytest.raises(SystemExit) as raised:
        commit_builder.main(["--repo", str(tmp_path), *operation, "--body-file", "x"])

    assert raised.value.code == 2
    assert "--body-file" in capsys.readouterr().err
