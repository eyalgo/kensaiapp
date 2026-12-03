"""What a skeleton frame places: which tree a unit takes, and what that tree puts in the product.

The planner is handed everything it reads (`SkeletonSources`) and returns what one frame would
place. It writes nothing and refuses no product: the launcher that calls it folds each `Frame` into
the run's own plan and raises its own refusals. The one thing it raises, `FrameShapeError`, is a
defect in a tree of ours that it cannot rewrite. The union rule's text decision sits here too: what
an external product's `.gitattributes` must hold.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass
from enum import Enum

from kensai.ports.skeleton_sources import SkeletonSources

__all__ = [
    "BINARY_LIBRARY_DEPENDENCY_LINE",
    "UNION_COMMENT",
    "UNION_RULE",
    "Frame",
    "FrameOutcome",
    "FramePlanner",
    "FrameShapeError",
    "UnitKind",
    "legacy_binary_crate_tree",
    "legacy_crate_tree",
    "reanchor_gitignore",
    "union_rule_text",
]

UNION_RULE = "CHANGELOG.md merge=union"
UNION_COMMENT = "# Added by the product-skeleton launcher — every changelog merges by union"

_PROJECT_TOKEN = "__PROJECT__"
_UNIT_TOKEN = "__UNIT__"
_BINARY_CRATE_TOKEN = f"{_PROJECT_TOKEN}-app"

# The binary crate frame's dependency on the frame's own library crate, exactly as the template
# holds it before substitution. At a unit, one line per library unit takes its place.
BINARY_LIBRARY_DEPENDENCY_LINE = f'{_PROJECT_TOKEN} = {{ path = "../{_PROJECT_TOKEN}" }}'

_MANIFEST = "Cargo.toml"
_GITIGNORE = ".gitignore"
_GITKEEP = ".gitkeep"
_TREE_README = "README.md"


class UnitKind(str, Enum):
    """The values the SDD's units table may carry in its Kind column."""

    CRATE = "crate"
    BINARY_CRATE = "binary crate"
    PACKAGE = "package"
    MODULE_ROOT = "module root"
    DIRECTORY = "directory"


class FrameShapeError(ValueError):
    """A tree of ours lacks the line the planner rewrites. No product can cause it. The launcher
    converts it to `die()`."""


class FrameOutcome(str, Enum):
    SKIP = "skip"
    BUILT = "built"
    COPY = "copy"


@dataclass(frozen=True)
class Frame:
    """What one tree, placed at one spot, puts in the product.

    `outcome` is `SKIP` (the tree holds only its README), `BUILT` (the product already holds one
    of the frame's files) or `COPY`. `files` pairs each product-relative path with its substituted
    text, in sorted source order, `.gitignore` left out; `gitignore` is that file's text,
    substituted and re-anchored under the destination. `built` names the frame's files already in
    the product, in planned order, a `.gitkeep` never among them.
    """

    outcome: FrameOutcome
    files: tuple[tuple[str, str], ...]
    gitignore: str | None
    built: tuple[str, ...]


