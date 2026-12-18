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

from test_product_skeleton_commits import (
    _init_product_repo,
    _log,
)
from test_product_skeleton_shell_frame import (
    _real_root_env,
)
from test_product_skeleton_binary_crates import (
    _real_rust_product,
)
from test_product_skeleton_language_roots import (
    _root_binary_crate_table,
)
from test_product_skeleton_refusal_atomicity import (
    _sdd_path,
)
from test_product_skeleton_manifest import (
    _snapshot,
)
from test_product_skeleton import (
    run,
)



# --- a Rust binary crate unit at the product root is refused, through the real launcher -----------


def _assert_refused_at_the_product_root(result, shown_unit):
    assert result.returncode != 0, f"expected a refusal, got exit 0:\n{result.stdout}"
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    named = f"unit {shown_unit!r} has Kind 'binary crate' and is at the product root"
    assert named in result.stderr, result.stderr
    assert not [line for line in result.stdout.splitlines() if "file:" in line or "dir:" in line]


@pytest.mark.parametrize(
    "unit_cell,lives_in,shown_unit",
    [
        ("", None, ""),
        (".", None, "."),
        ("./.", None, "./."),
        # The `Lives in` column drops no trailing `/`, so the part writes the cell without it.
        ("./", ".", "."),
        ("/", "", ""),
    ],
    ids=["empty", "dot", "dot_slash_dot", "dot_slash", "slash"],
)
def test_a_root_binary_crate_unit_is_refused_and_nothing_is_written(
    run, unit_cell, lives_in, shown_unit
):
    _root_binary_crate_table(run, unit_cell, lives_in)
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, shown_unit)
    assert _snapshot(run.root) == before


def _root_binary_crate_refusal(run, shown_unit):
    """The whole of stderr when a Rust binary crate unit sits at the product root."""
    return (
        f"product-skeleton: {_sdd_path(run)}: unit {shown_unit!r} has Kind 'binary crate' and is "
        "at the product root — the Rust tree makes the root Cargo.toml the workspace's virtual "
        "manifest, with no [package] table, so no crate can be placed there and nothing was "
        "written. Move the unit, and the `Lives in` cell of each part that lives in it, to a path "
        "under crates/, and run again.\n"
    )


@pytest.mark.parametrize("unit_cell", ["", "."], ids=["empty", "dot"])
def test_a_root_binary_crate_refusal_is_the_change_texts_one_line(run, unit_cell):
    # The words are change_text.md's, verbatim, and the whole message is one line on stderr.
    _root_binary_crate_table(run, unit_cell)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0
    assert result.stderr == _root_binary_crate_refusal(run, unit_cell)


def test_a_root_binary_crate_unit_is_refused_whatever_case_the_card_spells_rust_in(run):
    _root_binary_crate_table(run, languages="rust")
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, "")
    assert _snapshot(run.root) == before


def test_a_root_binary_crate_unit_is_refused_under_dry_run(run):
    _root_binary_crate_table(run)
    before = _snapshot(run.root)

    result = run("example-product", "--dry-run", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, "")
    assert _snapshot(run.root) == before


def test_a_root_binary_crate_unit_is_refused_over_a_built_product(run):
    built = _real_rust_product(
        run, ("crates/demo", "Rust", "crate"), ("crates/demo-app", "Rust", "binary crate")
    )
    assert built.returncode == 0, built.stderr
    _root_binary_crate_table(run)
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, "")
    assert _snapshot(run.root) == before


def test_a_root_binary_crate_unit_on_its_own_repository_writes_no_gitattributes_and_no_commit(run):
    product = _init_product_repo(run)
    _root_binary_crate_table(run)
    head = _log(product, "%H")
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    _assert_refused_at_the_product_root(result, "")
    assert not (product / ".gitattributes").exists()
    assert _log(product, "%H") == head
    assert _snapshot(run.root) == before


def test_a_root_binary_crate_with_no_library_crate_is_refused(run):
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(rows=(("app", ""),), units=(("", "Rust", "binary crate"),))
    before = _snapshot(run.root)

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode != 0, result.stdout
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    assert "unit ''" in result.stderr
    assert _snapshot(run.root) == before


def test_a_binary_crate_unit_outside_crates_is_placed_whole(run):
    result = _real_rust_product(
        run, ("crates/demo", "Rust", "crate"), ("app", "Rust", "binary crate")
    )

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    manifest = tomllib.loads((product / "app/Cargo.toml").read_text())
    assert manifest["package"]["name"] == "app"
    assert list(manifest["dependencies"]) == ["demo", "anyhow"]
    assert manifest["dependencies"]["demo"] == {"path": "../crates/demo"}
    assert (product / "app/src/main.rs").is_file()


@pytest.mark.parametrize("has_sdd", [False, True], ids=["no_sdd", "parts_and_no_units_table"])
def test_a_rust_product_with_no_units_table_still_gets_both_crates(run, has_sdd):
    run.project("example-product", languages="Rust", slug="demo")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    if has_sdd:
        run.sdd(rows=(("reader", "crates/demo"),))

    result = run("example-product", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    for relpath in (
        "crates/demo/Cargo.toml",
        "crates/demo/src/lib.rs",
        "crates/demo/src/error.rs",
        "crates/demo-app/Cargo.toml",
        "crates/demo-app/src/main.rs",
    ):
        assert (product / relpath).is_file(), relpath
