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



# --- Task 1 (behaviour 11) — one directory per part, from the SDD's parts table -------------------


def test_parts_table_rows_become_directories_holding_only_a_gitkeep(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd(
        "products/thing",
        rows=(("connect-unit", "src"), ("store-unit", "src/store")),
    )
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    connect = run.product_root() / "src" / "connect-unit"
    store = run.product_root() / "src" / "store" / "store-unit"
    # A part carries nothing but the marker — the code that fills it does not exist yet — and the
    # marker is what lets git hold the directory at all.
    assert [p.name for p in connect.iterdir()] == [".gitkeep"]
    assert [p.name for p in store.iterdir()] == [".gitkeep"]
    assert (connect / ".gitkeep").read_text() == ""


def test_a_part_directory_survives_a_commit(run):
    """The defect this marker exists for, proven against git rather than against the filesystem:
    the first two live runs created 21 part directories and git could see one of them."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})

    assert run("example-product").returncode == 0

    product = run.product_root()
    for args in (["init"], ["add", "-A"]):
        assert subprocess.run(["git", *args], cwd=product, capture_output=True).returncode == 0
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=product, capture_output=True, text=True
    ).stdout.split()

    assert "src/connect-unit/.gitkeep" in tracked


def test_a_part_directory_that_already_holds_content_gets_no_marker(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})
    part = run.product_root() / "src" / "connect-unit"
    part.mkdir(parents=True)
    (part / "keepme.txt").write_text("mine\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert not (part / ".gitkeep").exists()


def test_an_existing_but_empty_part_directory_gains_the_marker(run):
    """A product whose skeleton predates this behaviour is repaired by re-running, not by hand."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})
    (run.product_root() / "src" / "connect-unit").mkdir(parents=True)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "connect-unit" / ".gitkeep").is_file()


def test_a_part_directory_a_tree_writes_into_gets_no_marker(run):
    """The tree's own file is what git will hold, so a second marker beside it is noise."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"src/connect-unit/main.py": "print(1)\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    part = run.product_root() / "src" / "connect-unit"
    assert (part / "main.py").is_file()
    assert not (part / ".gitkeep").exists()


def test_the_marker_is_listed_under_dry_run_and_written_by_neither_mode_twice(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})

    planned = run("example-product", "--dry-run")
    assert planned.returncode == 0, planned.stderr
    assert "file: src/connect-unit/.gitkeep" in planned.stdout
    assert not run.product_root().exists() or not (
        run.product_root() / "src" / "connect-unit"
    ).exists()

    assert run("example-product").returncode == 0
    again = run("example-product", "--dry-run")

    assert again.returncode == 0, again.stderr
    assert "would create:\n" in again.stdout or "DRY RUN" in again.stdout
    assert "  file: " not in again.stdout
    assert "  dir: " not in again.stdout


def test_a_part_directory_nests_inside_a_location_the_copied_tree_already_established(run):
    run.project("example-product", languages="rustish", slug="myslug")
    run.sdd("products/thing", rows=(("connect-unit", "crates/__PROJECT__"),))
    run.tree("rustish", files={"crates/__PROJECT__/Cargo.toml": 'name = "__PROJECT__"\n'})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    part_dir = run.product_root() / "crates" / "myslug" / "connect-unit"
    assert part_dir.is_dir()
    assert (run.product_root() / "crates" / "myslug" / "Cargo.toml").is_file()
