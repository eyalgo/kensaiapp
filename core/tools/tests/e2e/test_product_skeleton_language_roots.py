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

from test_product_skeleton_refusal_atomicity import (
    _card_with_no_sdd,
    _fix_a_good_language_then_one_without_a_tree,
    _fix_card_without_product_path,
    _fix_docs_is_a_dangling_link,
    _fix_docs_is_a_file,
    _fix_empty_product_path_line,
    _fix_language_without_a_tree,
    _fix_lives_in_escapes_the_product,
    _fix_lives_in_is_prose,
    _fix_no_languages,
    _fix_no_package_slug,
    _fix_no_sdd_and_a_language_without_a_tree,
    _fix_no_sdd_and_a_root_for_an_undeclared_language,
    _fix_no_sdd_and_a_root_that_is_not_a_pair,
    _fix_no_sdd_and_no_package_slug,
    _fix_no_sdd_and_no_product_folder,
    _fix_nothing,
    _fix_part_slug_is_not_a_slug,
    _fix_product_path_is_a_file,
    _fix_sdd_is_a_dangling_link,
    _fix_sdd_is_a_directory,
    _fix_sdd_is_a_looping_link,
    _fix_sdd_section_3_without_a_table,
    _fix_sdd_without_section_3,
    _fix_unfilled_parts_table,
)
from test_product_skeleton import (
    _files_under,
    run,
)
from test_product_skeleton_commits import (
    _init_product_repo,
)
from test_product_skeleton_manifest import (
    _refusal_sites,
    _snapshot,
)



# --- `Language roots:` — a frame lands where the card says -------------------------------------


def test_a_language_with_no_root_declared_lands_at_the_product_root(run):
    """The default, and the whole reason the field is optional. Every product written before it
    existed says nothing, and must come out exactly as it did."""
    run.happy()

    run("example-product")

    assert (run.product_root() / "main.py").is_file()


def test_a_language_given_a_root_lands_under_it_and_not_at_the_product_root(run):
    run.project("example-product", languages="tslang", slug="examplepkg", roots="tslang=ui")
    run.sdd("products/thing")
    run.tree("tslang", files={"package.json": '{"name": "__PROJECT__"}\n', "src/main.ts": "export {}\n"})

    run("example-product")

    assert (run.product_root() / "ui" / "package.json").is_file()
    assert (run.product_root() / "ui" / "src" / "main.ts").is_file()
    assert not (run.product_root() / "package.json").exists()
    # `src/` at the product root DOES exist, and not from this tree: the default SDD fixture's parts
    # table puts its parts in `src`, and a part's `Lives in` is product-root-relative by the
    # template's own definition — a part belongs to a module, not to a language. The two placements
    # compose rather than compete, so the assertion is on the tree's own file.
    assert not (run.product_root() / "src" / "main.ts").exists()


def test_one_language_is_rooted_and_the_other_is_not_in_the_same_run(run):
    """A live product's shape: a Rust host at the product root and a TypeScript renderer in its own
    directory. The defect this field exists for put both at the root."""
    run.project("example-product", languages="rustish, tslang", slug="examplepkg", roots="tslang=ui")
    run.sdd("products/thing")
    run.tree("rustish", files={"Cargo.toml": "[package]\n"})
    run.tree("tslang", files={"package.json": "{}\n"})

    run("example-product")

    assert (run.product_root() / "Cargo.toml").is_file()
    assert (run.product_root() / "ui" / "package.json").is_file()
    assert not (run.product_root() / "package.json").exists()


def test_a_root_of_dot_means_the_product_root(run):
    """A card may state the default rather than leave it implied."""
    run.project("example-product", languages="pylang", slug="examplepkg", roots="pylang=.")
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    run("example-product")

    assert (run.product_root() / "main.py").is_file()


def test_two_trees_that_would_collide_at_the_root_do_not_when_one_is_rooted(run):
    """The collision machinery exists because every tree lands at the same root. Give one of them a
    root of its own and both files are written, neither skipped as claimed."""
    run.project("example-product", languages="jslang, tslang", slug="examplepkg", roots="tslang=ui")
    run.sdd("products/thing")
    run.tree("jslang", files={"package.json": '{"from": "js"}\n'})
    run.tree("tslang", files={"package.json": '{"from": "ts"}\n'})

    run("example-product")

    assert (run.product_root() / "package.json").read_text() == '{"from": "js"}\n'
    assert (run.product_root() / "ui" / "package.json").read_text() == '{"from": "ts"}\n'