class FramePlanner:
    def __init__(self, *, sources: SkeletonSources, package_slug: str) -> None:
        self._sources = sources
        self._package_slug = package_slug

    def tree_for(self, language: str, kind: UnitKind) -> str:
        """The tree a unit of `kind` takes, relative to the templates root. When none is there,
        the scoped path, which the caller refuses naming it."""
        scoped = f"{language.lower()}/{kind.value}"
        if self._sources.template_is_directory(scoped):
            return scoped
        fallback = _unscoped_tree(language, kind)
        if fallback is not None and self._sources.template_is_directory(fallback):
            return fallback
        return scoped

    def plan(
        self,
        tree: str,
        language: str,
        *,
        destination: str = "",
        unit_path: str | None = None,
        exclude_top: tuple[str, ...] = (),
    ) -> Frame:
        """The frame `tree` places under `destination`, leaving out the top directories named in
        `exclude_top`. `unit_path` names the unit the tree is placed at, when it is one."""
        sources = {
            rel: text
            for rel, text in self._tree_sources(tree).items()
            if not _is_under(rel, exclude_top)
        }
        return self._frame(sources, self._token_values(tree, language, unit_path), destination)

    def plan_binary_crate(
        self, tree: str, language: str, *, unit_path: str, library_units: tuple[str, ...]
    ) -> Frame:
        """The binary crate frame `tree` places at `unit_path`, its manifest depending on each of
        `library_units`, in the order given, in place of the frame's one library dependency.

        Raises `FrameShapeError` when the tree's manifest does not hold that dependency line.
        """
        sources = self._tree_sources(tree)
        lines = sources.get(_MANIFEST, "").split("\n")
        if BINARY_LIBRARY_DEPENDENCY_LINE not in lines:
            raise FrameShapeError(
                f"the {language} tree {tree!r} has no {_MANIFEST} holding the line "
                f"{BINARY_LIBRARY_DEPENDENCY_LINE!r}"
            )
        at = lines.index(BINARY_LIBRARY_DEPENDENCY_LINE)
        dependencies = [self._path_dependency(unit_path, library) for library in library_units]
        lines[at : at + 1] = dependencies
        sources[_MANIFEST] = "\n".join(lines)
        unit_name = self._unit_name(unit_path)
        # The binary's own token holds the project token, so it is replaced first.
        tokens = (
            (_BINARY_CRATE_TOKEN, unit_name),
            (_PROJECT_TOKEN, self._package_slug),
            (_UNIT_TOKEN, unit_name),
        )
        return self._frame(sources, tokens, unit_path)

    def _tree_sources(self, tree: str) -> dict[str, str]:
        """The files `tree` places: all of it but its own README."""
        return {
            rel: text
            for rel, text in self._sources.template_tree(tree).items()
            if rel != _TREE_README
        }

    def _frame(
        self, sources: dict[str, str], tokens: tuple[tuple[str, str], ...], destination: str
    ) -> Frame:
        if not sources:
            return Frame(FrameOutcome.SKIP, (), None, ())
        files: list[tuple[str, str]] = []
        gitignore = None
        for rel in sorted(sources):
            path = _substitute(rel, tokens)
            text = _substitute(sources[rel], tokens)
            if path == _GITIGNORE:
                gitignore = reanchor_gitignore(text, destination)
                continue
            files.append((f"{destination}/{path}" if destination else path, text))
        # A frame is placed whole or not at all: one of its files already in the product means the
        # frame was placed before or code was built over it, and the rest of it would land inside
        # that code. A `.gitkeep` is not evidence: several trees ship the same one, so another
        # language's frame at the same root would make this one look built.
        built = tuple(
            path
            for path, _text in files
            if posixpath.basename(path) != _GITKEEP and self._sources.product_has(path)
        )
        outcome = FrameOutcome.BUILT if built else FrameOutcome.COPY
        return Frame(outcome, tuple(files), gitignore, built)

    def _unit_name(self, unit_path: str) -> str:
        """The unit's last path segment, or the card's slug where the unit is the product root."""
        return posixpath.basename(unit_path.rstrip("/")) or self._package_slug

    def _path_dependency(self, unit_path: str, library_unit: str) -> str:
        """The manifest line by which the crate at `unit_path` depends on the one at
        `library_unit`."""
        # Both are rooted at `/`, the product root: `relpath` refuses an empty path, and reads
        # the working directory for a relative one.
        relative = posixpath.relpath(f"/{library_unit}", f"/{unit_path}")
        return f'{self._unit_name(library_unit)} = {{ path = "{relative}" }}'

    def _token_values(
        self, tree: str, language: str, unit_path: str | None
    ) -> tuple[tuple[str, str], ...]:
        """Each token with the value it takes in this tree, in the order they are replaced."""
        if unit_path is None:
            return ((_PROJECT_TOKEN, self._package_slug),)
        unit_name = self._unit_name(unit_path)
        legacy_unit_tree = tree == language.lower() or posixpath.basename(tree) == _PROJECT_TOKEN
        project_value = unit_name if legacy_unit_tree else self._package_slug
        return ((_PROJECT_TOKEN, project_value), (_UNIT_TOKEN, unit_name))


