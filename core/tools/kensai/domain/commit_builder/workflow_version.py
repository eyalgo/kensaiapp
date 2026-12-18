"""workflow_version.py — the `Workflow-Version:` trailer value a saved workflow earns.

The value is `<name>@<semver> <sha>`. A workflow may hold the load-bearing half of a capability,
a turn loop, a closure rule or a report derivation, and a commit could name the skill and the
prompt while saying nothing about the component that drove the run. The name is supplied
explicitly (`--workflow <name>`), and nothing is inferred from the actor.

It takes a name, not a path: `.claude/workflows/<name>.js` is the one location a saved workflow
lives in, and `workflow_repo` is the instance repo and not the commit target, because an external
product repo holds no workflow source. A workflow has no frontmatter, so its version is a
`// Version: x.y.z` comment that `versioning.md` puts below the `meta` block. The file is scanned
whole and the first whole-line match wins, which makes a stray mention in a later comment
harmless. Git is asked of the folder given, at `HEAD`, and never for the pin, so a workflow named
under a pin gives no value. Every gap is None and nothing raises.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.commit_builder.version_patterns import WORKFLOW_VERSION
from kensai.domain.commit_builder.version_source import SourceFiles, last_commit
from kensai.ports.filesystem import FileSystem
from kensai.ports.git import Git

__all__ = ["resolve_workflow_version"]


def _comment_marker_version(path: Path, *, disk: FileSystem) -> str | None:
    """The `// Version: x.y.z` marker's value, or None for a file absent, unreadable or unmarked."""
    try:
        lines = disk.read(path).splitlines()
    except OSError:
        return None
    for line in lines:
        match = WORKFLOW_VERSION.match(line)
        if match:
            return match.group(1)
    return None


def resolve_workflow_version(
    workflow_repo: str, workflow_name: str | None = None, *, git: Git, files: SourceFiles
) -> str | None:
    """The workflow's `<name>@<semver> <sha>`, or None.

    None on: no explicit `workflow_name`; a file that is absent or carries no marker; a file no
    commit holds; or a git that could not answer.
    """
    if workflow_name is None:
        return None
    root = Path(workflow_repo)
    # Joined part by part, so a name starting with `/` stays a path from the root of the disk and
    # never reads as the workflow of that name.
    script = root / ".claude" / "workflows" / f"{workflow_name}.js"
    semver = _comment_marker_version(script, disk=files.disk)
    if semver is None:
        return None
    sha = last_commit(root, f".claude/workflows/{workflow_name}.js", revision="HEAD", git=git)
    if sha is None:
        return None
    return f"{workflow_name}@{semver} {sha}"
