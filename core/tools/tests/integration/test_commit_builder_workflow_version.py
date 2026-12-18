"""Tests of `commit_builder.py`: the Workflow-Version: trailer through its command, and the
version-marker group."""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

from kensai.entrypoints.commit_builder import commit_builder

from test_commit_builder_support import (
    BUILDER,
    CO_AUTHORED_BY,
    _branch_with_edit,
    _commit_body,
    _init_repo,
    _main_in_instance,
    _merge_with_bump,
    _plugin_manifest,
    _python_module,
    _write_michi,
    _write_station,
)
from test_version_resolvers_support import _add_workflow_fixture


def test_directional_wiring_cli_bad_shukuba_refuses(tmp_path, capsys):
    _init_repo(tmp_path)
    (tmp_path / "system" / "projects" / "p").mkdir(parents=True)
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Shukuba: not-a-real-slug — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert "not-a-real-slug" in capsys.readouterr().err


def test_directional_wiring_cli_shukuba_naming_no_station_refuses(tmp_path, capsys):
    _init_repo(tmp_path)
    head = ["git", "-C", str(tmp_path), "rev-parse", "HEAD"]
    head_before = subprocess.run(head, capture_output=True, text=True, check=True).stdout
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "pm: open the change",
        "--actor", "pm",
        "--add", "work.txt",
        "--directional", "Shukuba: progress: check-names-invalid-metric-values",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert "names no station" in capsys.readouterr().err
    assert subprocess.run(head, capture_output=True, text=True, check=True).stdout == head_before


def test_directional_wiring_cli_bad_michi_refuses(tmp_path, capsys):
    _init_repo(tmp_path)
    _write_michi(tmp_path / "system", ["sharpen-by-living"])
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Michi: not-a-real-way — serves: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code != 0
    assert "not-a-real-way" in capsys.readouterr().err


def test_directional_wiring_cli_shukuba_trail_station_commits_cleanly(tmp_path):
    # The end-to-end close case: shukuba-retire moves the station to trail/
    # BEFORE calling the builder — a root-only check would refuse this.
    _init_repo(tmp_path)
    shukuba = tmp_path / "system" / "projects" / "p" / "journey" / "shukuba"
    _write_station(shukuba, "2026-08-24_x", lifecycle="trail")
    (tmp_path / "work.txt").write_text("work\n")

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: close shukuba: x",
        "--actor", "developer",
        "--add", "work.txt",
        "--directional", "Shukuba: x — progress: reached, closed to trail",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0


def test_directional_wiring_cli_allow_empty_with_bad_referent_is_refused(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: <key> — implementation complete",
        "--actor", "developer",
        "--directional", "Finish-line: versioning — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
        "--allow-empty",
    ])

    assert exit_code != 0


def test_directional_wiring_cli_take_index_does_not_waive_this_check(tmp_path):
    _init_repo(tmp_path)
    (tmp_path / "system" / "projects" / "doctrine").mkdir(parents=True)
    (tmp_path / "work.txt").write_text("work\n")
    subprocess.run(
        ["git", "-C", str(tmp_path), "add", "work.txt"],
        capture_output=True, text=True, check=True,
    )

    exit_code = commit_builder.main([
        "--repo", str(tmp_path),
        "commit",
        "--subject", "developer: work",
        "--actor", "developer",
        "--directional", "Finish-line: versioning — progress: x",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
        "--take-index",
    ])

    assert exit_code != 0


def test_directional_wiring_help_mentions_referent_resolution():
    proc = subprocess.run(
        [sys.executable, str(BUILDER), "commit", "--help"],
        capture_output=True, text=True, check=True,
    )
    help_text = proc.stdout.lower()
    assert "resolved" in help_text
    assert "none" in help_text and "progress" in help_text


# ── Workflow-Version: — the third provenance trailer (2026-08-25) ──────────
#
# Its siblings' tests are mirrored deliberately, because the contract is meant
# to be identical everywhere except the read. What is NOT a mirror is the
# marker group at the end: a workflow declares its version in a comment below
# its `meta` block, and getting that wrong is the only way this trailer can
# fail in a way the other two cannot.


# ── The marker group — the only part that is not a mirror of the siblings ──