def legacy_crate_tree(language: str) -> str:
    """The tree a `crate` unit takes when the language has no `crate` kind tree.

    The path is relative to the templates root.
    """
    return f"{language.lower()}/crates/{_PROJECT_TOKEN}"


def legacy_binary_crate_tree(language: str) -> str:
    """The tree a `binary crate` unit takes when the language has no `binary crate` kind tree.

    The path is relative to the templates root.
    """
    return f"{language.lower()}/crates/{_BINARY_CRATE_TOKEN}"


def _unscoped_tree(language: str, kind: UnitKind) -> str | None:
    """The tree a unit of `kind` falls back to when the language has no tree of that kind."""
    if kind is UnitKind.CRATE:
        return legacy_crate_tree(language)
    if kind is UnitKind.BINARY_CRATE:
        return legacy_binary_crate_tree(language)
    if kind is UnitKind.PACKAGE:
        return language.lower()
    return None


def _is_under(rel: str, top_directories: tuple[str, ...]) -> bool:
    top, separator, _rest = rel.partition("/")
    return bool(separator) and top in top_directories


def _substitute(text: str, tokens: tuple[tuple[str, str], ...]) -> str:
    for token, value in tokens:
        text = text.replace(token, value)
    return text


def reanchor_gitignore(text: str, lang_root: str) -> str:
    """Move a tree's ANCHORED ignore patterns under `lang_root`.

    The `.gitignore` of each tree that carries one is merged into ONE file at the product root, and
    that keeps working unchanged for an ordinary pattern: git matches a pattern containing no
    slash, or only a trailing one, at any depth — so `node_modules/` in the root file covers
    `ui/node_modules/` with nothing done to it.

    A slash anywhere but the end is the exception. "If there is a separator at the beginning or
    middle (or both) of the pattern, then the pattern is relative to the directory level of the
    particular .gitignore file itself" (git-scm.com/docs/gitignore). So `/target` written for a Rust
    tree rooted at `ui/` would ignore `<product>/target` — a path nothing writes — and leave
    `<product>/ui/target` tracked, and `gen/out` does the same with no leading slash to show it.
    Both become `/ui/...`. A `**/` pattern is left alone: it matches at any depth already.

    A negation keeps its `!` and is re-anchored on the pattern behind it, since `!/build` is the
    same kind of anchored path. A comment and a blank line pass through untouched.
    """
    if not lang_root:
        return text
    out = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            out.append(line)
            continue
        negated = stripped.startswith("!")
        body = stripped[1:] if negated else stripped
        if "/" in body.rstrip("/") and not body.startswith("**/"):
            body = f"/{lang_root}/{body.lstrip('/')}"
            out.append(f"!{body}" if negated else body)
        else:
            out.append(line)
    return "\n".join(out)


def union_rule_text(existing: str | None) -> str | None:
    """The text a `.gitattributes` must hold, given the text it holds now (`None` when there is no
    file). `None` when it already holds the rule, so the file is left as it is.

    `existing` is kept whole and first, its line ends untouched. A line holds the rule only when it
    is the rule once its surrounding whitespace is removed, so a comment never does. A line ends at
    a newline alone, as git reads the file: `splitlines` would also break inside a comment at a
    separator git does not know, and read the rest of that comment as the rule.
    """
    text = existing or ""
    if any(line.strip() == UNION_RULE for line in text.split("\n")):
        return None
    if text and not text.endswith("\n"):
        text += "\n"
    return f"{text}{UNION_COMMENT}\n{UNION_RULE}\n"
