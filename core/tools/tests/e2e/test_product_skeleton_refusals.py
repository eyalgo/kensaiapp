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



# --- Task 1 (behaviour 5) — the three refusals fire before anything is written -------------------


def test_no_languages_line_dies_naming_the_file_and_what_is_missing(run):
    run.project("example-product", languages=None)
    run.sdd("products/thing")

    result = run("example-product")

    assert result.returncode != 0
    assert "project.md" in result.stderr
    assert "Languages" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_sdd_with_no_section_3_dies(run):
    run.project("example-product", languages="pylang")
    run.sdd("products/thing", no_section=True)

    result = run("example-product")

    assert result.returncode != 0
    assert "SDD.md" in result.stderr


def test_a_lives_in_cell_that_is_not_a_bare_path_is_refused(run):
    """A settled § 3 on disk carries ``app-core`, behind the **Sync port**` in a Lives in cell —
    prose, backticks and bold, in a column a tool joins to a slug to make a directory. Taken at
    face value it creates a directory of that name, punctuation and all, at exit 0. The template
    now fixes the cell as a bare path; this is the launcher half of that."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("sync-reader", "`core`, behind the **Sync port**"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "Lives in" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_lives_in_cell_escaping_the_product_root_is_refused(run):
    """`../..` in a Lives in cell wrote a directory outside the product at exit 0. The cell is
    joined to the product path, so anything that climbs out of it reaches the rest of the disk."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("escapee", "../../elsewhere"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "Lives in" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_an_unfilled_template_parts_table_is_refused_rather_than_taken_literally(run):
    """`sdd_template.md`'s own placeholder row is a well-formed table row, so it parses. Taken at
    face value it makes a directory literally named `<slug>` inside one named after the whole
    guidance sentence — a skeleton nobody asked for, on a product whose § 3 was never written.
    An angle-bracketed cell is the template speaking, not the design."""
    run.project("example-product", languages="pylang", slug="examplepkg")
    run.sdd("products/thing", rows=(("<slug>", "<the module, package or crate this part belongs to>"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "SDD.md" in result.stderr
    assert "<slug>" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_part_slug_that_is_not_a_bare_kebab_case_slug_is_refused(run):
    """The `Part` column is whitelisted exactly as `Lives in` is, and for the same reason: the
    cell becomes a real directory name. `sdd_template.md` § 3 states the shape — "Lowercase letters
    and digits, single hyphens between them, and nothing else" — and names the positional label
    (`P-1`, `C-3`) as the thing a document reaches for on its own. A settled § 3 on disk is written
    in exactly that shape today."""
    run.happy("example-product", rows=(("P-1", "src"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "P-1" in result.stderr
    assert "Part" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_part_slug_with_a_space_in_it_is_refused(run):
    """A blacklist keyed on the template's `<...>` row let every other malformed cell through —
    a slug with a space became a directory with a space in its name at exit 0."""
    run.happy("example-product", rows=(("the connect unit", "src"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "the connect unit" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_partly_filled_placeholder_slug_is_refused_as_a_placeholder_not_as_a_malformed_slug(run):
    """The old blacklist matched a cell that *fullmatched* `<...>`, so `<slug>` was caught and
    `<slug>-unit` became a real directory of that name. Both are refused now, and the one that
    is still the template speaking says so — "you have not filled in the template" is a
    different problem, fixed in a different place, from "your slug is malformed"."""
    run.happy("example-product", rows=(("<slug>-unit", "src"),))

    result = run("example-product")

    assert result.returncode != 0
    assert "still carries the template's placeholder rows" in result.stderr
    assert "<slug>-unit" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_a_part_slug_carrying_the_substitution_token_is_refused(run):
    """`Lives in` is checked on the SUBSTITUTED value because a module path may legitimately be
    named after the package. The slug may not, and the launcher proves it: the part directory is
    built from the RAW slug (`launcher.sh`'s `rel_dir = f"{lives_sub}/{slug}"`), so a token there
    would become a directory literally named `__PROJECT__-core`. The whitelist refuses it."""
    run.happy("example-product", rows=(("__PROJECT__-core", "src"),))

    result = run("example-product")

    assert result.returncode != 0
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_the_slugs_a_real_settled_sdd_carries_all_pass_the_whitelist(run):
    """Checked against the shape classes a settled § 3 actually carries, not against the template's
    own examples: a bare word, a two-segment name, a three-segment one, a two-character first
    segment, a digit-bearing slug, and a single character. Every class below was read off a real
    settled § 3 before being written here as a neutral name — the shape is what the whitelist sees,
    and it is all the shape that was ever load-bearing (`writing_bar.md` rule 2). `oauth2-client` is
    the one the template's prose admits by omission: kebab-case says nothing against a digit, and
    refusing it would be a shape stricter than the contract states. All create their
    directories."""
    real = (
        "io-reader", "feed-reader", "poller", "tree-model", "local-state",
        "template-renderer", "rpc-surface", "views", "end-to-end-harness",
        "oauth2-client", "s3", "a",
    )
    run.happy("example-product", rows=tuple((slug, "src") for slug in real))

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    for slug in real:
        assert (run.product_root() / "src" / slug).is_dir(), slug


def test_sdd_section_3_with_no_table_dies_naming_the_file(run):
    run.project("example-product", languages="pylang")
    run.sdd("products/thing", no_table=True)

    result = run("example-product")

    assert result.returncode != 0
    assert "SDD.md" in result.stderr
    assert "parts table" in result.stderr
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_nothing_is_created_for_any_of_the_three_refusals_even_under_a_language_that_would_have_worked(run):
    """The three refusals fire before the per-language loop ever runs — a card whose Languages:
    would otherwise resolve cleanly still creates nothing when the SDD path is a directory."""
    _fix_sdd_is_a_directory(run)

    result = run("example-product")

    assert result.returncode != 0
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}