def test_a_rooted_trees_leading_slash_ignore_pattern_is_reanchored(run):
    """A leading slash anchors a pattern to the directory its `.gitignore` sits in. Merged into the
    product-root file unchanged it would ignore a path nothing writes and leave the real one
    tracked. `rust/.gitignore`'s `/target` and `swift/.gitignore`'s rooted entries are the only ones
    across the six real trees."""
    run.project("example-product", languages="rustish", slug="examplepkg", roots="rustish=host")
    run.sdd("products/thing")
    run.tree("rustish", files={"Cargo.toml": "[package]\n", ".gitignore": "/target\n"})

    run("example-product")

    body = (run.product_root() / ".gitignore").read_text()
    assert "/host/target" in body
    assert not re.search(r"^/target$", body, re.MULTILINE)


def test_a_rooted_trees_middle_slash_ignore_pattern_is_reanchored(run):
    """A slash in the middle anchors a pattern exactly as a leading one does ("If there is a
    separator at the beginning or middle ... the pattern is relative to the directory level of the
    particular .gitignore file itself", git-scm.com/docs/gitignore). Merged unchanged, `a/b` from a
    tree rooted at `host/` would match `<product>/a/b` and leave `<product>/host/a/b` tracked. A
    `**/` pattern matches at any depth and stays as it is."""
    run.project("example-product", languages="rustish", slug="examplepkg", roots="rustish=host")
    run.sdd("products/thing")
    run.tree(
        "rustish",
        files={"Cargo.toml": "[package]\n", ".gitignore": "gen/out\n!gen/keep\n**/cache/x\n"},
    )

    run("example-product")

    body = (run.product_root() / ".gitignore").read_text()
    assert re.search(r"^/host/gen/out$", body, re.MULTILINE)
    assert re.search(r"^!/host/gen/keep$", body, re.MULTILINE)
    assert re.search(r"^\*\*/cache/x$", body, re.MULTILINE)
    assert not re.search(r"^gen/out$", body, re.MULTILINE)


def test_an_ordinary_ignore_pattern_is_left_alone_when_a_tree_is_rooted(run):
    """A pattern with no leading slash already matches at any depth, so re-anchoring it would be
    wrong as well as unnecessary."""
    run.project("example-product", languages="jslang", slug="examplepkg", roots="jslang=ui")
    run.sdd("products/thing")
    run.tree("jslang", files={"package.json": "{}\n", ".gitignore": "node_modules/\ndist/\n"})

    run("example-product")

    body = (run.product_root() / ".gitignore").read_text()
    assert "node_modules/" in body
    assert "dist/" in body
    assert "/ui/node_modules/" not in body
    assert "/ui/dist/" not in body


def _fix_language_root_is_not_a_pair(run):
    run.project("example-product", languages="pylang", slug="examplepkg", roots="pylang")
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_language_root_names_an_undeclared_language(run):
    run.project("example-product", languages="pylang", slug="examplepkg", roots="tslang=ui")
    run.sdd("products/thing")
    run.tree("pylang", files={"main.py": "print(1)\n"})


def _fix_units_table_has_no_rows(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=())


def _fix_unit_path_is_not_bare(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("../reader", "Rust", "crate"),))


def _fix_duplicate_unit(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(
        rows=(("reader", "crates/reader"),),
        units=(("crates/reader", "Rust", "crate"), ("crates/reader", "Rust", "crate")),
    )


def _fix_unit_language_is_undeclared(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("ui", "app-ui"),), units=(("app-ui", "TypeScript", "package"),))


def _fix_unit_kind_is_unknown(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "Rust", "bundle"),))


def _fix_buildable_unit_has_no_language(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "none", "crate"),))


def _fix_unit_has_no_lives_in(run):
    run.project("example-product", languages="Shell", slug="example-product")
    run.sdd(
        rows=(("checks", "checks"),),
        units=(("checks", "Shell", "directory"), ("fixtures", "none", "directory")),
    )


def _fix_buildable_unit_has_no_kind_tree(run):
    run.project("example-product", languages="Rust", slug="example-product")
    run.sdd(rows=(("reader", "crates/reader"),), units=(("crates/reader", "Rust", "crate"),))


_BINARY_TREE_MANIFEST = '[dependencies]\n__PROJECT__ = { path = "../__PROJECT__" }\n'


