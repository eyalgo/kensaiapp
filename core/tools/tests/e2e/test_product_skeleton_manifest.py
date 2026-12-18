"""Contract tests for `core/tools/kensai/entrypoints/product-skeleton/launcher.sh`.

**The model was the `seeds-from-product-docs` launcher**, read 2026-09-02 and removed 2026-09-25, for
the argument surface and card resolution this launcher shares with every sibling: `--instance-root`
first, one positional that is a PROJECT NAME (never a path — the shape check is the exact inverse
of the bare-word rule the `seeds-from-idea` launcher held until it was removed on 2026-10-24),
the project resolved through
`system/projects/<project>/project.md`, and its `Product path:` line read through the trailing HTML
comment exactly as every sibling reads it.

**The one design difference is the whole plan**
(`docs/proposals/product-skeleton-launcher/ad_hoc_plan.md`): every sibling launcher spawns a model
behind a fixed `claude --bg` prompt. This one spawns nothing. It reads the project's card and,
where the product has one, its settled `docs/SDD.md`, copies the language-and-kind trees under
`core/templates/skeleton-templates/` for the units the SDD's own § 3 table names, and exits. A
pre-units SDD retains the original language-root and part-directory behavior. No `claude`, no
`--agent`, no `--permission-mode`, no prompt, no completion watcher, no `--keep-awake`.

**A product with no `docs/SDD.md` is built from the card alone.** Each declared language's frame
lands at the folder the card's `Language roots:` names for it, or at the product root, and no part
directory is made. Only "nothing is at that path" counts as no SDD, and anything else there that
is not a file is refused.

**A product that is its own repository gets `CHANGELOG.md merge=union` in its root
`.gitattributes`.** A product inside the instance gets none, because the instance root's own
`.gitattributes` covers it.

**The templates root is overridable** via `LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT` — the same reason
`$WATCHER` is overridable on every sibling that spawns one: this suite builds its own fake trees
(the plan's own instruction, so the suite does not break every time a real tree changes) except in
the cases that read a real tree through the pin.

Isolation: the real script at its real location, an independent `tmp_path` tree standing in for a
whole instance (and its own fake skeleton-templates root, except in the cases that read a real tree
through the session pin).
"""


from __future__ import annotations
import ast
import hashlib
import io
import itertools
import json
import os
import re
import shlex
import subprocess
import tokenize
import tomllib
from pathlib import Path
import pytest
from test_support_python3_stub import python3_calls_outside_uv, python3_that_only_fails

from test_product_skeleton import (
    _SCRIPT,
)



# --- Task 3 — the manifest names the launcher and the trees --------------------------------------

_STRUCTURE_MAP = (
    Path(__file__).resolve().parents[3] / "doctrine" / "setup" / "kensaiapp_structure.md"
)


_SKELETON_FOLDER = "core/tools/kensai/entrypoints/product-skeleton"


def _section(heading: str) -> str:
    """One `###` section of the structure map, ending at the next heading of its level or above."""
    text = _STRUCTURE_MAP.read_text()
    start = text.index(heading)
    ends = (text.find(marker, start + 1) for marker in ("\n## ", "\n### "))
    return text[start : min(end for end in ends if end != -1)]


def _section_prose(heading: str) -> str:
    """A section's words on one line, so a sentence is found however the map wraps it."""
    return " ".join(_section(heading).split())


def test_the_manifest_names_the_new_launcher_within_its_section():
    section = _section("### Shared-tools layer")

    assert f"- `{_SKELETON_FOLDER}/launcher.sh` — `[create]`" in section
    assert "- `core/tools/tests/e2e/test_product_skeleton.py` — `[create]`" in section


def test_the_owner_run_section_names_the_launcher_that_left():
    section = _section_prose("### Owner-run launcher folder")

    assert "destination for every owner-run launcher but one" in section
    assert (
        "The one owner-run launcher that left this folder is the product-skeleton launcher, "
        f"now `{_SKELETON_FOLDER}/launcher.sh`"
    ) in section


def test_the_changelog_section_names_the_skeletons_external_products():
    section = _section_prose("### The changelog")

    assert "A product that is its own repository holds the rule" in section
    assert f"`{_SKELETON_FOLDER}/launcher.sh`" in section
    assert "inside the instance none, because the instance root's file already covers it" in section


def test_the_manifest_names_the_skeleton_templates_trees():
    section = _section("### Templates layer")

    assert "skeleton-templates" in section
    assert "shell" in section


