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
    _SCRIPT,
    _files_under,
    run,
)
from test_product_skeleton_refusal_atomicity import (
    _card_with_no_sdd,
    _fix_card_without_product_path,
    _fix_docs_is_a_dangling_link,
    _fix_docs_is_a_file,
    _fix_docs_is_a_link_through_a_file,
    _fix_docs_is_a_link_to_a_device,
    _fix_docs_is_a_link_to_a_file,
    _fix_docs_is_a_link_to_a_pipe,
    _fix_docs_is_a_link_with_a_name_too_long,
    _fix_docs_is_a_looping_link,
    _fix_docs_is_a_pipe,
    _fix_empty_product_path_line,
    _fix_no_sdd_and_no_product_folder,
    _fix_product_path_is_a_file,
    _fix_product_path_is_a_link_to_a_file,
    _fix_sdd_is_a_dangling_link,
    _fix_sdd_is_a_directory,
    _fix_sdd_is_a_link_through_a_file,
    _fix_sdd_is_a_looping_link,
    _fix_sdd_is_a_pipe,
    _sdd_path,
)
from test_product_skeleton_commits import (
    _committed_files,
    _git,
    _init_repo,
    _log,
)
from test_product_skeleton_language_roots import (
    _external_product,
)
from test_product_skeleton_manifest import (
    _snapshot,
)



# --- a product with no SDD is built from the card ----------------------------------------------


def _sdd_refusal(run, what_is_there):
    return (
        f"product-skeleton: {_sdd_path(run)}: {what_is_there} — the skeleton launcher reads the "
        "SDD only from a file at this path, and builds from the card alone only when nothing is "
        "at this path"
    )


@pytest.mark.parametrize(
    "fixture,what_is_there",
    [
        (_fix_sdd_is_a_directory, "a directory is here, not a file"),
        (_fix_sdd_is_a_dangling_link, "a link is here, and it leads to nothing"),
        (_fix_sdd_is_a_link_through_a_file, "a link is here, and it leads to nothing"),
        (_fix_sdd_is_a_looping_link, "a link is here, and it loops"),
        (_fix_docs_is_a_file, "docs is a file, not a folder"),
        (_fix_docs_is_a_dangling_link, "docs is a link, and it leads to nothing"),
        (_fix_docs_is_a_link_through_a_file, "docs is a link, and it leads to nothing"),
        (_fix_docs_is_a_looping_link, "docs is a link, and it loops"),
        (_fix_docs_is_a_link_to_a_file, "docs is a link to a file, not a folder"),
        (_fix_docs_is_a_link_with_a_name_too_long, "docs is a link, and it cannot be followed"),
        (_fix_docs_is_a_pipe, "docs is not a folder"),
        (_fix_docs_is_a_link_to_a_pipe, "docs is not a folder"),
        (_fix_docs_is_a_link_to_a_device, "docs is not a folder"),
        (_fix_sdd_is_a_pipe, "something other than a file is here"),
    ],
)
def test_an_sdd_path_that_cannot_be_read_as_the_sdd_is_refused_saying_what_is_there(
    run, fixture, what_is_there
):
    fixture(run)

    result = run("example-product")

    assert result.returncode == 1
    assert _sdd_refusal(run, what_is_there) in result.stderr.splitlines()
    assert "not found" not in result.stderr
    assert "No such file" not in result.stderr


def test_a_docs_folder_that_cannot_be_searched_is_refused(run):
    if os.geteuid() == 0:
        pytest.skip("the superuser searches every folder")
    product = _card_with_no_sdd(run)
    docs = product / "docs"
    docs.mkdir()
    mode = docs.stat().st_mode
    docs.chmod(0)
    try:
        result = run("example-product")
    finally:
        docs.chmod(mode)

    assert result.returncode == 1
    expected = _sdd_refusal(run, "a folder on the way to it cannot be searched")
    assert expected in result.stderr.splitlines()
    assert _files_under(product) == {"docs"}


def test_a_docs_link_behind_a_folder_that_cannot_be_searched_is_refused(run):
    if os.geteuid() == 0:
        pytest.skip("the superuser searches every folder")
    product = _card_with_no_sdd(run)
    locked = product / "locked"
    (locked / "docs").mkdir(parents=True)
    (product / "docs").symlink_to("locked/docs")
    mode = locked.stat().st_mode
    locked.chmod(0)
    try:
        result = run("example-product")
    finally:
        locked.chmod(mode)

    assert result.returncode == 1
    expected = _sdd_refusal(run, "docs is a link, and it cannot be followed")
    assert expected in result.stderr.splitlines()
    assert not (product / "main.py").exists()


