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
    _files_under,
    run,
)



# --- Task 1 (behaviour 7) — one tree per declared language, three outcomes -----------------------


def test_a_language_with_a_real_tree_is_copied(run):
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "main.py").is_file()
    assert (run.product_root() / "pkg.json").is_file()


def test_a_readme_only_language_is_skipped_and_reported_and_the_run_continues(run):
    run.project("example-product", languages="shellish, pylang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("shellish", readme_only=True)
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "shellish" in result.stdout
    assert "skipped" in result.stdout
    assert (run.product_root() / "main.py").is_file()
    assert not (run.product_root() / "README.md").exists()


def test_a_language_with_no_folder_at_all_is_fatal_naming_the_language_and_the_folder(run):
    run.project("example-product", languages="ghostlang", slug="examplepkg")
    run.sdd("products/thing")

    result = run("example-product")

    assert result.returncode != 0
    assert "ghostlang" in result.stderr
    assert str(run.templates_root / "ghostlang") in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_card_spelling_resolves_the_real_tree_lowercased(run):
    """The one case on this machine that can tell the case-fold from its absence.

    The volume is case-insensitive, so `<root>/Rust` and `<root>/rust` open the same directory
    whichever the code asks for and no placed file distinguishes them. What does distinguish them
    is the path the launcher says it looked for, which the refusal prints verbatim. Run against the
    pin's real templates root — the launcher enters the pin (Task 20) before this default is
    resolved, so what "real" means here is the pin's copy of the six trees, all lowercase, which
    is the string under test."""
    run.project("example-product", languages="Ghostlang", slug="examplepkg")
    run.sdd("products/thing")
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)

    result = run("example-product", use_env=env)

    assert result.returncode != 0
    assert "Ghostlang" in result.stderr, "the refusal must name the spelling the card used"
    assert str(run.core_dir / "templates" / "skeleton-templates" / "ghostlang") in result.stderr, (
        "the refusal must name the path actually looked for, and the lookup lowercases: the trees "
        "on disk are javascript, python, rust, shell, swift and typescript, while a card spells the "
        "language the way English does"
    )


def test_a_real_card_spelling_copies_the_real_tree(run):
    """The positive half, and the gap it closes: every other language case in this file runs
    against a fixture root of invented lowercase names — pylang, rustish, tslang, shellish, webby —
    so nothing here has ever asked a real tree for a real card's spelling. Dry run, because the
    product under tmp_path is not a git repo and the resolution is what is under test."""
    run.project("example-product", languages="Rust", slug="examplepkg")
    run.sdd("products/thing")
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)

    result = run("example-product", "--dry-run", use_env=env)

    assert result.returncode == 0, result.stderr
    for placed in ("Cargo.toml", "rustfmt.toml", "rust-toolchain.toml"):
        assert f"file: {placed}" in result.stdout, result.stdout


def test_a_real_swift_package_unit_places_the_real_tree_at_its_unit(run):
    """The Swift tree has no `package/` subtree, so a `package` unit resolves to the whole
    language tree and lands at the unit's path, with the token becoming the unit's name. Its two
    `.swiftpm` ignore entries are anchored by the slash in their middle, and the launcher re-anchors
    them under the unit; `/.build` was already rooted in the generated file, so it proves nothing on its own."""
    run.project("example-product", languages="Swift", slug="examplepkg")
    run.sdd(rows=(("shell", "app-mac"),), units=(("app-mac", "Swift", "package"),))
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)

    result = run("example-product", use_env=env)

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    for placed in ("Package.swift", ".swift-format", "Sources/Core/CoreError.swift"):
        assert (product / "app-mac" / placed).is_file(), placed
    assert 'name: "app-mac"' in (product / "app-mac/Package.swift").read_text()
    ignore = (product / ".gitignore").read_text().splitlines()
    for entry in (
        "/app-mac/.build",
        "/app-mac/.swiftpm/configuration/registries.json",
        "/app-mac/.swiftpm/xcode/package.xcworkspace/contents.xcworkspacedata",
    ):
        assert entry in ignore, ignore


def test_multiple_languages_some_copied_some_skipped(run):
    run.project("example-product", languages="shellish, pylang, tslang", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("shellish", readme_only=True)
    run.tree("pylang", files={"main.py": "print(1)\n"})
    run.tree("tslang", files={"main.ts": "export {};\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "main.py").is_file()
    assert (run.product_root() / "main.ts").is_file()
    assert "shellish" in result.stdout and "skipped" in result.stdout
