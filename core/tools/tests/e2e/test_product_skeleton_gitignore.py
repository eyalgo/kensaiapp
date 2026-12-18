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
    run,
)



# --- .gitignore is combined, not skipped ----------------------------------------------------------
#
# The one path where "never overwrites" would lose something the product needs. A tree's
# `.gitignore` is not a frame the product might already have its own version of — it is a list of
# what that language's toolchain generates, and a product that declares the language needs every
# entry of it whether or not it already has a file at that path. Measured 2026-09-03 on the first
# two live runs: one product gained Rust and was left with no `/target`, the other gained JavaScript
# and was left with no `node_modules/`. Both files were skipped correctly and both products were
# wrong.
#
# So `.gitignore` is combined: the product's own file is kept whole and the entries it lacks are
# appended. The owner's call, 2026-09-03.


def _gitignore(run):
    return (run.product_root() / ".gitignore").read_text()


def _write_product_gitignore(run, text):
    root = run.product_root()
    root.mkdir(parents=True, exist_ok=True)
    (root / ".gitignore").write_text(text)


def test_an_entry_the_products_own_gitignore_lacks_is_appended(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "/target" in _gitignore(run)


def test_the_products_own_gitignore_is_kept_whole_and_first(run):
    """Appended, never rewritten: the product's file is its own and this launcher adds to the end
    of it. A reader who knows their file must still recognise it afterwards."""
    original = "# mine\nnode_modules/\n.DS_Store\n"
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, original)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _gitignore(run).startswith(original)


def test_an_entry_the_product_already_has_is_not_duplicated(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\nnode_modules/\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _gitignore(run).count("node_modules/") == 1


def test_every_declared_language_contributes_its_missing_entries(run):
    """The live case: a product declaring two languages needs both toolchains' entries, and under
    the plain never-overwrite rule the second language's file was dropped entirely."""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={".gitignore": "node_modules/\n"})
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, ".DS_Store\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    text = _gitignore(run)
    assert "node_modules/" in text and "/target" in text


def test_a_comment_in_a_trees_gitignore_is_not_appended_as_an_entry(run):
    """Only entries carry over. The tree's own section headers describe that tree, not the product's
    file, and copying them in leaves a reader tracing a comment to a file they cannot see."""
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "# Build output\n\n/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "# Build output" not in _gitignore(run)
    assert "/target" in _gitignore(run)


def test_the_appended_block_says_where_the_entries_came_from(run):
    """A line that appears in someone's `.gitignore` without explanation is a line nobody dares
    delete. The block names the launcher and the language."""
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    text = _gitignore(run)
    assert "product-skeleton" in text
    assert "rustish" in text


def test_rerunning_appends_nothing_and_leaves_the_file_byte_identical(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    assert run("example-product").returncode == 0
    after_first = _gitignore(run)
    assert run("example-product").returncode == 0

    assert _gitignore(run) == after_first


def test_a_product_with_no_gitignore_gets_every_declared_languages_entries(run):
    """The same loss in the fresh case: the first tree placed its file and the second tree's was
    skipped as a collision, so a new product was short its second language's entries too."""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={".gitignore": "node_modules/\n"})
    run.tree("rustish", files={".gitignore": "/target\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    text = _gitignore(run)
    assert "node_modules/" in text and "/target" in text


def test_the_dry_run_names_the_entries_it_would_append_and_writes_nothing(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "node_modules/\n")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "/target" in result.stdout
    assert _gitignore(run) == "node_modules/\n"


def test_a_gitignore_needing_nothing_is_reported_as_needing_nothing(run):
    run.project("example-product", languages="rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("rustish", files={".gitignore": "/target\n"})
    _write_product_gitignore(run, "/target\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert ".gitignore" in result.stdout
    assert _gitignore(run) == "/target\n"