def test_a_docs_link_to_a_folder_is_read_as_a_folder(run):
    product = _card_with_no_sdd(run)
    (product / "papers").mkdir()
    (product / "docs").symlink_to("papers")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert "docs" not in result.stderr


def test_the_launcher_no_longer_says_nothing_can_be_under_docs():
    assert "nothing can be under it" not in _SCRIPT.read_text()


def _card_path(run):
    return run.root / "system" / "projects" / "example-product" / "project.md"


def _assert_refused_as_a_file(run, result):
    assert result.returncode == 1
    refusal = (
        f"product-skeleton: {run.product_root()}: a file is here, not a folder — Product path: "
        f"in {_card_path(run)} must name the product's folder. Correct it, and run again."
    )
    assert refusal in result.stderr.splitlines()
    for unwanted in ("docs/SDD.md", "cannot be looked up", "not found", "No such file"):
        assert unwanted not in result.stderr


@pytest.mark.parametrize(
    "fixture", [_fix_product_path_is_a_file, _fix_product_path_is_a_link_to_a_file]
)
def test_a_product_path_that_names_a_file_is_refused_naming_it_and_the_card(run, fixture):
    fixture(run)

    result = run("example-product")

    _assert_refused_as_a_file(run, result)


@pytest.mark.parametrize("flags", [(), ("--dry-run",)], ids=["real", "dry_run"])
@pytest.mark.parametrize("slashes", ["/", "///"], ids=["one_slash", "three_slashes"])
@pytest.mark.parametrize(
    "fixture", [_fix_product_path_is_a_file, _fix_product_path_is_a_link_to_a_file]
)
def test_a_product_path_naming_a_file_with_trailing_slashes_is_refused_the_same_way(
    run, fixture, slashes, flags
):
    fixture(run)
    run.project("example-product", product_path=f"products/thing{slashes}", slug="examplepkg")
    before = _snapshot(run.root)

    result = run("example-product", *flags)

    _assert_refused_as_a_file(run, result)
    assert "DRY RUN" not in result.stdout
    assert _snapshot(run.root) == before


def test_a_product_folder_written_with_a_trailing_slash_is_still_built(run):
    run.happy("example-product", product_path="products/thing/")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "connect-unit").is_dir()


def test_a_card_with_no_languages_line_hears_that_before_its_product_path_names_a_file(run):
    _fix_product_path_is_a_file(run)
    run.project("example-product", languages=None)

    result = run("example-product")

    assert result.returncode == 1
    assert "no 'Languages:' line" in result.stderr
    assert "a file is here" not in result.stderr


_NO_PRODUCT_PATH_LINE = (
    "product-skeleton: no 'Product path:' line in {card} — the product's folder, where the "
    "skeleton lands, is named only by that line, so this run cannot proceed without one"
)
_EMPTY_PRODUCT_PATH_LINE = (
    "product-skeleton: the 'Product path:' line in {card} is empty — the product's folder, where "
    "the skeleton lands, is named only by that line, so this run cannot proceed without a value"
)


@pytest.mark.parametrize(
    "line,message",
    [
        ("", _NO_PRODUCT_PATH_LINE),
        ("**Product path:**\n", _EMPTY_PRODUCT_PATH_LINE),
        ("**Product path:**   \n", _EMPTY_PRODUCT_PATH_LINE),
        ("**Product path:** <!-- where the product is -->\n", _EMPTY_PRODUCT_PATH_LINE),
    ],
    ids=["no_line", "bare", "only_spaces", "only_a_comment"],
)
def test_a_card_that_names_no_product_folder_is_told_which_way(run, line, message):
    run.project(
        "example-product",
        card=f"# example-product\n\n{line}**Languages:** pylang\n**Package slug:** thing\n"
        "**Behave:** none — a test card\n",
    )

    result = run("example-product")

    assert result.returncode == 1
    assert result.stderr == message.format(card=_card_path(run)) + "\n"
    assert "SDD" not in result.stderr


