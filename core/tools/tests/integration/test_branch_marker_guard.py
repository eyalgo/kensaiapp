"""Layer-2 tests of the branch marker guard on real repositories: what it accepts and refuses for
an added copy, an edited marker and a rename, each judged through the package's observer."""

from __future__ import annotations

import subprocess

from kensai.domain.commit_builder.branch_marker_guard import branch_marker_refusal

from test_commit_builder_support import (
    _COPY_BYTES,
    _add_to_branch,
    _commit_all,
    _copy_source_repo,
    _feature_repo_with_versioned_file,
    _git_out,
    _init_repo,
    _scope_repo,
    _stage,
)
from test_marker_observer import _observer


def test_guard_passes_an_added_copy_identical_to_a_file_at_the_source(tmp_path):
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, sha = _copy_source_repo(tmp_path, {"lib/run_usage.py": _COPY_BYTES})
    _add_to_branch(receiving, "core/run_usage.py", _COPY_BYTES)

    refusal = branch_marker_refusal(
        str(receiving), "main", [(str(source), sha)], observer=_observer()
    )

    assert refusal is None


def test_guard_refuses_a_copy_one_byte_away_from_the_source(tmp_path):
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, sha = _copy_source_repo(tmp_path, {"lib/run_usage.py": _COPY_BYTES})
    _add_to_branch(receiving, "core/run_usage.py", _COPY_BYTES.replace("VALUE = 1", "VALUE = 2"))

    refusal = branch_marker_refusal(
        str(receiving), "main", [(str(source), sha)], observer=_observer()
    )

    assert refusal is not None
    assert "core/run_usage.py" in refusal
    assert "found 2.3.0" in refusal
    assert "no declared source holds a file with the same bytes" in refusal


def test_guard_refuses_an_added_file_with_no_match_at_the_source(tmp_path):
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, sha = _copy_source_repo(tmp_path, {"other.txt": "unrelated\n"})
    _add_to_branch(receiving, "core/run_usage.py", _COPY_BYTES)

    refusal = branch_marker_refusal(
        str(receiving), "main", [(str(source), sha)], observer=_observer()
    )

    assert refusal is not None
    assert "core/run_usage.py" in refusal
    assert "no declared source holds a file with the same bytes" in refusal


def test_guard_names_a_source_that_does_not_resolve(tmp_path):
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, _ = _copy_source_repo(tmp_path, {"lib/run_usage.py": _COPY_BYTES})
    _add_to_branch(receiving, "core/run_usage.py", _COPY_BYTES)
    absent_sha = "0" * 40

    for declared in ((str(source), absent_sha), (str(tmp_path / "gone"), absent_sha)):
        refusal = branch_marker_refusal(
            str(receiving), "main", [declared], observer=_observer()
        )

        assert refusal is not None
        assert "core/run_usage.py" in refusal
        assert declared[0] in refusal
        assert "no longer resolves" in refusal


def test_guard_passes_a_copy_on_one_source_when_another_does_not_resolve(tmp_path):
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, sha = _copy_source_repo(tmp_path, {"lib/run_usage.py": _COPY_BYTES})
    _add_to_branch(receiving, "core/run_usage.py", _COPY_BYTES)

    for sources in (
        [(str(tmp_path / "gone"), "0" * 40), (str(source), sha)],
        [(str(source), sha), (str(tmp_path / "gone"), "0" * 40)],
    ):
        assert branch_marker_refusal(
            str(receiving), "main", sources, observer=_observer()
        ) is None


def test_guard_still_refuses_an_edited_marker_on_an_existing_artifact_with_a_source_declared(
    tmp_path,
):
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    target = _feature_repo_with_versioned_file(receiving)
    new_bytes = '__version__ = "2.3.0"\n'
    source, sha = _copy_source_repo(tmp_path, {"lib/versioned.py": new_bytes})
    target.write_text(new_bytes, encoding="utf-8")
    subprocess.run(["git", "-C", str(receiving), "add", "core/versioned.py"], check=True)

    refusal = branch_marker_refusal(
        str(receiving), "main", [(str(source), sha)], observer=_observer()
    )

    assert refusal is not None
    assert "core/versioned.py: 1.0.0 -> 2.3.0" in refusal


