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
from test_product_skeleton_shell_frame import (
    _real_root_env,
)



# --- a units-table Rust product gets its binary crate, placed from the real Rust tree ------------


def _units_table_card(run, *units, languages="Rust", name="example-product", path="products/thing"):
    """A card with the slug `demo` and an SDD naming `units`, one part living at each."""
    run.project(name, product_path=path, languages=languages, slug="demo")
    run.sdd(
        path,
        rows=tuple((f"part-{index}", unit) for index, (unit, _language, _kind) in enumerate(units)),
        units=units,
    )


def _real_rust_product(run, *units, languages="Rust"):
    """A real run over the real templates, on a product whose SDD names `units`."""
    _units_table_card(run, *units, languages=languages)
    return run("example-product", use_env=_real_root_env(run))


def _binary_manifest(run):
    return tomllib.loads((run.product_root() / "crates/demo-app/Cargo.toml").read_text())


def test_a_units_table_binary_crate_depends_on_the_library_named_for_the_slug(run):
    result = _real_rust_product(
        run, ("crates/demo", "Rust", "crate"), ("crates/demo-app", "Rust", "binary crate")
    )

    assert result.returncode == 0, result.stderr
    product = run.product_root()
    assert _files_under(product / "crates/demo") == {
        "Cargo.toml", "src", "src/lib.rs", "src/error.rs", "src/error",
        "src/error/tests.rs",
    }
    assert _files_under(product / "crates/demo-app") == {"Cargo.toml", "src", "src/main.rs"}
    manifest = _binary_manifest(run)
    assert manifest["package"]["name"] == "demo-app"
    assert manifest["dependencies"]["demo"] == {"path": "../demo"}
    assert "Copied Rust binary crate at crates/demo-app tree.\n" in result.stdout


def test_a_units_table_binary_crate_depends_on_a_library_named_otherwise(run):
    result = _real_rust_product(
        run, ("crates/engine", "Rust", "crate"), ("crates/demo-app", "Rust", "binary crate")
    )

    assert result.returncode == 0, result.stderr
    assert _binary_manifest(run)["dependencies"]["engine"] == {"path": "../engine"}


def test_a_binary_crate_depends_on_every_rust_crate_unit_and_on_nothing_else_in_the_table(run):
    result = _real_rust_product(
        run,
        ("crates/core", "Rust", "crate"),
        ("crates/io", "Rust", "crate"),
        ("checks", "Rust", "directory"),
        ("app-ui", "TypeScript", "package"),
        ("crates/demo-app", "Rust", "binary crate"),
        languages="Rust, TypeScript",
    )

    assert result.returncode == 0, result.stderr
    dependencies = _binary_manifest(run)["dependencies"]
    assert list(dependencies) == ["core", "io", "anyhow"]
    assert dependencies["core"] == {"path": "../core"}
    assert dependencies["io"] == {"path": "../io"}


def test_a_binary_crate_lists_its_library_crates_in_table_order_not_by_name(run):
    """`core` before `io` is also the names' own order, so the case above cannot tell table order
    from a sorted one."""
    result = _real_rust_product(
        run,
        ("crates/io", "Rust", "crate"),
        ("crates/core", "Rust", "crate"),
        ("crates/demo-app", "Rust", "binary crate"),
    )

    assert result.returncode == 0, result.stderr
    assert list(_binary_manifest(run)["dependencies"]) == ["io", "core", "anyhow"]


def test_a_binary_crate_already_built_over_is_left_whole(run):
    main = run.product_root() / "crates/demo-app/src/main.rs"
    main.parent.mkdir(parents=True)
    main.write_text("fn main() {}\n")

    result = _real_rust_product(
        run, ("crates/demo", "Rust", "crate"), ("crates/demo-app", "Rust", "binary crate")
    )

    assert result.returncode == 0, result.stderr
    assert (
        "Rust frame at crates/demo-app: already built (crates/demo-app/src/main.rs is there)"
        in result.stdout
    )
    assert main.read_text() == "fn main() {}\n"
    assert not (run.product_root() / "crates/demo-app/Cargo.toml").exists()
    assert (run.product_root() / "crates/demo/src/lib.rs").is_file()
