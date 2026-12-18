"""prompt_version.py — the `Prompt-Version:` trailer value a prompt a session read earns.

The value is `<name>@<semver> <sha>`. It is the sibling of the skill's, and the answer to the
case that one cannot cover: a prompt has no `SKILL.md`, so a run that followed it would commit
indistinguishably from a hand-authored one. The name is supplied explicitly (`--prompt <name>`),
and nothing is inferred from the actor.

It takes a name, not a path. A bare `<name>` is `core/prompts/<name>.md`, and `<skill>/<prompt>`
is that skill's own `prompts/<prompt>.md`, the skill's folder being the one `SkillFolders`
answers. The satellites carry no `core/` of their own and resolve `<CORE>` to this instance's, so
a name has exactly one resolution from anywhere. `prompt_repo` is the instance repo and not the
commit target, because an external product repo holds no prompt source. Every prompt carries a
frontmatter version, read as a skill's is. The sha is the full id of the last commit that touched
the file, never the id of `HEAD`. Every gap is None and nothing raises.
"""

from __future__ import annotations

from pathlib import Path

from kensai.domain.commit_builder.version_source import (
    SourceFiles,
    frontmatter_version,
    pinned_last_commit,
)
from kensai.ports.git import Git

__all__ = ["resolve_prompt_version"]


def resolve_prompt_version(
    prompt_repo: str, prompt_name: str | None = None, *, git: Git, files: SourceFiles
) -> str | None:
    """The prompt's `<name>@<semver> <sha>`, or None.

    None on: no explicit `prompt_name`; a name with an empty or nested prompt part; a skill that
    resolves to no folder or to more than one; a file that is absent or declares no version; a
    file no commit holds; or a git that could not answer.
    """
    if prompt_name is None:
        return None
    root = Path(prompt_repo)
    if "/" in prompt_name:
        skill_name, _, prompt = prompt_name.partition("/")
        if not prompt or "/" in prompt:
            return None
        folder = files.skills.folder(root, skill_name)
        if folder is None:
            return None
        relative = folder / "prompts" / f"{prompt}.md"
    else:
        relative = Path("core") / "prompts" / f"{prompt_name}.md"
    semver = frontmatter_version(root / relative, disk=files.disk)
    if semver is None:
        return None
    sha = pinned_last_commit(root, relative.as_posix(), git=git, files=files)
    if sha is None:
        return None
    return f"{prompt_name}@{semver} {sha}"
