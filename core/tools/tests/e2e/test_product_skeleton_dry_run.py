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
from test_product_skeleton_refusal_atomicity import (
    _fix_sdd_is_a_directory,
)



# --- Task 1 (behaviour 13) — --dry-run --------------------------------------------------------------


def test_dry_run_creates_nothing(run):
    run.happy("example-product", lang="pylang")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert not run.product_root().joinpath("main.py").exists()
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_dry_run_prints_every_file_and_every_directory_it_would_create(run):
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("connect-unit", "src"),))
    run.tree("pylang", files={"tests/e2e/probe.py": "pass\n", "pkg.json": '{"name": "__PROJECT__"}\n'})

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "DRY RUN" in result.stdout
    assert "file: pkg.json" in result.stdout
    assert "file: tests/e2e/probe.py" in result.stdout
    assert "dir: tests" in result.stdout
    assert "dir: tests/e2e" in result.stdout
    assert "dir: src/connect-unit" in result.stdout


@pytest.mark.parametrize(
    "break_it",
    [
        "bad_project",
        "path_shaped",
        "no_languages",
        "no_slug",
        "sdd_is_a_directory",
        "no_parts_table",
        "missing_language_folder",
    ],
)
def test_every_refusal_still_fires_under_dry_run(run, break_it):
    if break_it == "bad_project":
        result = run("nope", "--dry-run")
        assert "system/projects/nope/project.md" in result.stderr
    elif break_it == "path_shaped":
        result = run("some/path", "--dry-run")
        assert "looks like a path" in result.stderr
    elif break_it == "no_languages":
        run.project("example-product", languages=None)
        run.sdd("products/thing")
        result = run("example-product", "--dry-run")
        assert "Languages" in result.stderr
    elif break_it == "no_slug":
        run.project("example-product", languages="pylang", slug=None)
        run.sdd("products/thing")
        run.tree("pylang", files={"main.py": "print(1)\n"})
        result = run("example-product", "--dry-run")
        assert "Package slug" in result.stderr
    elif break_it == "sdd_is_a_directory":
        _fix_sdd_is_a_directory(run)
        result = run("example-product", "--dry-run")
        assert "a directory is here, not a file" in result.stderr
    elif break_it == "no_parts_table":
        run.project("example-product", languages="pylang")
        run.sdd("products/thing", no_table=True)
        result = run("example-product", "--dry-run")
        assert "parts table" in result.stderr
    elif break_it == "missing_language_folder":
        run.project("example-product", languages="ghostlang", slug="examplepkg")
        run.sdd("products/thing")
        result = run("example-product", "--dry-run")
        assert "ghostlang" in result.stderr

    assert result.returncode != 0
    assert not run.product_root().joinpath("main.py").exists()
