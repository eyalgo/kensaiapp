"""What the version resolvers' tests share: the real collaborators, and repository and pin fixtures.

`_real_git` and `_real_source_files` build the resolvers' real `git` and `files` on each call,
because the git adapter copies the environment when it is built.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pin
from kensai.adapters.filesystem import DiskFileSystem
from kensai.adapters.git import CommandLineGit
from kensai.adapters.pinned_source import ManifestPinnedSources
from kensai.adapters.process_runner import SubprocessRunner
from kensai.adapters.skill_folders import SkillPathFolders
from kensai.domain.commit_builder.version_source import SourceFiles
from test_commit_builder_support import _init_repo


def _real_git() -> CommandLineGit:
    program = Path(shutil.which("git") or "git")
    return CommandLineGit(runner=SubprocessRunner(), program=program, env=os.environ)


def _real_source_files() -> SourceFiles:
    return SourceFiles(
        disk=DiskFileSystem(), pins=ManifestPinnedSources(), skills=SkillPathFolders()
    )


def _init_pin_host(tmp_path: Path) -> Path:
    host = tmp_path / "host"
    host.mkdir()
    _init_repo(host)
    return host


def _pin_of(host: Path, tmp_path: Path) -> pin.Pin:
    pins_home = tmp_path / "pins"
    pins_home.mkdir()
    return pin.make(host, pins_home)


def _record_commit(made: pin.Pin, commit: str) -> None:
    """Rewrite the commit the pin `made` records of its host."""
    manifest = made.root / "pin.json"
    recorded = json.loads(manifest.read_text())
    recorded["source_head"] = commit
    manifest.write_text(json.dumps(recorded))


def _add_workflow_fixture(
    path: Path, name: str, version: str | None = "1.0.0", *, marker_above_meta: bool = False
) -> None:
    """Create and commit a `.claude/workflows/<name>.js` fixture — the shape
    `resolve_workflow_version` reads. `version=None` writes a workflow with no
    marker at all, for the unresolvable case. `marker_above_meta` writes the
    marker in the position `versioning.md` forbids, so a test can pin that the
    resolver reads it wherever it sits while the doctrine's placement rule is
    enforced by the workflow tests rather than by this reader."""
    wf_dir = path / ".claude" / "workflows"
    wf_dir.mkdir(parents=True, exist_ok=True)
    marker = f"// Version: {version}\n" if version is not None else ""
    meta = f"export const meta = {{ name: '{name}', description: 'fixture' }}\n"
    body = (marker + meta) if marker_above_meta else (meta + "\n" + marker)
    (wf_dir / f"{name}.js").write_text(body + "\nlog('fixture')\n")
    subprocess.run(
        ["git", "-C", str(path), "add", f".claude/workflows/{name}.js"],
        check=True, capture_output=True, text=True,
    )
    subprocess.run(
        ["git", "-C", str(path), "commit", "-q", "-m", f"fixture: add {name} workflow"],
        check=True, capture_output=True, text=True,
    )