def _binary_crate_tree(run, manifest=_BINARY_TREE_MANIFEST):
    run.tree("rust/crate", files={"Cargo.toml": '[package]\nname = "__UNIT__"\n'})
    run.tree("rust/binary crate", files={"Cargo.toml": manifest})


def _binary_beside_a_library(run, *, language="Rust", library=True, binary_lives_in=True):
    """A Rust card whose SDD names a binary crate at `crates/demo-app`, beside a library crate at
    `crates/demo` unless `library` is False."""
    run.project("example-product", languages="Rust", slug="demo")
    rows = [("reader", "crates/demo")] if library else []
    units = [("crates/demo", "Rust", "crate")] if library else []
    if binary_lives_in:
        rows.append(("app", "crates/demo-app"))
    units.append(("crates/demo-app", language, "binary crate"))
    run.sdd(rows=tuple(rows), units=tuple(units))


def _fix_binary_crate_has_no_library_crate(run):
    _binary_beside_a_library(run, library=False)
    _binary_crate_tree(run)


def _fix_binary_crate_has_no_language(run):
    _binary_beside_a_library(run, language="none")
    _binary_crate_tree(run)


def _fix_binary_crate_has_no_lives_in(run):
    _binary_beside_a_library(run, binary_lives_in=False)
    _binary_crate_tree(run)


def _fix_binary_crate_has_no_binary_tree(run):
    _binary_beside_a_library(run)
    run.tree("rust/crate", files={"Cargo.toml": '[package]\nname = "__UNIT__"\n'})


def _fix_binary_tree_lacks_the_dependency_line(run):
    _binary_beside_a_library(run)
    _binary_crate_tree(run, manifest="[dependencies]\n")


def _fix_typescript_binary_crate(run):
    run.project("example-product", languages="TypeScript", slug="demo")
    run.sdd(
        rows=(("app", "crates/demo-app"),),
        units=(("crates/demo-app", "TypeScript", "binary crate"),),
    )


def _root_binary_crate_table(run, unit_cell="", lives_in=None, languages="Rust"):
    """A card with the slug `demo`, whose SDD names a library crate at `crates/demo` and a binary
    crate at `unit_cell`. The part living there writes the cell `lives_in`, the same by default."""
    run.project("example-product", languages=languages, slug="demo")
    run.sdd(
        rows=(("reader", "crates/demo"), ("app", unit_cell if lives_in is None else lives_in)),
        units=(("crates/demo", languages, "crate"), (unit_cell, languages, "binary crate")),
    )


def _fix_binary_crate_at_the_product_root(run):
    _root_binary_crate_table(run)
    _binary_crate_tree(run)


def _fix_crate_at_the_product_root(run):
    run.project("example-product", languages="Rust", slug="demo")
    run.sdd(rows=(("reader", ""),), units=(("", "Rust", "crate"),))
    _binary_crate_tree(run)


def _fix_package_at_a_dot_ending_cell(run):
    run.project("example-product", languages="TypeScript", slug="demo")
    run.sdd(rows=(("ui", "app/."),), units=(("app/.", "TypeScript", "package"),))
    run.tree("typescript/package", files={"package.json": '{"name": "__UNIT__"}\n'})


@pytest.mark.parametrize(
    "fixture,words",
    [
        (
            _fix_binary_crate_has_no_library_crate,
            "unit 'crates/demo-app' has Kind 'binary crate' but the units table names no Rust "
            "'crate' unit",
        ),
        (
            _fix_binary_crate_has_no_language,
            "buildable unit 'crates/demo-app' has Kind 'binary crate' but no language",
        ),
        (_fix_binary_crate_has_no_lives_in, "units with no `Lives in` value: 'crates/demo-app'"),
        (
            _fix_typescript_binary_crate,
            "no binary crate skeleton for language 'TypeScript' — looked for "
            "{templates}/typescript/binary crate\n",
        ),
        (
            _fix_binary_tree_lacks_the_dependency_line,
            "cannot place the binary crate frame — the Rust tree 'rust/binary crate' has no",
        ),
    ],
    ids=["no_library_crate", "no_language", "no_lives_in", "no_frame", "tree_lacks_the_line"],
)
def test_a_binary_crate_refusal_says_its_words(run, fixture, words):
    fixture(run)

    result = run("example-product")

    assert result.returncode != 0
    assert result.stderr.startswith("product-skeleton: "), result.stderr
    assert words.replace("{templates}", str(run.templates_root)) in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_binary_crate_beside_only_another_languages_crate_is_refused(run):
    run.project("example-product", languages="Rust, TypeScript", slug="demo")
    run.sdd(
        rows=(("reader", "crates/reader"), ("app", "crates/demo-app")),
        units=(
            ("crates/reader", "TypeScript", "crate"),
            ("crates/demo-app", "Rust", "binary crate"),
        ),
    )
    _binary_crate_tree(run)
    run.tree("typescript/crate", files={"package.json": "{}\n"})

    result = run("example-product")

    assert result.returncode != 0
    assert "the units table names no Rust 'crate' unit" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_missing_kind_tree_is_refused_naming_the_whole_path_it_looked_at(run):
    _fix_buildable_unit_has_no_kind_tree(run)

    result = run("example-product")

    assert result.returncode != 0
    assert f"looked for {run.templates_root / 'rust' / 'crate'}\n" in result.stderr