def test_guard_still_refuses_a_rename_that_changes_the_marker_with_a_source_declared(tmp_path):
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    target = _feature_repo_with_versioned_file(receiving)
    padding = "".join(f"LINE_{number} = {number}\n" for number in range(12))
    subprocess.run(["git", "-C", str(receiving), "checkout", "-q", "main"], check=True)
    target.write_text('__version__ = "1.0.0"\n' + padding, encoding="utf-8")
    subprocess.run(["git", "-C", str(receiving), "commit", "-qam", "main: pad"], check=True)
    subprocess.run(["git", "-C", str(receiving), "checkout", "-q", "-B", "feature"], check=True)
    new_bytes = '__version__ = "2.3.0"\n' + padding
    source, sha = _copy_source_repo(tmp_path, {"lib/versioned.py": new_bytes})
    subprocess.run(["git", "-C", str(receiving), "mv", "core/versioned.py", "core/renamed.py"], check=True)
    (receiving / "core/renamed.py").write_text(new_bytes, encoding="utf-8")
    subprocess.run(["git", "-C", str(receiving), "add", "core/renamed.py"], check=True)

    refusal = branch_marker_refusal(
        str(receiving), "main", [(str(source), sha)], observer=_observer()
    )

    assert refusal is not None
    assert "core/versioned.py -> core/renamed.py: 1.0.0 -> 2.3.0" in refusal


def test_guard_with_no_sources_refuses_above_creation_version_and_names_the_flag(
    tmp_path,
):
    _feature_repo_with_versioned_file(tmp_path)
    _add_to_branch(tmp_path, "core/added.py", '__version__ = "1.2.0"\n')

    refusal = branch_marker_refusal(
        str(tmp_path), "main", observer=_observer()
    )

    assert refusal is not None
    assert "core/added.py: new artifact starts at 1.0.0, found 1.2.0" in refusal
    assert "and no declared source" not in refusal
    assert "--copied-from <repo> <revision>" in refusal


def test_guard_hint_is_absent_when_only_an_edited_marker_is_refused(tmp_path):
    target = _feature_repo_with_versioned_file(tmp_path)
    target.write_text('__version__ = "1.1.0"\n', encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "core/versioned.py"], check=True)

    refusal = branch_marker_refusal(
        str(tmp_path), "main", observer=_observer()
    )

    assert refusal is not None
    assert "--copied-from" not in refusal



def test_guard_judges_an_added_copy_by_the_bytes_the_commit_carries(tmp_path):
    """The staged blob is what lands, so it is what gets compared — a working tree restored to the
    source's bytes must not carry a staged edit through (request § What must not be weakened)."""
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, sha = _copy_source_repo(tmp_path, {"lib/run_usage.py": _COPY_BYTES})
    _add_to_branch(receiving, "core/run_usage.py", _COPY_BYTES.replace("VALUE = 1", "VALUE = 2"))
    (receiving / "core/run_usage.py").write_text(_COPY_BYTES, encoding="utf-8")

    refusal = branch_marker_refusal(
        str(receiving), "main", [(str(source), sha)], observer=_observer()
    )

    assert refusal is not None
    assert "core/run_usage.py" in refusal
    assert "no declared source holds a file with the same bytes" in refusal


def test_guard_matches_a_copy_anywhere_in_a_source_named_by_a_subdirectory(tmp_path):
    """CP-566 'at any path there': a repository path given as one of its subdirectories still
    offers every file at the revision."""
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, sha = _copy_source_repo(
        tmp_path, {"lib/run_usage.py": _COPY_BYTES, "docs/readme.md": "docs\n"}
    )
    _add_to_branch(receiving, "core/run_usage.py", _COPY_BYTES)

    refusal = branch_marker_refusal(
        str(receiving), "main", [(str(source / "docs"), sha)],
        observer=_observer(),
    )

    assert refusal is None