def test_the_comment_above_the_product_path_read_names_no_sdd():
    lines = _SCRIPT.read_text().splitlines()
    read_at = next(
        index
        for index, line in enumerate(lines)
        if not line.startswith("#") and r"\*\*Product path:\*\*" in line
    )
    above = []
    for line in reversed(lines[:read_at]):
        if not line.startswith("#"):
            break
        above.append(line)

    assert len(above) > 1, "no comment stands directly above the Product path: read"
    assert not [line for line in above if "SDD" in line]


@pytest.mark.parametrize(
    "fixture,refusal",
    [
        (_fix_card_without_product_path, "no 'Product path:' line in "),
        (_fix_empty_product_path_line, "is empty — the product's folder"),
        (_fix_product_path_is_a_file, "a file is here, not a folder — Product path: in "),
        (_fix_product_path_is_a_link_to_a_file, "a file is here, not a folder — Product path: in "),
    ],
    ids=["no_line", "empty_line", "a_file", "a_link_to_a_file"],
)
def test_a_product_path_refusal_fires_under_dry_run_and_lists_nothing(run, fixture, refusal):
    """The spec's CP-932 holds every refusal to firing under `--dry-run` as under a real run. These
    are the refusals this change gives `Product path:`; the sweep runs each one real only."""
    fixture(run)
    before = _snapshot(run.root)

    result = run("example-product", "--dry-run")

    assert result.returncode == 1
    assert refusal in result.stderr
    assert "DRY RUN" not in result.stdout
    assert _snapshot(run.root) == before


def test_a_missing_product_folder_with_no_sdd_is_refused_naming_it_and_the_card(run):
    _fix_no_sdd_and_no_product_folder(run)
    card = run.root / "system" / "projects" / "example-product" / "project.md"

    result = run("example-product")

    assert result.returncode == 1
    assert (
        f"product-skeleton: {run.product_root()}: not a folder — the product has no docs/SDD.md, "
        "so the skeleton launcher builds from the card inside this folder, and it creates no "
        "product folder itself. Make the folder, or correct Product path: in "
        f"{card}, and run again."
    ) in result.stderr.splitlines()
    assert not run.product_root().exists()


def test_with_no_sdd_a_language_root_gets_the_frame(run):
    product = _card_with_no_sdd(run, roots="pylang=app")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _files_under(product) == {"app", "app/main.py"}


def test_with_no_sdd_and_no_roots_the_frame_lands_at_the_product_root(run):
    product = _card_with_no_sdd(run)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _files_under(product) == {"main.py"}


def test_with_no_sdd_each_language_is_placed_in_card_order_at_its_own_place(run):
    product = _card_with_no_sdd(run, languages="pylang, jslang", roots="jslang=ui, pylang=.")
    run.tree("jslang", files={"main.py": "from the second tree\n", "main.js": "1\n"})

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert _files_under(product) == {"main.py", "ui", "ui/main.py", "ui/main.js"}
    assert result.stdout.index("Copied pylang tree.") < result.stdout.index("Copied jslang tree.")


def test_a_linked_sdd_that_resolves_to_a_file_is_read(run):
    run.happy("example-product", lang="pylang")
    sdd = _sdd_path(run)
    sdd.rename(sdd.with_name("real.md"))
    sdd.symlink_to("real.md")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (run.product_root() / "src" / "connect-unit" / ".gitkeep").is_file()


