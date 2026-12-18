"""Look up the referent a `--directional` line names, and word the refusal when it is missing.

The tree is read through a `ReferentTree`, handed in by the caller.

WHAT REFUSES, AND WHAT NEVER DOES

`commit_directional_refusal` returns the message to print, or `None` to proceed, in the house
shape of `staged_set_refusal` in `own_paths_commit.py`. A line `directional_referent` cannot
parse, or that carries no referent at all (`none`, or `Michi:`'s bare `aside:`), proceeds: there
is nothing to check. The message is built only for `MISSING`. `RESOLVES` and `UNCHECKABLE` both
proceed silently, per `commit_format.md`'s never-block rule: the check refuses a referent that IS
present and does NOT exist, never one it merely could not verify.

One shape is refused before any referent is read: a `Shukuba:` or `Finish-line:` line whose first
word is a reading (`progress:`, `aside:`) where the station or project belongs. `commit_format.md`
gives those two forms no state without a referent, only `Finish-line: none`, so the line is
malformed whatever the tree holds. `Michi: aside:` is the one reading that legally stands first,
and it is left alone.

WHERE A STATION MAY SIT

A `Shukuba:` token resolves when a `.md` file (never `README.md`) exists whose stem is the token, or
matches `<YYYY-MM-DD>_<token>`, under ANY project's `journey/shukuba/`: its root, its `trail/`, or
its `parked/`. Four facts the accept-set is built from; narrowing it back to the root folder alone
silently breaks the two commits this check exists not to break:

1. The station file moves BEFORE the builder is invoked for that commit. `shukuba-retire`
   `git mv`s the station to `trail/` and then calls the builder with
   `Shukuba: <YYYY-MM-DD>_<slug> — progress: reached, closed to trail`; `shukuba-park` does the
   same to `parked/`. A root-only check refuses every close and every park, the exact valid-commit
   rejection this check must not commit.
2. Read the tree, not the git index, and read it before staging. A newly opened station is written
   to disk and staged with `--add` in the same invocation (`shukuba-open`'s commit); at check time
   the file is on disk and not yet in the index.
3. Both slug spellings are in live use, a bare slug and the full `<date>_<slug>` stem.
   `commit_format.md` names the stem (2026-09-14); the bare slug stays accepted because the
   recipes and commits written before that ruling carry it.
4. `Shukuba:` never resolves against the instance router `system/shukuba/`. `commit_format.md`
   fixes it to a *project's* station; an instance-scoped commit takes `Michi:` instead, so that
   folder is never searched, deliberately.

The token is never used to build a path for a station. It is only compared against the set of
station stems actually found, built once per call. A token carrying `..` or `/` can never match
anything real and can never cause a read outside the tree. A station folder that exists and cannot
be listed holds no station, and the search goes on to the others.
"""

from __future__ import annotations

import re
from enum import Enum, auto
from pathlib import Path

from kensai.domain.commit_builder.directional_line import (
    directional_referent,
    unnamed_referent_refusal,
)
from kensai.ports.referent_tree import ReferentTree

# A declared Way in `system/michi.md` — `## Way N — <title>  (slug: `<slug>`)`,
# the whole shape `core/templates/michi_template.md` mandates, heading and
# all. The heading anchor is load-bearing, not decoration: that same template
# line spells the shape out literally, backticks included, inside a blockquote
# telling the reader what to write — and `spawn_satellite.py` stamps the
# template verbatim (substituting `<instance>` alone), so an unanchored
# pattern reads a fresh instance's placeholder as a declared Way called
# `<kebab-slug>` and turns "no Ways declared yet" into "every real referent is
# MISSING". Requiring the marker to sit on a heading line keeps a declaration
# distinct from prose, a blockquote, or an example that merely quotes one.
_MICHI_SLUG_RE = re.compile(r"^#{1,6} .*\(slug:\s*`([^`]+)`\)", re.MULTILINE)

# A station filename's `<YYYY-MM-DD>_<slug>` stem — the `Shukuba:` token
# `commit_format.md` names (2026-09-14). Commits written before carry the
# bare slug too, so `_resolve_shukuba` still accepts a matched stem's bare
# slug as well as the stem itself.
_DATED_STEM_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_(.+)$")

# Every folder a station file may legitimately sit in, relative to a
# project's `journey/shukuba/` — its own root (the open station), plus the
# two lifecycle folders a close (`shukuba-retire`) or a park
# (`shukuba-park`) moves it into.
_SHUKUBA_LIFECYCLE_SUBDIRS = ("", "trail", "parked")


class DirectionalResolution(Enum):
    """Whether a directional referent's token actually exists in the tree
    the commit lands in. A bare `Enum` — every member is only ever compared,
    never written out or read back — per this house's own Python convention
    for a closed value set (`conventions.md` § Constructs).

    `MISSING` is the only value a refusal may ever be built from
    (`commit_directional_refusal`). `UNCHECKABLE` means the check could not
    tell — no `system/projects/` (an external product repo, a repo with no
    kensaiapp structure at all) or a placeholder `system/michi.md` declaring
    no Ways yet — and a check that cannot tell is not a check that failed."""
    RESOLVES = auto()
    MISSING = auto()
    UNCHECKABLE = auto()


