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



# --- characterization: the bare-path refusals no test reached (refactor sweep, 2026-09-23) ------
# The Lives in refusal is covered above; the same bare-path rule also guards a Language roots
# destination and a units-table path, and nothing exercised either. These pin today's refusal
# for each, on both halves of the rule: a path the pattern rejects, and one that climbs out.


@pytest.mark.parametrize("dest", ["../out", "ui dir"])
def test_a_language_root_that_is_not_a_bare_path_is_refused(run, dest):
    run.project("example-product", languages="tslang", slug="examplepkg", roots=f"tslang={dest}")
    run.sdd("products/thing")
    run.tree("tslang", files={"package.json": "{}\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert "Language roots" in result.stderr
    assert "not a bare product-root-relative path" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


@pytest.mark.parametrize("unit", ["../escape", "crates/a b"])
def test_a_units_table_path_that_is_not_a_bare_path_is_refused(run, unit):
    run.project("example-product", languages="Rust", slug="example-product")
    # The parts row stays bare so the Lives in refusal does not fire first; the unit row alone is bad.
    run.sdd(rows=(("reader", "crates/reader"),), units=((unit, "Rust", "crate"),))
    run.tree("rust/crate", files={"Cargo.toml": "__UNIT__\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert f"unit path {unit!r} must be bare and relative to the product root" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_product_skeleton_runs_no_python3(run, tmp_path):
    run.project("example-product", languages="Shell", slug="example-product")
    run.sdd(
        rows=(("acceptance", "checks"),),
        units=(("checks", "Shell", "directory"),),
    )
    run.tree("shell", files={"tests/unit/test_the_harness_runs.sh": "exit 0\n"})
    path, marker = python3_that_only_fails(tmp_path, run.env["PATH"])
    run.env["PATH"] = path

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "checks").is_dir()
    assert python3_calls_outside_uv(marker) == []