def test_with_no_sdd_a_built_frame_is_reported_and_left(run):
    product = _card_with_no_sdd(run)
    run.tree("pylang", files={"errors.py": ""})
    (product / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert (
        "pylang frame at .: already built (main.py is there) — none of it is placed"
        in result.stdout.splitlines()
    )
    assert _files_under(product) == {"main.py"}
    assert (product / "main.py").read_text() == "print('mine')\n"


def test_with_no_sdd_the_products_gitignore_is_kept_and_appended_to(run):
    product = _card_with_no_sdd(run)
    run.tree("pylang", files={".gitignore": "/dist\n"})
    (product / ".gitignore").write_text("mine/\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    text = (product / ".gitignore").read_text()
    assert text.startswith("mine/\n")
    assert text.endswith("/dist\n")


def test_with_no_sdd_a_readme_only_language_is_skipped(run):
    product = _card_with_no_sdd(run, languages="shelllang")
    run.tree("shelllang", readme_only=True)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "shelllang: README-only skeleton — skipped" in result.stdout.splitlines()
    assert _files_under(product) == set()


def test_a_no_sdd_dry_run_lists_files_and_no_part_directory(run):
    product = _card_with_no_sdd(run, roots="pylang=app")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    listing = result.stdout[result.stdout.index("DRY RUN — would create:") :].splitlines()
    assert listing == ["DRY RUN — would create:", "  file: app/main.py", "  dir: app"]
    assert _files_under(product) == set()


@pytest.mark.parametrize("argv", [("example-product",), ("example-product", "--dry-run")])
def test_a_no_sdd_run_leaves_the_card_byte_for_byte(run, argv):
    _card_with_no_sdd(run, roots="pylang=app")
    card = run.root / "system" / "projects" / "example-product" / "project.md"
    before = card.read_bytes()

    result = run(*argv)

    assert result.returncode == 0, result.stderr
    assert card.read_bytes() == before


# =====================================================================================
# The union rule — an external product only
# =====================================================================================

_RULE = "CHANGELOG.md merge=union"
_UNION_LINES = (
    f"# Added by the product-skeleton launcher — every changelog merges by union\n{_RULE}\n"
).encode()


def _gitattributes(product):
    return product / ".gitattributes"


def _run_ok(run, *flags, use_env=None):
    result = run("example-product", *flags, use_env=use_env)
    assert result.returncode == 0, result.stderr
    return result


def _gitattributes_lines(result):
    """What the launcher printed about `.gitattributes`: git's own report of the commit aside."""
    return [
        line
        for line in result.stdout.splitlines()
        if ".gitattributes" in line and not line.startswith(" create mode ")
    ]


def _build_every_frame(product):
    """What `run.happy` would place is already there, part directory included."""
    (product / "main.py").write_text("print('mine')\n")
    (product / "src" / "connect-unit").mkdir(parents=True)
    (product / "src" / "connect-unit" / "code.py").write_text("code\n")


def test_an_external_product_with_no_gitattributes_gets_the_two_lines(run):
    product = _external_product(run, with_sdd=True)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES


def test_an_external_product_built_from_the_card_alone_gets_the_two_lines_too(run):
    product = _external_product(run, with_sdd=False)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES


def test_an_external_products_own_gitattributes_is_kept_and_followed_by_the_rule(run):
    product = _external_product(run, with_sdd=True)
    _gitattributes(product).write_bytes(b"*.png binary")

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == b"*.png binary\n" + _UNION_LINES


def test_a_rerun_leaves_gitattributes_byte_for_byte(run):
    product = _external_product(run, with_sdd=True)
    _gitattributes(product).write_bytes(b"*.png binary")
    _run_ok(run)
    after_the_first = _gitattributes(product).read_bytes()

    _run_ok(run)

    assert after_the_first == b"*.png binary\n" + _UNION_LINES
    assert _gitattributes(product).read_bytes() == after_the_first


def test_a_product_inside_the_instance_gets_no_gitattributes(run):
    _init_repo(run.root)
    run.happy()

    _assert_the_instances_gitattributes_covers_the_product(run)


def test_a_product_inside_the_instance_and_without_an_sdd_gets_none_either(run):
    _init_repo(run.root)
    _card_with_no_sdd(run)

    _assert_the_instances_gitattributes_covers_the_product(run)


def _assert_the_instances_gitattributes_covers_the_product(run):
    """A run on a product inside the instance changes no `.gitattributes` and prints no line."""
    (run.root / ".gitattributes").write_bytes(b"CHANGELOG.md merge=union\n")
    own = _gitattributes(run.product_root())
    own.write_bytes(b"*.png binary\n")

    result = _run_ok(run)

    assert (run.product_root() / "main.py").is_file()
    assert own.read_bytes() == b"*.png binary\n"
    assert (run.root / ".gitattributes").read_bytes() == b"CHANGELOG.md merge=union\n"
    assert _gitattributes_lines(result) == []


def test_an_absolute_product_that_is_its_own_repository_is_external(run, tmp_path_factory):
    _init_repo(run.root)
    product = _init_repo(tmp_path_factory.mktemp("outside"))
    run.project("example-product", product_path=str(product), slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES


def test_a_relative_product_that_is_its_own_repository_is_external(run):
    _init_repo(run.root)
    product = _external_product(run, with_sdd=False)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES
    assert not _gitattributes(run.root).exists()


def test_a_product_reached_through_a_link_to_its_repository_is_external(run, tmp_path_factory):
    product = _init_repo(tmp_path_factory.mktemp("outside"))
    linked = tmp_path_factory.mktemp("links") / "product"
    linked.symlink_to(product)
    run.project("example-product", product_path=str(linked), slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES


def test_a_product_in_no_repository_gets_none(run):
    _card_with_no_sdd(run)

    result = _run_ok(run)

    assert (run.product_root() / "main.py").is_file()
    assert not _gitattributes(run.product_root()).exists()
    assert _gitattributes_lines(result) == []


def test_a_product_below_the_top_of_another_repository_gets_none_and_prints_nothing(
    run, tmp_path_factory
):
    other = _init_repo(tmp_path_factory.mktemp("other"))
    product = other / "sub"
    product.mkdir()
    run.project("example-product", product_path=str(product), slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = _run_ok(run)

    assert (product / "main.py").is_file()
    assert not _gitattributes(product).exists()
    assert not _gitattributes(other).exists()
    assert _gitattributes_lines(result) == []


def test_a_linked_worktree_of_the_instances_repository_counts_as_inside(run, tmp_path_factory):
    _init_repo(run.root)
    worktree = tmp_path_factory.mktemp("linked") / "product"
    _git(run.root, "worktree", "add", "-q", str(worktree))
    run.project("example-product", product_path=str(worktree), slug="examplepkg")
    run.tree("pylang", files={"main.py": "print(1)\n"})

    result = _run_ok(run)

    assert (worktree / "main.py").is_file()
    assert not _gitattributes(worktree).exists()
    assert _gitattributes_lines(result) == []


@pytest.mark.parametrize(
    "with_sdd,subject",
    [
        (True, "skeleton: 0 files and 0 part directories, from: no tree"),
        (False, "skeleton: 0 files, from: no tree"),
    ],
    ids=["sdd", "no_sdd"],
)
def test_the_rule_is_ensured_when_every_frame_is_already_built(run, with_sdd, subject):
    product = _external_product(run, with_sdd=with_sdd)
    _build_every_frame(product)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == _UNION_LINES
    assert _log(product, "%s").strip() == subject
    assert _committed_files(product) == [".gitattributes"]


def test_a_trimmed_rule_line_leaves_the_file_untouched(run):
    product = _external_product(run, with_sdd=False)
    held = f"*.png binary\n  {_RULE}  \n*.gif binary".encode()
    _gitattributes(product).write_bytes(held)

    _run_ok(run)

    assert _gitattributes(product).read_bytes() == held


@pytest.mark.parametrize(
    "held",
    [b"*.png binary\r\n# caf\xe9 \xff\r\n", f"*.png binary\r\n{_RULE}\r\n".encode() + b"# \xff"],
    ids=["appended", "untouched"],
)
def test_crlf_and_non_utf8_bytes_in_gitattributes_are_kept(run, held):
    product = _external_product(run, with_sdd=False)
    _gitattributes(product).write_bytes(held)

    _run_ok(run)

    expected = held if _RULE.encode() in held else held + _UNION_LINES
    assert _gitattributes(product).read_bytes() == expected


def test_a_gitattributes_that_links_to_a_file_gets_the_rule_through_the_link(run):
    product = _external_product(run, with_sdd=False)
    (product / "attributes").write_bytes(b"*.png binary\n")
    _gitattributes(product).symlink_to("attributes")

    _run_ok(run)

    assert _gitattributes(product).is_symlink()
    assert (product / "attributes").read_bytes() == b"*.png binary\n" + _UNION_LINES


@pytest.mark.parametrize(
    "own", [b"dist/\r\nmine\r\n", b"# caf\xe9\r\ndist/\r\n"], ids=["crlf", "not_utf8"]
)
def test_a_products_crlf_gitignore_is_kept_byte_for_byte(run, own):
    _card_with_no_sdd(run)
    run.tree("pylang", files={".gitignore": "dist/\nbuild/\n"})
    (run.product_root() / ".gitignore").write_bytes(own)

    _run_ok(run)

    written = (run.product_root() / ".gitignore").read_bytes()
    assert written.startswith(own)
    assert written[len(own):] == (
        b"\n# Added by the product-skeleton launcher \xe2\x80\x94 what the pylang toolchain "
        b"generates\nbuild/\n"
    )