def _substituted_token() -> str:
    """The token out of the launcher itself — `substitute()`'s own argument, so the two manifest
    rules below cannot both be updated to agree on a token the code does not use."""
    _, body = _halves()
    match = re.search(r"return text\.replace\(\"([^\"]+)\", package_slug\)", body)
    assert match, "launcher.sh's substitute() no longer reads `text.replace(\"<token>\", package_slug)`"
    return match.group(1)


def test_both_manifest_entries_name_the_token_the_launcher_actually_substitutes():
    """The one fact in those two entries a launcher change can silently invalidate, and it has:
    the placeholder was `<project>`, then `{{project}}`, then `__PROJECT__`, and each move left the
    manifest a revision behind while both tests above stayed green. They assert the sections exist;
    this asserts they are still true."""
    token = _substituted_token()

    for heading in ("### Shared-tools layer", "### Templates layer"):
        section = _section(heading)
        assert token in section, (
            f"{heading} does not name {token!r}, which is what "
            "`core/tools/kensai/entrypoints/product-skeleton/launcher.sh` substitutes today"
        )


# =====================================================================================
# The two absolutes — rules over every path, and the sweep the rules keep complete
# =====================================================================================
#
# `core/doctrine/engineering/testing_doctrine.md:75` — "Layers 1–5 prove behaviour for the
# paths a test happened to walk. Layer 6 proves a property over *every* path... A guarantee
# stated as an absolute ("never writes", "never executes") wants a layer-6 rule, not only a
# layer-5 test."
#
# This launcher states exactly two absolutes: it CREATES NOTHING WHEN IT REFUSES, and it
# SPAWNS NO MODEL. An independent audit broke both on purpose and the suite stayed green at
# 58 passed — mutations M6 and M13 in
# `system/projects/launchers/docs/skeleton-branch-audit-launcher/delegate-report.md` (F1, F4).
# Both were covered only by cases someone had thought of, which is what an absolute cannot be.
#
# So each absolute gets a RULE — a property of the launcher's own structure that holds for
# every path, including a refusal added next year — and, where a rule cannot reach (a spelling
# no list enumerates, a process that only exists at runtime), an EFFECT check that watches the
# behaviour rather than the text. The per-case sweep below is still layer 5, but its
# completeness is enforced by a rule: a new `die` in the launcher with no case in the sweep
# turns the suite red.
#
# Every check here was proved to discriminate by mutation; the mutations and their results are
# in `system/projects/launchers/docs/launcher-absolutes-guarded/delegate-report.md`.

_HEREDOC_RE = re.compile(
    r"^\"\$CORE_DIR/tools/locked_python.sh\" - .*<<'PYEOF'\n(?P<body>.*?)\n^PYEOF$",
    re.MULTILINE | re.DOTALL,
)


def _halves() -> tuple[str, str]:
    """`(bash_half, python_half)`. Fails closed: every rule below is stated in terms of this
    boundary, so if the launcher stops embedding its Python in a `<<'PYEOF'` heredoc the rules
    must be re-derived rather than quietly go on passing over a file they can no longer read."""
    text = _SCRIPT.read_text()
    match = _HEREDOC_RE.search(text)
    assert match, (
        "launcher.sh no longer embeds its Python half in a `locked_python.sh - ... <<'PYEOF'` "
        "heredoc. "
        "Every rule in this section reads the two halves through that boundary — re-derive them "
        "against the new shape rather than deleting this assertion."
    )
    return text[: match.start()], match.group("body")


