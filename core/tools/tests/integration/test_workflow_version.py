"""`resolve_workflow_version` — the `Workflow-Version:` trailer value, on the real adapters.

Each case runs on a repository made under `tmp_path`.
"""

from __future__ import annotations

import re
import subprocess

import pin
from kensai.domain.commit_builder.workflow_version import resolve_workflow_version
from test_commit_builder_support import _commit_all, _init_repo
from test_version_resolvers_support import (
    _add_workflow_fixture,
    _init_pin_host,
    _real_git,
    _real_source_files,
)


def test_resolve_workflow_version_format_and_full_sha(tmp_path):
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "sdd-conversation", version="2.1.0")

    result = resolve_workflow_version(
        str(tmp_path), "sdd-conversation", git=_real_git(), files=_real_source_files()
    )

    assert result is not None
    assert re.match(r"^sdd-conversation@\d+\.\d+\.\d+ [0-9a-f]{40}$", result)


def test_resolve_workflow_version_no_name_returns_none(tmp_path):
    # Explicit-only. Nothing is inferred from the actor or from what is on disk.
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "sdd-conversation")
    assert resolve_workflow_version(
        str(tmp_path), git=_real_git(), files=_real_source_files()
    ) is None
    assert resolve_workflow_version(
        str(tmp_path), None, git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_workflow_version_unresolvable_returns_none(tmp_path):
    # Never fabricate, never raise. (a) absent; (b) present with no marker.
    _init_repo(tmp_path)
    assert resolve_workflow_version(
        str(tmp_path), "sdd-conversation", git=_real_git(), files=_real_source_files()
    ) is None
    _add_workflow_fixture(tmp_path, "sdd-conversation", version=None)
    assert resolve_workflow_version(
        str(tmp_path), "sdd-conversation", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_workflow_version_uncommitted_source_returns_none(tmp_path):
    # Present AND marked, but with no committed revision: the semver resolves
    # from disk and there is no source SHA, so the value is None.
    _init_repo(tmp_path)
    wf_dir = tmp_path / ".claude" / "workflows"
    wf_dir.mkdir(parents=True)
    (wf_dir / "sdd-conversation.js").write_text(
        "export const meta = { name: 'x' }\n\n// Version: 1.0.0\n"
    )
    # Deliberately NOT staged/committed.
    assert resolve_workflow_version(
        str(tmp_path), "sdd-conversation", git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_workflow_version_names_the_workflow_not_another(tmp_path):
    # Two on disk, so a wrong resolution would still find *a* workflow.
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "development", version="1.0.0")
    _add_workflow_fixture(tmp_path, "sdd-conversation", version="2.1.0")

    result = resolve_workflow_version(
        str(tmp_path), "sdd-conversation", git=_real_git(), files=_real_source_files()
    )

    assert result is not None
    assert result.startswith("sdd-conversation@"), result


def test_resolve_workflow_version_sha_tracks_the_workflow_not_head(tmp_path):
    # The SHA is the workflow's last-modifying commit, never repo HEAD.
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "sdd-conversation", version="2.1.0")
    before = resolve_workflow_version(
        str(tmp_path), "sdd-conversation", git=_real_git(), files=_real_source_files()
    )
    (tmp_path / "unrelated.txt").write_text("x\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "unrelated.txt"],
                   check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-m", "unrelated"],
                   check=True, capture_output=True, text=True)
    after = resolve_workflow_version(
        str(tmp_path), "sdd-conversation", git=_real_git(), files=_real_source_files()
    )
    assert before == after


def test_workflow_marker_is_read_below_the_meta_block(tmp_path):
    # The doctrine's placement — `versioning.md` requires the marker BELOW
    # `meta`, because the workflow tests execute the real bytes through an
    # anchored replace that anything above the block would no-op. The fixture
    # helper writes it there by default; this pins that the reader finds it.
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "sdd-conversation", version="3.2.1")
    result = resolve_workflow_version(
        str(tmp_path), "sdd-conversation", git=_real_git(), files=_real_source_files()
    )
    assert result is not None and result.startswith("sdd-conversation@3.2.1 ")