def test_end_to_end_explicit_workflow_lands_line(tmp_path):
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "sdd-conversation", version="1.0.0")
    (tmp_path / "SDD.md").write_text("# SDD\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path),
        "commit",
        "--subject", "cto: the SDD lands out of the conversation",
        "--body", "Explicit --workflow wires the provenance line.",
        "--role", "CTO",
        "--workflow", "sdd-conversation",
        "--add", "SDD.md",
        "--directional", "Shukuba: s — progress: p",
        "--surface", "Claude Code",
        "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    body = _commit_body(tmp_path)
    matches = re.findall(r"^Workflow-Version: .*$", body, flags=re.MULTILINE)
    assert len(matches) == 1
    assert re.match(
        r"^Workflow-Version: sdd-conversation@\d+\.\d+\.\d+ [0-9a-f]{40}$", matches[0]
    )
    assert body.strip().split("\n\n")[-1].splitlines()[-1] == matches[0]
    # Independent facts: no skill and no prompt ran, so neither line appears.
    assert "Skill-Version:" not in body
    assert "Prompt-Version:" not in body


def test_end_to_end_no_workflow_flag_omits_line(tmp_path):
    # A workflow present on disk does not stamp itself — explicit-only.
    _init_repo(tmp_path)
    _add_workflow_fixture(tmp_path, "sdd-conversation", version="1.0.0")
    (tmp_path / "f.md").write_text("x\n")

    exit_code = _main_in_instance(tmp_path, [
        "--repo", str(tmp_path), "commit",
        "--subject", "a commit with no workflow named",
        "--body", "b", "--role", "PM",
        "--add", "f.md",
        "--directional", "Finish-line: p — progress: x",
        "--surface", "Claude Code", "--co-authored-by", CO_AUTHORED_BY,
    ])

    assert exit_code == 0
    assert "Workflow-Version:" not in _commit_body(tmp_path)


def _workflow_script(path: Path, version: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "export const meta = {\n  name: 'x',\n}\n\n"
        f"// Version: {version}\n\nconsole.log(1)\n"
    )


def test_merge_bump_moves_a_python_version(tmp_path):
    tool = tmp_path / "core/tool.py"
    _python_module(tool, "1.0.0")
    main_branch = _branch_with_edit(
        tmp_path, "core/tool.py",
        lambda: _python_module(tool, "1.0.0", preamble="\n# an added behaviour\n"),
    )

    assert _merge_with_bump(tmp_path, main_branch, "core/tool.py=minor") == 0
    text = tool.read_text()
    assert '__version__ = "1.1.0"' in text
    assert "an added behaviour" in text
    assert '__version__ = "1.0.0"' not in text
    # Inside the merge commit: two parents, and the file in its own diff.
    show = subprocess.run(
        ["git", "-C", str(tmp_path), "show", "--format=", "--name-only", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout
    assert "core/tool.py" in show
    parents = subprocess.run(
        ["git", "-C", str(tmp_path), "rev-list", "--parents", "-1", "HEAD"],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    assert len(parents) == 3


def test_merge_bump_reads_a_file_the_branch_renamed_at_its_new_path(tmp_path):
    """A --bump path that is absent on the target until the merge brings it — a rename the branch
    made — is checked against the branch's copy, then bumped after the merge. Before, the
    up-front check read the target's working tree, found no file, and refused the merge
    (2026-10-12, a satellite seal: a module renamed into a package directory)."""
    tool = tmp_path / "core/tool.py"
    _python_module(tool, "1.0.0")

    def rename_and_edit():
        moved = tmp_path / "core" / "pkg" / "tool.py"
        moved.parent.mkdir(parents=True)
        subprocess.run(["git", "-C", str(tmp_path), "mv", "core/tool.py", "core/pkg/tool.py"], check=True)
        _python_module(moved, "1.0.0", preamble="\n# an added behaviour\n")
        subprocess.run(["git", "-C", str(tmp_path), "add", "core/pkg/tool.py"], check=True)

    main_branch = _branch_with_edit(tmp_path, "core/tool.py", rename_and_edit)

    assert _merge_with_bump(tmp_path, main_branch, "core/pkg/tool.py=minor") == 0
    text = (tmp_path / "core" / "pkg" / "tool.py").read_text()
    assert '__version__ = "1.1.0"' in text
    assert "an added behaviour" in text
    assert not tool.exists()


def test_merge_still_refuses_a_bump_path_absent_on_both_sides(tmp_path, capsys):
    tool = tmp_path / "core/tool.py"
    _python_module(tool, "1.0.0")
    main_branch = _branch_with_edit(
        tmp_path, "core/tool.py",
        lambda: _python_module(tool, "1.0.0", preamble="\n# an added behaviour\n"),
    )

    assert _merge_with_bump(tmp_path, main_branch, "core/nowhere.py=minor") == 1
    assert "core/nowhere.py=minor — no version marker" in capsys.readouterr().err


def test_merge_bump_moves_a_workflow_marker(tmp_path):
    flow = tmp_path / "core/flow.js"
    _workflow_script(flow, "1.0.1")
    main_branch = _branch_with_edit(
        tmp_path, "core/flow.js", lambda: flow.write_text(
            flow.read_text().replace("console.log(1)", "console.log(2)")
        ),
    )

    assert _merge_with_bump(tmp_path, main_branch, "core/flow.js=patch") == 0
    text = flow.read_text()
    assert "// Version: 1.0.2" in text
    assert "// Version: 1.0.1" not in text
    assert "console.log(2)" in text
    # The marker stays below the meta block, where the workflow tests need it.
    assert text.index("export const meta") < text.index("// Version:")


def test_merge_bump_moves_a_plugin_manifest_version(tmp_path):
    manifest = tmp_path / "core/plugin.json"
    _plugin_manifest(manifest, "1.0.0")
    main_branch = _branch_with_edit(
        tmp_path, "core/plugin.json", lambda: manifest.write_text(
            manifest.read_text().replace("an invented mod", "an edited mod")
        ),
    )

    assert _merge_with_bump(tmp_path, main_branch, "core/plugin.json=minor") == 0
    text = manifest.read_text()
    assert '"version": "1.1.0",' in text
    assert '"1.0.0"' not in text
    assert "an edited mod" in text


def test_markers_reports_the_plugin_form(tmp_path, capsys):
    target = tmp_path / "plugin.json"
    _plugin_manifest(target, "2.3.4")

    assert commit_builder.main(["markers", str(target)]) == 0
    assert capsys.readouterr().out.strip("\n") == f"{target}: plugin line 3 semver 2.3.4"