def _bash_code_lines() -> list[tuple[int, str]]:
    """Executable bash lines, numbered from 1 of launcher.sh, with whole-line and trailing
    ` #` comments removed — the header block is prose that names `claude --bg` and
    would trip every rule below on its own."""
    bash, _ = _halves()
    out = []
    for lineno, line in enumerate(bash.splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        out.append((lineno, re.sub(r"\s#.*$", "", line)))
    return out


def _python_tree():
    """`(tree, parents)` for the embedded Python. The ordering rule below is only sound for
    calls at module level and outside a loop, so it establishes both rather than assuming
    them — which needs the parent links."""
    _, body = _halves()
    tree = ast.parse(body)
    parents = {child: node for node in ast.walk(tree) for child in ast.iter_child_nodes(node)}
    return tree, parents


def _in_function(node, parents) -> str | None:
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node.name
        if isinstance(node, ast.Lambda):
            return "<lambda>"
    return None


def _enclosing_loops(node, parents) -> list:
    loops = []
    while node in parents:
        node = parents[node]
        if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
            loops.append(node)
    return loops


def _die_calls(tree) -> list:
    return [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "die"
    ]


# Python's filesystem-mutation surface, split by how it is spelled. Qualified: `os.rename`.
# Unqualified: `fh.write`, `path.mkdir` — deliberately narrower, because `str.replace` and
# `list.remove` share names with `os.replace` and `os.remove` and are not writes.
_QUALIFIED_WRITE_FUNCS = frozenset(
    """makedirs mkdir rename renames replace remove removedirs unlink rmdir symlink link
    truncate chmod chown utime mknod copy copy2 copyfile copytree copymode copystat move
    rmtree make_archive unpack_archive write writelines""".split()
)
_UNQUALIFIED_WRITE_METHODS = frozenset(
    """write writelines write_text write_bytes touch mkdir makedirs unlink rmdir rename
    symlink_to hardlink_to""".split()
)
_WRITE_MODULES = frozenset({"os", "shutil", "pathlib", "tempfile"})


def _is_std_stream(node) -> bool:
    """`sys.stderr.write(...)` is output, not a write to the disk."""
    return isinstance(node, ast.Attribute) and node.attr in ("stdout", "stderr")


def _python_write_sites(tree) -> list[tuple[int, str, object]]:
    """`(lineno, what, node)` for every call in the embedded Python that can touch the disk."""
    sites = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Attribute):
            base = func.value.id if isinstance(func.value, ast.Name) else None
            if base in _WRITE_MODULES and func.attr in _QUALIFIED_WRITE_FUNCS:
                sites.append((node.lineno, f"{base}.{func.attr}", node))
            elif (
                base not in _WRITE_MODULES
                and func.attr in _UNQUALIFIED_WRITE_METHODS
                and not _is_std_stream(func.value)
            ):
                sites.append((node.lineno, f".{func.attr}", node))
        elif isinstance(func, ast.Name) and func.id == "open":
            mode = None
            if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
                mode = node.args[1].value
            for kw in node.keywords:
                if kw.arg == "mode" and isinstance(kw.value, ast.Constant):
                    mode = kw.value.value
            if isinstance(mode, str) and set(mode) & set("wax+"):
                sites.append((node.lineno, f"open(mode={mode!r})", node))
    return sites


class _RefusalSite:
    """One `die` call in the launcher, and the literal fragments of its message — the parts a
    run actually prints, with every interpolated value removed."""

    def __init__(self, origin: str, lineno: int, chunks: tuple[str, ...]):
        self.origin = origin
        self.lineno = lineno
        self.chunks = chunks

    @property
    def key(self):
        return (self.origin, self.lineno)

    def __repr__(self):
        longest = max(self.chunks, key=len) if self.chunks else ""
        return f"{self.origin} die at line {self.lineno}: {longest.strip()[:70]!r}"


def _refusal_sites() -> list[_RefusalSite]:
    """Every refusal the launcher can raise, read out of the launcher rather than listed here —
    which is the whole point: a refusal added later appears in this list on its own."""
    bash, body = _halves()
    sites = []

    for match in re.finditer(r'die\s+"((?:[^"\\]|\\.)*)"', bash, re.DOTALL):
        chunks = tuple(
            c for c in re.split(r"\$\{?[A-Za-z_][A-Za-z0-9_]*\}?", match.group(1)) if c.strip()
        )
        sites.append(_RefusalSite("bash", bash[: match.start()].count("\n") + 1, chunks))

    tree, _parents = _python_tree()
    for node in _die_calls(tree):
        if not node.args:
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
            chunks = (arg.value,)
        elif isinstance(arg, ast.JoinedStr):
            chunks = tuple(
                v.value for v in arg.values if isinstance(v, ast.Constant) and isinstance(v.value, str)
            )
        else:
            chunks = ()
        sites.append(_RefusalSite("python", node.lineno, chunks))

    return sites


def _snapshot(root: Path) -> dict[str, str]:
    """Every path under `root`, files by content hash — so "created nothing" also covers
    "changed nothing", and covers it everywhere in the fixture world rather than only inside
    the product root. A file the run's user cannot read has no hash to take, so its mode, size
    and modification time stand for it."""
    out = {}
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        if path.is_symlink():
            out[rel] = "symlink:" + os.readlink(path)
        elif path.is_dir():
            out[rel] = "dir"
        elif os.access(path, os.R_OK):
            out[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            held = path.lstat()
            out[rel] = f"unreadable:{held.st_mode}:{held.st_size}:{held.st_mtime_ns}"
    return out