def _resolve_finish_line(repo: str, token: str, *, files: ReferentTree) -> DirectionalResolution:
    """Does `Finish-line: <token>` name a real project? `RESOLVES` when
    `<repo>/system/projects/<token>/finish_line.md` is a file; `UNCHECKABLE` when
    `<repo>/system/projects/` itself does not exist (an external product
    repo, or a tree with no kensaiapp structure — the referent cannot be
    checked, not "wrong"); `MISSING` otherwise — including the recorded
    incident this check exists for (`Agari: versioning`, as the trailer was then spelled, against
    a tree whose only project is `doctrine`).

    `token` is untrusted input (it rides in from a commit's own
    `--directional` string), so the candidate path is resolved and checked
    for containment inside `system/projects/` before anything is read — a
    `..` or an embedded `/` must never let this reach outside that
    directory, even when a file of the same name happens to sit there."""
    projects_root = Path(repo) / "system" / "projects"
    if not files.is_directory(projects_root):
        return DirectionalResolution.UNCHECKABLE
    projects_root = files.resolved(projects_root)
    candidate = files.resolved(projects_root / token / "finish_line.md")
    if projects_root not in candidate.parents:
        return DirectionalResolution.MISSING
    return (
        DirectionalResolution.RESOLVES
        if files.is_file(candidate)
        else DirectionalResolution.MISSING
    )


def _resolve_michi(repo: str, token: str, *, files: ReferentTree) -> DirectionalResolution:
    """Does `Michi: <token>` name a Way this instance has actually declared?
    `RESOLVES` when `<token>` appears as a `(slug: `<token>`)` marker on a
    **heading** line of `<repo>/system/michi.md`; `UNCHECKABLE` when the file
    is absent, or present but declares no Ways at all — the stamped
    placeholder included, since a fresh instance before `kensaiapp-michi` has
    run must not have every commit refused; `MISSING` when the file declares
    at least one real Way but not this one — including a token that appears
    only in the file's prose, or inside an example, with no heading
    declaration of its own."""
    michi_md = Path(repo) / "system" / "michi.md"
    try:
        text = files.read_text(michi_md)
    except OSError:
        return DirectionalResolution.UNCHECKABLE
    slugs = set(_MICHI_SLUG_RE.findall(text))
    if not slugs:
        return DirectionalResolution.UNCHECKABLE
    return (
        DirectionalResolution.RESOLVES
        if token in slugs
        else DirectionalResolution.MISSING
    )


def _resolve_shukuba(repo: str, token: str, *, files: ReferentTree) -> DirectionalResolution:
    """Does `Shukuba: <token>` name a real station of some project? `RESOLVES`
    when a `.md` file (never `README.md`) exists whose stem is `token`, or
    matches `<YYYY-MM-DD>_<token>`, under ANY project's `journey/shukuba/` —
    its root, its `trail/`, or its `parked/`. `<repo>/system/projects/`
    absent -> `UNCHECKABLE`; everything else -> `MISSING`. The module
    docstring gives the four facts the accept-set is built from."""
    projects_root = Path(repo) / "system" / "projects"
    if not files.is_directory(projects_root):
        return DirectionalResolution.UNCHECKABLE

    accepted: set[str] = set()
    for project_name in files.names(projects_root):
        project_dir = projects_root / project_name
        if not files.is_directory(project_dir):
            continue
        shukuba_root = project_dir / "journey" / "shukuba"
        for subdir in _SHUKUBA_LIFECYCLE_SUBDIRS:
            lifecycle_dir = shukuba_root / subdir if subdir else shukuba_root
            if not files.is_directory(lifecycle_dir):
                continue
            try:
                names = files.names(lifecycle_dir)
            except OSError:
                continue
            for name in names:
                if not name.endswith(".md") or name == "README.md":
                    continue
                stem = Path(name).stem
                accepted.add(stem)
                dated = _DATED_STEM_RE.match(stem)
                if dated:
                    accepted.add(dated.group(1))

    return (
        DirectionalResolution.RESOLVES
        if token in accepted
        else DirectionalResolution.MISSING
    )


def commit_directional_refusal(repo: str, directional: str, *, files: ReferentTree) -> str | None:
    """The message that refuses a `--directional` line whose referent is missing from the tree
    under `repo`, or `None` to proceed. The module docstring says what refuses and what never
    does."""
    unnamed = unnamed_referent_refusal(directional)
    if unnamed is not None:
        return unnamed
    parsed = directional_referent(directional)
    if parsed is None:
        return None
    form, token = parsed

    if form == "Finish-line":
        resolution = _resolve_finish_line(repo, token, files=files)
        searched = f"system/projects/{token}/finish_line.md"
        ways_out = (
            "Ways out: check the project name is spelled correctly, or use "
            "one of the names under system/projects/."
        )
    elif form == "Michi":
        resolution = _resolve_michi(repo, token, files=files)
        searched = f'system/michi.md, for a "(slug: `{token}`)" entry'
        ways_out = (
            "Ways out: check the slug is spelled correctly, or use one of "
            "the Ways declared in system/michi.md."
        )
    else:  # "Shukuba"
        resolution = _resolve_shukuba(repo, token, files=files)
        searched = (
            "every project's journey/shukuba/ (its open root), "
            "journey/shukuba/trail/, and journey/shukuba/parked/"
        )
        ways_out = (
            "Ways out: check the station slug is spelled correctly — "
            "trail/ and parked/ were searched too, so a genuinely closed "
            "or parked station should already have matched — or open the "
            "station first."
        )

    if resolution != DirectionalResolution.MISSING:
        return None

    return "\n".join([
        f"commit_builder: refusing to commit — {form}: {token!r} does not resolve.",
        f"Looked in {searched} — not found.",
        ways_out,
    ])