def test_workflow_frontmatter_is_not_a_marker(tmp_path):
    # A workflow carrying a frontmatter-shaped `version:` line and no comment
    # marker resolves to nothing. The two readers are separate on purpose, and
    # reusing the frontmatter one here would have silently "worked" on a file
    # that does not follow the convention.
    _init_repo(tmp_path)
    wf_dir = tmp_path / ".claude" / "workflows"
    wf_dir.mkdir(parents=True)
    (wf_dir / "odd.js").write_text('---\nversion: "9.9.9"\n---\nexport const meta = {}\n')
    subprocess.run(["git", "-C", str(tmp_path), "add", ".claude/workflows/odd.js"],
                   check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-m", "odd"],
                   check=True, capture_output=True, text=True)
    assert resolve_workflow_version(
        str(tmp_path), "odd", git=_real_git(), files=_real_source_files()
    ) is None


def test_workflow_marker_first_match_wins(tmp_path):
    # No delimiter bounds the scan, so a later mention must not override the
    # real marker. First whole-line match wins.
    _init_repo(tmp_path)
    wf_dir = tmp_path / ".claude" / "workflows"
    wf_dir.mkdir(parents=True)
    (wf_dir / "two.js").write_text(
        "export const meta = {}\n\n// Version: 1.2.3\n\n"
        "// Historical note, do not read as the marker:\n// Version: 9.9.9\n"
    )
    subprocess.run(["git", "-C", str(tmp_path), "add", ".claude/workflows/two.js"],
                   check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-q", "-m", "two"],
                   check=True, capture_output=True, text=True)
    result = resolve_workflow_version(
        str(tmp_path), "two", git=_real_git(), files=_real_source_files()
    )
    assert result is not None and result.startswith("two@1.2.3 "), result


def test_resolve_workflow_version_reads_a_workflow_written_with_windows_line_endings(tmp_path):
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "crlf", version="4.5.6")
    script = tmp_path / ".claude" / "workflows" / "crlf.js"
    script.write_bytes(script.read_bytes().replace(b"\n", b"\r\n"))
    sha = _commit_all(tmp_path, "fixture: windows line endings")

    result = resolve_workflow_version(
        str(tmp_path), "crlf", git=_real_git(), files=_real_source_files()
    )

    assert result == f"crlf@4.5.6 {sha}"


def test_resolve_workflow_version_starts_a_new_line_at_a_form_feed(tmp_path):
    # The trailer's reader keeps its own line rule. The marker code shares the pattern and ends a
    # line at `\n` alone, so it would read 1.0.0 here.
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "feed", version="1.0.0")
    script = tmp_path / ".claude" / "workflows" / "feed.js"
    script.write_text("// a note\x0c// Version: 2.0.0\n// Version: 1.0.0\n")
    sha = _commit_all(tmp_path, "fixture: a form feed above the marker")

    result = resolve_workflow_version(
        str(tmp_path), "feed", git=_real_git(), files=_real_source_files()
    )

    assert result == f"feed@2.0.0 {sha}"


def test_resolve_workflow_version_gives_none_for_a_name_written_from_the_disk_root(tmp_path):
    # A name that starts with `/` is a path from the root of the disk, here to a file that is not
    # there. It never reads as the workflow whose name is the same without its first `/`.
    repo = tmp_path / "repo"
    repo.mkdir()
    _init_repo(repo)
    name = str(tmp_path / "loop")
    script = repo / ".claude" / "workflows" / f"{name.removeprefix('/')}.js"
    script.parent.mkdir(parents=True)
    script.write_text("export const meta = {}\n\n// Version: 1.0.0\n")
    _commit_all(repo, "fixture: a workflow named as the path is, without its first slash")

    assert resolve_workflow_version(
        str(repo), name, git=_real_git(), files=_real_source_files()
    ) is None


def test_resolve_workflow_version_gives_none_for_a_root_in_no_repository(tmp_path):
    workflows = tmp_path / ".claude" / "workflows"
    workflows.mkdir(parents=True)
    (workflows / "loop.js").write_text("export const meta = {}\n\n// Version: 1.0.0\n")

    result = resolve_workflow_version(
        str(tmp_path), "loop", git=_real_git(), files=_real_source_files()
    )

    assert result is None


def test_resolve_workflow_version_gives_no_value_under_a_pin(tmp_path):
    host = _init_pin_host(tmp_path)
    _add_workflow_fixture(host, "loop", version="1.0.0")
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    made = pin.make(host, pins_home)
    assert (made.root / ".claude" / "workflows" / "loop.js").is_file()

    in_place = resolve_workflow_version(
        str(host), "loop", git=_real_git(), files=_real_source_files()
    )
    pinned = resolve_workflow_version(
        str(made.root), "loop", git=_real_git(), files=_real_source_files()
    )

    assert in_place is not None and in_place.startswith("loop@1.0.0 ")
    assert pinned is None