def test_the_guard_still_refuses_with_repo_at_a_subdirectory_of_an_instance(tmp_path):
    """`--repo` may name a subdirectory (`repo_prefix`). The identity is read at the work tree's
    top, so an instance seen from `products/app` is still an instance."""
    _scope_repo(tmp_path, {
        "core/tools/tool.py": '__version__ = "1.0.0"\n',
        "products/app/README.md": "app\n",
    }, instance=True)
    (tmp_path / "core/tools/tool.py").write_text('__version__ = "1.0.1"\n')
    _stage(tmp_path, "core/tools/tool.py")

    assert branch_marker_refusal(
        str(tmp_path / "products/app"), observer=_observer()
    ) is not None


def test_the_guard_counts_a_marker_edit_that_is_not_staged(tmp_path):
    """I-4: the branch is read against the working tree, so an unstaged edit counts."""
    target = _feature_repo_with_versioned_file(tmp_path)
    target.write_text('__version__ = "1.1.0"\n', encoding="utf-8")

    refusal = branch_marker_refusal(str(tmp_path), "main", observer=_observer())

    assert refusal is not None
    assert "core/versioned.py: 1.0.0 -> 1.1.0" in refusal


def test_the_guard_leaves_a_repository_with_no_local_main_alone(tmp_path):
    """I-5: the guard refuses nothing in a repository whose only branch is not `main`."""
    target = _feature_repo_with_versioned_file(tmp_path)
    target.write_text('__version__ = "1.1.0"\n', encoding="utf-8")
    _git_out(tmp_path, "branch", "-m", "main", "trunk")

    assert branch_marker_refusal(str(tmp_path), "main", observer=_observer()) is None


def test_a_branch_with_no_merge_base_is_compared_with_main(tmp_path):
    """I-7: an orphan branch shares no history with `main`, so the guard compares with `main`
    itself and still refuses the marker the branch moved."""
    _init_repo(tmp_path)
    _git_out(tmp_path, "branch", "-M", "main")
    (tmp_path / "core").mkdir(exist_ok=True)
    (tmp_path / "core/a.py").write_text('__version__ = "1.9.0"\n', encoding="utf-8")
    _commit_all(tmp_path, "add a")
    _git_out(tmp_path, "checkout", "-q", "--orphan", "unrelated")
    (tmp_path / "core/a.py").write_text('__version__ = "5.0.0"\n', encoding="utf-8")
    _commit_all(tmp_path, "unrelated history")

    refusal = branch_marker_refusal(str(tmp_path), "main", observer=_observer())

    assert refusal is not None
    assert "core/a.py: 1.9.0 -> 5.0.0" in refusal


def test_a_copy_is_compared_by_raw_bytes_whatever_the_source_repositorys_attributes_say(
    tmp_path,
):
    """I-11: a source whose attributes say `text=auto eol=crlf` stores the bytes it was given; no
    filter or line-ending conversion touches either side, so the stored bytes match and the same
    text with `\\r\\n` does not."""
    receiving = tmp_path / "receiving"
    receiving.mkdir()
    _feature_repo_with_versioned_file(receiving)
    source, sha = _copy_source_repo(
        tmp_path, {"lib/run_usage.py": _COPY_BYTES, ".gitattributes": "* text=auto eol=crlf\n"}
    )
    _add_to_branch(receiving, "core/run_usage.py", _COPY_BYTES)
    matching = branch_marker_refusal(
        str(receiving), "main", [(str(source), sha)], observer=_observer()
    )
    (receiving / "core/run_usage.py").write_bytes(_COPY_BYTES.replace("\n", "\r\n").encode())
    _stage(receiving, "core/run_usage.py")

    converted = branch_marker_refusal(
        str(receiving), "main", [(str(source), sha)], observer=_observer()
    )

    assert matching is None
    assert converted is not None
    assert "no declared source holds a file with the same bytes" in converted