def _external_product(run, *, with_sdd):
    """A product that is its own repository, with a card and a tree that would place a file."""
    product = _init_product_repo(run)
    if with_sdd:
        run.happy()
    else:
        _card_with_no_sdd(run)
    return product


def _fix_gitattributes_is_a_directory(run):
    (_external_product(run, with_sdd=True) / ".gitattributes").mkdir()


def _fix_no_sdd_and_gitattributes_is_a_directory(run):
    (_external_product(run, with_sdd=False) / ".gitattributes").mkdir()


def _fix_gitattributes_is_a_dangling_link(run):
    (_external_product(run, with_sdd=True) / ".gitattributes").symlink_to("nowhere")


def _fix_no_sdd_and_gitattributes_is_a_dangling_link(run):
    (_external_product(run, with_sdd=False) / ".gitattributes").symlink_to("nowhere")


def _skip_under_the_superuser():
    if os.geteuid() == 0:
        pytest.skip("the superuser reads and writes a file whatever its mode")


_OWN_ATTRIBUTES = b"*.png binary\n"
_UNREADABLE = 0o200
_UNWRITABLE = 0o444


def _held_attributes(product, mode, held=_OWN_ATTRIBUTES):
    """The product's own `.gitattributes`, holding `held`, at `mode`."""
    attributes = product / ".gitattributes"
    attributes.write_bytes(held)
    attributes.chmod(mode)
    return attributes


def _fix_gitattributes_cannot_be_read(run):
    _skip_under_the_superuser()
    _held_attributes(_external_product(run, with_sdd=True), _UNREADABLE)


def _fix_gitattributes_cannot_be_written(run):
    _skip_under_the_superuser()
    _held_attributes(_external_product(run, with_sdd=True), _UNWRITABLE)


_SDD_REFUSAL = "the skeleton launcher reads the SDD only from a file at this path"
_GITATTRIBUTES_REFUSAL = "it writes nothing while something else holds it"

