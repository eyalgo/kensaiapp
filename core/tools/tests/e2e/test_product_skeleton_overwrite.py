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



# --- Task 1 (behaviour 12) — it never overwrites ---------------------------------------------------


def test_an_existing_file_is_not_overwritten_and_is_reported(run):
    run.happy("example-product", lang="pylang")
    run.product_root().mkdir(parents=True, exist_ok=True)
    (run.product_root() / "pkg.json").write_text('{"name": "already-here"}\n')

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "pkg.json").read_text() == '{"name": "already-here"}\n'
    assert "pkg.json" in result.stdout
    assert "already exists" in result.stdout


def test_an_existing_part_directory_is_not_disturbed_and_is_reported(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"main.py": "print(1)\n"})
    (run.product_root() / "src" / "connect-unit").mkdir(parents=True)
    (run.product_root() / "src" / "connect-unit" / "keepme.txt").write_text("mine\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "connect-unit" / "keepme.txt").is_file()
    assert "src/connect-unit" in result.stdout
    assert "already exists" in result.stdout


def test_rerunning_on_a_product_that_already_has_its_skeleton_is_safe(run):
    run.happy("example-product", lang="pylang")

    first = run("example-product")
    second = run("example-product")

    assert first.returncode == 0, first.stderr
    assert second.returncode == 0, second.stderr
    assert "already exists" in second.stdout


def test_a_second_trees_colliding_file_never_overwrites_the_first_trees(run):
    """Behaviour 12 states the invariant absolutely — *it never overwrites*. Two declared languages
    claiming the same product-root path is the ordinary multi-language case, not a defect. The first
    language declared on the card wins; the launcher must not silently replace what it has just
    written. (`.gitignore` is the one path this does not govern — see the combining section below,
    which is a deliberate exception rather than a hole in this invariant.)"""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={"shared.cfg": "from-js\n"})
    run.tree("rustish", files={"shared.cfg": "from-rust\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "shared.cfg").read_text() == "from-js\n"


def test_a_second_trees_colliding_file_is_reported_rather_than_dropped_in_silence(run):
    """Behaviour 12's second half — the launcher *must say what it skipped*. A file a later tree
    could not place is exactly that, so it is reported the same way an already-present one is."""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={"shared.cfg": "from-js\n"})
    run.tree("rustish", files={"shared.cfg": "from-rust\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "shared.cfg" in result.stdout
    assert "skipped" in result.stdout


def test_dry_run_lists_a_colliding_file_once_because_it_is_created_once(run):
    """Behaviour 13 — the listing is of what the run *would create*. One file is created, so it is
    listed once; listing it twice tells the reader two files land where one does."""
    run.project("example-product", languages="jslang, rustish", slug="examplepkg")
    run.sdd("products/thing")
    run.tree("jslang", files={"shared.cfg": "from-js\n"})
    run.tree("rustish", files={"shared.cfg": "from-rust\n"})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert result.stdout.count("file: shared.cfg") == 1
