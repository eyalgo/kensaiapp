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
    _units_table_card,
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



# --- a Rust crate at the root, and a unit cell ending in `.`, are refused, through the launcher ---


def _assert_refused(result, *fragments):
    assert result.returncode != 0, f"expected a refusal, got exit 0:\n{result.stdout}"
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    for fragment in fragments:
        assert fragment in result.stderr, result.stderr
    assert not [line for line in result.stdout.splitlines() if "file:" in line or "dir:" in line]


def _assert_refused_with_nothing_written(run, *fragments, argv=("example-product",)):
    before = _snapshot(run.root)

    result = run(*argv, use_env=_real_root_env(run))

    _assert_refused(result, *fragments)
    assert _snapshot(run.root) == before
    return result


@pytest.mark.parametrize(
    "unit_cell,reason",
    [
        ("", "at the product root"),
        (".", "at the product root"),
        ("./.", "at the product root"),
        ("app/.", "last segment is '.'"),
    ],
    ids=["empty", "dot", "dot_slash_dot", "app_dot"],
)
def test_a_rust_crate_unit_at_the_root_or_a_dot_ending_cell_is_refused_and_nothing_is_written(
    run, unit_cell, reason
):
    _units_table_card(run, (unit_cell, "Rust", "crate"))

    _assert_refused_with_nothing_written(run, f"unit {unit_cell!r}", "'crate'", reason)


@pytest.mark.parametrize(
    "languages,units,shown_unit,kind",
    [
        ("TypeScript", ((".", "TypeScript", "package"),), ".", "package"),
        ("TypeScript", (("app/.", "TypeScript", "package"),), "app/.", "package"),
        ("Python", ((".", "Python", "package"),), ".", "package"),
        ("JavaScript", (("app/.", "JavaScript", "package"),), "app/.", "package"),
        ("Rust", ((".", "Rust", "package"),), ".", "package"),
        ("Rust", (("crates/demo/.", "Rust", "crate"),), "crates/demo/.", "crate"),
        (
            "Rust",
            (("crates/demo", "Rust", "crate"), ("app/.", "Rust", "binary crate")),
            "app/.",
            "binary crate",
        ),
        ("Rust", (("app", "Rust", "crate"), ("app/.", "Rust", "crate")), "app/.", "crate"),
    ],
    ids=[
        "typescript_package_dot",
        "typescript_package_app_dot",
        "python_package_dot",
        "javascript_package_app_dot",
        "rust_package_dot",
        "rust_crate_crates_demo_dot",
        "rust_binary_crate_app_dot",
        "rust_crate_beside_the_plain_cell",
    ],
)
def test_a_buildable_unit_whose_cell_ends_in_a_dot_segment_is_refused_and_nothing_is_written(
    run, languages, units, shown_unit, kind
):
    _units_table_card(run, *units, languages=languages)

    _assert_refused_with_nothing_written(
        run, f"unit {shown_unit!r}", f"{kind!r}", "last segment is '.'"
    )


def test_a_root_crate_unit_refusal_is_the_change_texts_one_line(run):
    _units_table_card(run, ("", "Rust", "crate"))

    result = _assert_refused_with_nothing_written(run)

    assert result.stderr == (
        f"product-skeleton: {_sdd_path(run)}: unit '' has Kind 'crate' and sits at the product "
        "root — the Rust tree makes the root Cargo.toml the workspace's virtual manifest, with no "
        "[package] table, so no crate can be placed there and nothing was written. Move the unit, "
        "and the `Lives in` cell of each part that lives in it, to a path under crates/, and run "
        "again.\n"
    )


def test_a_dot_ending_unit_refusal_is_the_change_texts_one_line(run):
    _units_table_card(run, ("app/.", "Rust", "crate"))

    result = _assert_refused_with_nothing_written(run)

    assert result.stderr == (
        f"product-skeleton: {_sdd_path(run)}: unit 'app/.' has Kind 'crate' and its Unit cell's "
        "last segment is '.' — the launcher names what it places at a unit after that segment, "
        "and '.' is not a name, so the unit was refused and nothing was written. Write the cell "
        "without its trailing '.' segments, as `app` for `app/.` or as the empty cell for `.`, "
        "change the `Lives in` cell of each part that lives in it to match, and run again.\n"
    )


def test_a_root_crate_is_named_ahead_of_a_dot_ending_unit(run):
    _units_table_card(run, ("crates/demo/.", "Rust", "crate"), ("", "Rust", "crate"))

    _assert_refused_with_nothing_written(run, "unit ''", "'crate'", "at the product root")


@pytest.mark.parametrize(
    "first,second,reason",
    [
        (".", "", "at the product root"),
        ("zed/.", "app/.", "last segment is '.'"),
    ],
    ids=["two_root_crates", "two_dot_ending_crates"],
)
def test_the_first_unit_at_fault_in_table_order_is_named(run, first, second, reason):
    _units_table_card(run, (first, "Rust", "crate"), (second, "Rust", "crate"))

    _assert_refused_with_nothing_written(run, f"unit {first!r}", reason)


def test_a_dot_ending_unit_with_a_lives_in_gap_is_refused_naming_it(run):
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(
        rows=(("reader", "app/."), ("stray", "elsewhere")), units=(("app/.", "Rust", "crate"),)
    )

    _assert_refused_with_nothing_written(run, "unit 'app/.'")


def test_a_root_crate_unit_is_refused_whatever_case_the_card_spells_rust_in(run):
    _units_table_card(run, ("", "rust", "crate"), languages="rust")

    _assert_refused_with_nothing_written(run, "unit ''", "'crate'", "at the product root")


def test_a_root_crate_unit_is_refused_under_dry_run(run):
    _units_table_card(run, ("", "Rust", "crate"))

    _assert_refused_with_nothing_written(
        run, "unit ''", "'crate'", "at the product root", argv=("example-product", "--dry-run")
    )


def test_a_root_crate_unit_on_its_own_repository_writes_no_gitattributes_and_no_commit(run):
    product = _init_product_repo(run)
    _units_table_card(run, ("", "Rust", "crate"))
    head = _log(product, "%H")

    _assert_refused_with_nothing_written(run, "unit ''", "at the product root")

    assert not (product / ".gitattributes").exists()
    assert _log(product, "%H") == head


def test_a_dot_ending_crate_unit_over_a_built_product_of_its_own_repository_writes_nothing_and_commits_nothing(
    run,
):
    product = _init_product_repo(run)
    seed = _log(product, "%H")
    built = _real_rust_product(run, ("crates/demo", "Rust", "crate"))
    assert built.returncode == 0, built.stderr
    head = _log(product, "%H")
    assert head != seed
    _units_table_card(run, ("app/.", "Rust", "crate"))

    _assert_refused_with_nothing_written(run, "unit 'app/.'")

    assert _log(product, "%H") == head
