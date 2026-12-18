"""Layer-2 tests of `marker_location`: where a file's marker is, in each of the five forms."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from kensai.entrypoints.commit_builder import commit_builder
from kensai.adapters.marker_files import DiskMarkerFiles
from kensai.domain.commit_builder.marker_location import locate_marker, read_marker_semver

from test_commit_builder_support import (
    _plugin_manifest,
    _python_module,
    _shell_script,
    _versioned,
)

_READ_TEXT = DiskMarkerFiles().read_text


def _workflow_script(path: Path, version: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "export const meta = {\n  name: 'x',\n}\n\n"
        f"// Version: {version}\n\nconsole.log(1)\n"
    )


@pytest.mark.parametrize("text", [
    '{"name": "m", "version": "1.0.0"}',
    '{\n  "version" : "1.0.0"\n}',
    '{\n  "version": "1.0.0", "name": "m"\n}',
])
def test_a_plugin_marker_is_read_in_any_layout(tmp_path, text):
    target = tmp_path / "plugin.json"
    target.write_text(text)

    located = locate_marker(target, read_marker_text=_READ_TEXT)
    assert located is not None and located[0::2] == ("plugin", "1.0.0")


@pytest.mark.parametrize("text", [
    '{"version": "1.0"}',
    '["version", "1.0.0"]',
    '{"name": "m"}',
])
def test_a_plugin_manifest_without_a_top_level_semver_carries_no_marker(tmp_path, text):
    target = tmp_path / "plugin.json"
    target.write_text(text)

    assert locate_marker(target, read_marker_text=_READ_TEXT) is None


def test_a_json_file_not_named_plugin_json_carries_no_marker(tmp_path):
    target = tmp_path / "package.json"
    _plugin_manifest(target, "1.0.0")

    assert locate_marker(target, read_marker_text=_READ_TEXT) is None


def test_a_plugin_manifest_that_does_not_parse_carries_no_marker(tmp_path):
    target = tmp_path / "plugin.json"
    target.write_text('{\n  "version": "1.0.0",\n')

    assert locate_marker(target, read_marker_text=_READ_TEXT) is None


# ── the reach is proved against the instance, not against fixtures ──────────
# The seed's checklist item says "prove it against files of all three forms".
# A fixture proves the reader parses a shape someone wrote for it; only the
# real set proves the rule reaches the files it is about — and it stays true
# when a file is added, which a hard-coded count would not.

def _marker_carrying_executables() -> list[str]:
    """Every tracked file in the instance carrying one of the three forms the
    merge could not reach. A test file is excluded by rule, not by
    convenience: `versioning.md` § Where the test lands gives test files no
    marker ("a test is proven by running"), so a match inside one is a fixture
    string — `.claude/hooks/test_manifest_salience.py:21` is exactly that."""
    root = commit_builder.instance_repo_root()
    found: set[str] = set()
    for pattern in (r"^__version__ = \"", r"^# Version: ", r"^// Version: "):
        result = subprocess.run(
            ["git", "-C", str(root), "grep", "-l", "-E", pattern],
            capture_output=True, text=True,
        )
        found.update(
            line for line in result.stdout.splitlines()
            if line and not Path(line).name.startswith("test_")
        )
    # A mod's marker is its manifest's `"version"`, found by the file's name.
    manifests = subprocess.run(
        ["git", "-C", str(root), "ls-files", "*/.claude-plugin/plugin.json"],
        capture_output=True, text=True,
    )
    found.update(line for line in manifests.stdout.splitlines() if line)
    return sorted(found)


def test_every_executable_marker_in_the_instance_is_reachable():
    root = commit_builder.instance_repo_root()
    executables = _marker_carrying_executables()
    # The measured set on `ce4ecb63`: 23 Python + 22 header-comment + 4
    # workflows. A floor, not an equality — files get added.
    assert len(executables) >= 45, len(executables)
    unreachable = [
        path for path in executables
        if read_marker_semver(root / path, read_marker_text=_READ_TEXT) is None
    ]
    assert unreachable == [], (
        f"{len(unreachable)} marker-carrying files the merge still cannot "
        f"move: {unreachable}"
    )


def test_all_five_forms_are_represented_by_real_files_in_the_instance():
    # Guards the test above from passing vacuously if a form disappears from
    # the tree: each form must still be represented by a real file. The
    # frontmatter arm is this station's own subject, so it anchors there.
    root = commit_builder.instance_repo_root()
    forms = set()
    for path in _marker_carrying_executables():
        marker = read_marker_semver(root / path, read_marker_text=_READ_TEXT)
        if marker is not None:
            forms.add(marker[0])
    assert {"python", "shell", "workflow", "plugin"} <= forms, forms
    assert read_marker_semver(
        root / "core/doctrine/governance/versioning.md", read_marker_text=_READ_TEXT
    )[0] == "frontmatter"


def test_read_marker_semver_reads_every_form(tmp_path):
    _versioned(tmp_path / "doctrine.md", "1.2.0")
    _python_module(tmp_path / "tool.py", "2.3.4")
    _shell_script(tmp_path / "script.sh", [("3.4.5", "the newest thing")])
    _workflow_script(tmp_path / "flow.js", "4.5.6")

    assert read_marker_semver(
        tmp_path / "doctrine.md", read_marker_text=_READ_TEXT
    ) == (
        "frontmatter", "1.2.0"
    )
    assert read_marker_semver(
        tmp_path / "tool.py", read_marker_text=_READ_TEXT
    ) == (
        "python", "2.3.4"
    )
    assert read_marker_semver(
        tmp_path / "script.sh", read_marker_text=_READ_TEXT
    ) == (
        "shell", "3.4.5"
    )
    assert read_marker_semver(
        tmp_path / "flow.js", read_marker_text=_READ_TEXT
    ) == (
        "workflow", "4.5.6"
    )


def test_read_marker_semver_takes_the_topmost_shell_entry(tmp_path):
    # Newest-first: the stack's head is the live version, and an older entry
    # further down must never win.
    _shell_script(
        tmp_path / "script.sh",
        [("1.5.0", "newest"), ("1.4.0", "older"), ("1.0.0", "oldest")],
    )
    assert read_marker_semver(
        tmp_path / "script.sh", read_marker_text=_READ_TEXT
    ) == (
        "shell", "1.5.0"
    )


def test_read_marker_semver_is_none_when_no_form_matches(tmp_path):
    (tmp_path / "plain.md").write_text("no marker of any kind here\n")
    assert read_marker_semver(
        tmp_path / "plain.md", read_marker_text=_READ_TEXT
    ) is None
    assert read_marker_semver(
        tmp_path / "absent.md", read_marker_text=_READ_TEXT
    ) is None


def test_read_marker_semver_prefers_frontmatter_over_a_body_lookalike(tmp_path):
    # A doctrine file documenting the Python marker carries a line that the
    # python reader would match. Frontmatter is checked first and anchored at
    # line 1, so the file's real marker wins.
    (tmp_path / "doc.md").write_text(
        '---\nversion: "1.0.0"\n---\n\nThe Python form is:\n\n'
        '__version__ = "9.9.9"\n'
    )
    assert read_marker_semver(tmp_path / "doc.md", read_marker_text=_READ_TEXT) == (
        "frontmatter", "1.0.0"
    )


@pytest.mark.parametrize("head", [
    "---\ntitle: x\n---\n",
    '---\nversion: "1.0.0"\n',
], ids=["no-version-line", "never-closed"])
def test_a_frontmatter_file_is_read_for_its_block_alone(tmp_path, head):
    # The block decides alone: with no version in it, or no end to it, the file has no marker,
    # whatever form a line of its body takes.
    target = tmp_path / "doc.md"
    target.write_text(head + '\n__version__ = "9.9.9"\n# Version: 9.9.9\n// Version: 9.9.9\n')

    assert locate_marker(target, read_marker_text=_READ_TEXT) is None


def test_a_plugin_marker_is_the_top_level_version_not_a_nested_one(tmp_path):
    # The nested value equals the top-level one, so only the depth tells them apart.
    target = tmp_path / "plugin.json"
    target.write_text(
        "{\n"
        '  "dependencies": {\n'
        '    "version": "1.2.0"\n'
        "  },\n"
        '  "version": "1.2.0"\n'
        "}\n"
    )

    assert locate_marker(
        target, read_marker_text=_READ_TEXT
    ) == ("plugin", 4, "1.2.0")


def test_a_folder_has_no_marker(tmp_path):
    folder = tmp_path / "tool.py"
    folder.mkdir()

    assert locate_marker(folder, read_marker_text=_READ_TEXT) is None


def test_a_links_target_is_read(tmp_path):
    target = tmp_path / "real.py"
    target.write_text('__version__ = "1.2.3"\n')
    link = tmp_path / "link.py"
    link.symlink_to(target)

    assert locate_marker(link, read_marker_text=_READ_TEXT) == ("python", 0, "1.2.3")


def test_cr_line_endings_name_the_same_line_as_lf(tmp_path):
    lf = tmp_path / "lf.py"
    cr = tmp_path / "cr.py"
    lf.write_bytes(b'one\ntwo\n__version__ = "1.0.0"\n')
    cr.write_bytes(b'one\rtwo\r__version__ = "1.0.0"\r')

    located = locate_marker(cr, read_marker_text=_READ_TEXT)

    assert located == locate_marker(lf, read_marker_text=_READ_TEXT) == ("python", 2, "1.0.0")