# (case id, fixture, argv, a fragment of the refusal's own message)
REFUSAL_CASES = [
    ("no_positional", _fix_nothing, (), "is required — a project under"),
    ("path_shaped_positional", _fix_nothing, ("some/path",), "looks like a path"),
    ("unknown_flag", _fix_nothing, ("example-product", "--wat"), "unknown argument: "),
    ("unknown_project", _fix_nothing, ("nope",), "no project card at "),
    ("card_without_product_path", _fix_card_without_product_path, ("example-product",), "no 'Product path:' line in "),
    (
        "empty_product_path_line",
        _fix_empty_product_path_line,
        ("example-product",),
        "is empty — the product's folder",
    ),
    (
        "product_path_is_a_file",
        _fix_product_path_is_a_file,
        ("example-product",),
        "a file is here, not a folder — Product path: in ",
    ),
    (
        "gitattributes_cannot_be_read",
        _fix_gitattributes_cannot_be_read,
        ("example-product",),
        "it cannot be read — the product is its own repository",
    ),
    (
        "gitattributes_cannot_be_written",
        _fix_gitattributes_cannot_be_written,
        ("example-product",),
        "it cannot be written — the product is its own repository",
    ),
    ("no_languages_line", _fix_no_languages, ("example-product",), "no 'Languages:' line"),
    ("sdd_is_a_directory", _fix_sdd_is_a_directory, ("example-product",), _SDD_REFUSAL),
    ("sdd_is_a_dangling_link", _fix_sdd_is_a_dangling_link, ("example-product",), _SDD_REFUSAL),
    ("sdd_is_a_looping_link", _fix_sdd_is_a_looping_link, ("example-product",), _SDD_REFUSAL),
    ("docs_is_a_file", _fix_docs_is_a_file, ("example-product",), _SDD_REFUSAL),
    ("docs_is_a_dangling_link", _fix_docs_is_a_dangling_link, ("example-product",), _SDD_REFUSAL),
    (
        "no_sdd_and_no_product_folder",
        _fix_no_sdd_and_no_product_folder,
        ("example-product",),
        "it creates no product folder itself",
    ),
    (
        "no_sdd_no_package_slug",
        _fix_no_sdd_and_no_package_slug,
        ("example-product",),
        "no 'Package slug:' line",
    ),
    (
        "no_sdd_root_is_not_a_pair",
        _fix_no_sdd_and_a_root_that_is_not_a_pair,
        ("example-product",),
        "must be `<language>=<path>` pairs",
    ),
    (
        "no_sdd_root_names_an_undeclared_language",
        _fix_no_sdd_and_a_root_for_an_undeclared_language,
        ("example-product",),
        "which `Languages:` does not declare",
    ),
    (
        "no_sdd_language_without_a_tree",
        _fix_no_sdd_and_a_language_without_a_tree,
        ("example-product",),
        "no skeleton tree for language '",
    ),
    ("sdd_without_section_3", _fix_sdd_without_section_3, ("example-product",), "§ 3 carries no parts table"),
    ("sdd_section_3_without_a_table", _fix_sdd_section_3_without_a_table, ("example-product",), "§ 3 carries no parts table"),
    ("unfilled_parts_table", _fix_unfilled_parts_table, ("example-product",), "still carries the template's placeholder rows"),
    ("no_package_slug", _fix_no_package_slug, ("example-product",), "no 'Package slug:' line"),
    ("part_slug_is_not_a_slug", _fix_part_slug_is_not_a_slug, ("example-product",), "column must be a slug"),
    ("lives_in_is_prose", _fix_lives_in_is_prose, ("example-product",), "The column is joined to the part's slug"),
    ("lives_in_escapes_the_product", _fix_lives_in_escapes_the_product, ("example-product",), "The column is joined to the part's slug"),
    ("language_root_is_not_a_pair", _fix_language_root_is_not_a_pair, ("example-product",), "must be `<language>=<path>` pairs"),
    ("language_root_names_an_undeclared_language", _fix_language_root_names_an_undeclared_language, ("example-product",), "which `Languages:` does not declare"),
    ("units_table_has_no_rows", _fix_units_table_has_no_rows, ("example-product",), "units table has no rows"),
    ("unit_path_is_not_bare", _fix_unit_path_is_not_bare, ("example-product",), "unit path"),
    ("duplicate_unit", _fix_duplicate_unit, ("example-product",), "more than once"),
    ("unit_language_is_undeclared", _fix_unit_language_is_undeclared, ("example-product",), "which the project card does not declare"),
    ("unit_kind_is_unknown", _fix_unit_kind_is_unknown, ("example-product",), "has unknown Kind"),
    ("buildable_unit_has_no_language", _fix_buildable_unit_has_no_language, ("example-product",), "buildable unit"),
    ("unit_has_no_lives_in", _fix_unit_has_no_lives_in, ("example-product",), "one unit per distinct `Lives in` value"),
    ("buildable_unit_has_no_kind_tree", _fix_buildable_unit_has_no_kind_tree, ("example-product",), "skeleton for language"),
    (
        "binary_crate_has_no_library_crate",
        _fix_binary_crate_has_no_library_crate,
        ("example-product",),
        "but the units table names no",
    ),
    (
        "binary_crate_has_no_language",
        _fix_binary_crate_has_no_language,
        ("example-product",),
        "buildable unit",
    ),
    (
        "binary_crate_has_no_lives_in",
        _fix_binary_crate_has_no_lives_in,
        ("example-product",),
        "one unit per distinct `Lives in` value",
    ),
    (
        "binary_crate_has_no_binary_tree",
        _fix_binary_crate_has_no_binary_tree,
        ("example-product",),
        "skeleton for language",
    ),
    (
        "binary_tree_lacks_the_dependency_line",
        _fix_binary_tree_lacks_the_dependency_line,
        ("example-product",),
        "cannot place the binary crate frame",
    ),
    (
        "binary_crate_at_the_product_root",
        _fix_binary_crate_at_the_product_root,
        ("example-product",),
        "is at the product root",
    ),
    (
        "crate_at_the_product_root",
        _fix_crate_at_the_product_root,
        ("example-product",),
        "sits at the product root",
    ),
    (
        "package_at_a_dot_ending_cell",
        _fix_package_at_a_dot_ending_cell,
        ("example-product",),
        "last segment is '.'",
    ),
    ("language_without_a_tree", _fix_language_without_a_tree, ("example-product",), "no skeleton tree for language '"),
    ("good_language_then_one_without_a_tree", _fix_a_good_language_then_one_without_a_tree, ("example-product",), "no skeleton tree for language '"),
    (
        "gitattributes_is_a_directory",
        _fix_gitattributes_is_a_directory,
        ("example-product",),
        _GITATTRIBUTES_REFUSAL,
    ),
    (
        "no_sdd_gitattributes_is_a_directory",
        _fix_no_sdd_and_gitattributes_is_a_directory,
        ("example-product",),
        _GITATTRIBUTES_REFUSAL,
    ),
    (
        "gitattributes_is_a_dangling_link",
        _fix_gitattributes_is_a_dangling_link,
        ("example-product",),
        _GITATTRIBUTES_REFUSAL,
    ),
    (
        "no_sdd_gitattributes_is_a_dangling_link",
        _fix_no_sdd_and_gitattributes_is_a_dangling_link,
        ("example-product",),
        _GITATTRIBUTES_REFUSAL,
    ),
]



