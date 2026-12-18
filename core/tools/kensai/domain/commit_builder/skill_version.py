"""skill_version.py — the `Skill-Version:` trailer value a producing skill earns.

The value is `<name>@<semver> <sha>`. It is placed by `build_message`, which stays pure; the file
and git work is this module's, done through the ports it is handed. The name is supplied
explicitly (`--skill <name>`) and only explicitly: the former derivation from the actor was
retired on 2026-07-24, because it inferred what skill produced the output from who committed.

`skill_repo` is the repo that holds the skill source, the kensaiapp instance repo, and not the
commit-target repo: an external product's repo holds no skill source at all, so passing it would
silently resolve to None. The skill's folder is the one `SkillFolders` answers, flat or grouped,
never a hand-built `.claude/skills/<name>` literal. The sha is the full id of the last commit
that touched the folder, never the id of `HEAD`, which moves on every commit and carries no
drift signal. The trailer is best-effort provenance, so every gap is None and nothing raises.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.commit_builder.version_source import (
    SourceFiles,
    frontmatter_version,
    pinned_last_commit,
)
from kensai.ports.git import Git

__all__ = ["resolve_skill_version"]


def resolve_skill_version(
    skill_repo: str, skill_name: str | None = None, *, git: Git, files: SourceFiles
) -> str | None:
    """The skill's `<name>@<semver> <sha>`, or None.

    None on: no explicit `skill_name`; a name that resolves to no folder or to more than one; a
    `SKILL.md` that is absent or declares no version; a folder no commit holds; or a git that
    could not answer.
    """
    if skill_name is None:
        return None
    root = Path(skill_repo)
    folder = files.skills.folder(root, skill_name)
    if folder is None:
        return None
    semver = frontmatter_version(root / folder / "SKILL.md", disk=files.disk)
    if semver is None:
        return None
    sha = pinned_last_commit(root, folder.as_posix() + "/", git=git, files=files)
    if sha is None:
        return None
    return f"{skill_name}@{semver} {sha}"
