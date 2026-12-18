"""What a two-letter `git status --porcelain` code says git holds uncommitted about a path.

WHY THIS EXISTS: the Behave starter's installer judged a checkout by these codes, and the piece sat
in a file over its size budget. It is lifted out unchanged so that file can shrink before the
command it runs is renamed. The installer imports it back.

Pure: it reads only the code it is handed.
"""

from __future__ import annotations


def _how(code: str) -> tuple[str, ...]:
    """What a two-letter porcelain status code says git holds uncommitted about a path."""
    if code == "??":
        return ("untracked",)
    if "U" in code or code in ("AA", "DD"):
        return ("unmerged",)
    staged, worktree = code[0], code[1]
    how = []
    if staged != " ":
        how.append("staged")
    if worktree in ("M", "T"):
        how.append("modified")
    if worktree == "D":
        how.append("deleted")
    return tuple(how)