def _fix_incomplete_quality_support(run):
    run.project("example-product", languages="Python")
    run.tree("python", {"main.py": "pass\n"})
    product = run.product_root()
    product.mkdir(parents=True)
    (product / "code-quality.json").write_text("{}")


REFUSAL_CASES.append(("incomplete_quality_support", _fix_incomplete_quality_support,
    ("example-product",), "Code-quality support generation did not complete"))

@pytest.mark.parametrize(
    "fixture,argv,expect", [c[1:] for c in REFUSAL_CASES], ids=[c[0] for c in REFUSAL_CASES]
)
def test_a_refusal_leaves_the_whole_tree_exactly_as_it_found_it(run, fixture, argv, expect):
    fixture(run)
    before = _snapshot(run.root)

    result = run(*argv)

    assert result.returncode != 0, f"expected a refusal, got exit 0:\n{result.stdout}"
    assert expect in result.stderr, f"refused for the wrong reason:\n{result.stderr}"
    after = _snapshot(run.root)
    assert after == before, (
        "the refusal changed the tree — created: "
        f"{sorted(set(after) - set(before))}, removed: {sorted(set(before) - set(after))}, "
        f"modified: {sorted(k for k in set(before) & set(after) if before[k] != after[k])}"
    )


def test_every_refusal_the_launcher_can_raise_has_a_case_in_the_sweep():
    """The rule that makes the sweep above worth more than the cases in it. The refusals are
    read out of `launcher.sh` — every `die` in either half — so a refusal path added later with
    no case here fails this test instead of going uncovered in silence."""
    sites = _refusal_sites()
    # The floor guards the extractor, not the launcher's size.
    assert len(sites) >= 12, (
        f"only {len(sites)} refusals found in launcher.sh — the extractor has stopped seeing "
        "them, which would make this rule pass over anything"
    )

    covered = {}
    for case_id, _fixture, _argv, expect in REFUSAL_CASES:
        hits = [site for site in sites if any(expect in chunk for chunk in site.chunks)]
        assert len(hits) == 1, (
            f"case {case_id!r} expects {expect!r}, which matches {len(hits)} refusals in "
            f"launcher.sh ({hits}). Each case must name exactly one, or this rule cannot tell "
            "which refusals are actually covered."
        )
        covered.setdefault(hits[0].key, []).append(case_id)

    uncovered = [site for site in sites if site.key not in covered]
    assert not uncovered, (
        f"{len(uncovered)} refusal(s) in launcher.sh have no case in REFUSAL_CASES: {uncovered}. "
        "Add one — 'nothing is created' is an absolute, so a refusal nobody exercises is the "
        "half of it that goes unproven."
    )
