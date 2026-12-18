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

from test_product_skeleton_language_roots import (
    _OWN_ATTRIBUTES,
    _UNREADABLE,
    _UNWRITABLE,
    _external_product,
    _held_attributes,
    _skip_under_the_superuser,
)
from test_product_skeleton_card_frames import (
    _RULE,
    _gitattributes,
    _gitattributes_lines,
    _run_ok,
)
from test_product_skeleton_manifest import (
    _bash_code_lines,
    _snapshot,
)
from test_product_skeleton_refusal_atomicity import (
    _card_with_no_sdd,
)
from test_product_skeleton_commits import (
    _committed_files,
    _git,
    _init_product_repo,
)
from test_product_skeleton import (
    run,
)



@pytest.mark.parametrize(
    "block,obstacle",
    [
        (lambda path: path.mkdir(), "a directory is here, not a file"),
        (lambda path: path.symlink_to("nowhere"), "a link is here, and it leads to nothing"),
        (lambda path: path.symlink_to(path.name), "a link is here, and it loops"),
        (lambda path: os.mkfifo(path), "something other than a file is here"),
    ],
    ids=["directory", "dangling_link", "looping_link", "pipe"],
)
def test_a_gitattributes_path_that_cannot_hold_the_rule_is_refused_naming_it(run, block, obstacle):
    product = _external_product(run, with_sdd=False)
    block(_gitattributes(product))

    result = run("example-product", "--dry-run")

    assert result.returncode == 1
    assert result.stderr.endswith(
        f"product-skeleton: {_gitattributes(product)}: {obstacle} — the product is its own "
        f"repository, so the skeleton launcher keeps {_RULE} in a .gitattributes file at this "
        "path, and it writes nothing while something else holds it\n"
    )
    assert not (product / "main.py").exists()


@pytest.mark.parametrize(
    "card,expected",
    [
        ({"slug": None}, "no 'Package slug:' line"),
        ({"languages": "pylang, ghostlang"}, "no skeleton tree for language 'ghostlang'"),
    ],
    ids=["a_card_refusal", "the_last_older_refusal"],
)
@pytest.mark.parametrize(
    "mode",
    [None, _UNREADABLE, _UNWRITABLE],
    ids=["a_directory", "an_unreadable_file", "an_unwritable_file"],
)
def test_an_older_refusal_still_speaks_first(run, card, expected, mode):
    product = _init_product_repo(run)
    _card_with_no_sdd(run, **card)
    if mode is None:
        _gitattributes(product).mkdir()
    else:
        _skip_under_the_superuser()
        _held_attributes(product, mode)

    result = run("example-product")

    assert result.returncode == 1
    assert expected in result.stderr
    assert ".gitattributes" not in result.stderr


_GITATTRIBUTES_STATES = {
    "no_file": None,
    "own_lines": b"*.png binary\n",
    "holds_the_rule": f"{_RULE}\n".encode(),
}


@pytest.mark.parametrize(
    "state,line",
    [
        ("no_file", f"  would create .gitattributes: {_RULE}"),
        ("own_lines", f"  would append to .gitattributes: {_RULE}"),
        ("holds_the_rule", f"  .gitattributes: already carries {_RULE}"),
    ],
)
def test_the_dry_run_lines_for_gitattributes(run, state, line):
    product = _external_product(run, with_sdd=False)
    held = _GITATTRIBUTES_STATES[state]
    if held is not None:
        _gitattributes(product).write_bytes(held)
    before = _snapshot(product)

    result = _run_ok(run, "--dry-run")

    assert _gitattributes_lines(result) == [line]
    assert not line.lstrip().startswith(("file:", "dir:"))
    assert _snapshot(product) == before


@pytest.mark.parametrize(
    "state,line",
    [
        ("no_file", f"Wrote .gitattributes: {_RULE}"),
        ("own_lines", f"Appended to .gitattributes: {_RULE}"),
        ("holds_the_rule", f".gitattributes: already carries {_RULE} — untouched"),
    ],
)
def test_the_real_run_lines_for_gitattributes(run, state, line):
    product = _external_product(run, with_sdd=False)
    held = _GITATTRIBUTES_STATES[state]
    if held is not None:
        _gitattributes(product).write_bytes(held)

    result = _run_ok(run)

    assert _gitattributes_lines(result) == [line]


def test_an_appended_gitattributes_is_in_the_runs_commit(run):
    product = _external_product(run, with_sdd=False)
    _gitattributes(product).write_bytes(b"*.png binary\n")
    _git(product, "add", ".gitattributes")
    _git(product, "commit", "-qm", "own attributes")

    _run_ok(run)

    assert _committed_files(product) == [".gitattributes", "main.py"]
    assert _git(product, "status", "--porcelain") == ""


@pytest.mark.parametrize("built", [True, False], ids=["every_frame_built", "a_frame_to_place"])
def test_an_untouched_gitattributes_is_not_staged(run, built):
    product = _external_product(run, with_sdd=False)
    _gitattributes(product).write_bytes(f"{_RULE}\n".encode())
    if built:
        (product / "main.py").write_text("print('mine')\n")
    seed = _git(product, "rev-parse", "HEAD")

    _run_ok(run)

    assert "?? .gitattributes\n" in _git(product, "status", "--porcelain")
    if built:
        assert _git(product, "rev-parse", "HEAD") == seed
    else:
        assert _committed_files(product) == ["main.py"]


@pytest.mark.parametrize("flags", [(), ("--dry-run",)], ids=["real_run", "dry_run"])
def test_an_external_run_leaves_the_card_byte_for_byte(run, flags):
    _external_product(run, with_sdd=False)
    card = run.root / "system" / "projects" / "example-product" / "project.md"
    before = card.read_bytes()

    _run_ok(run, *flags)

    assert card.read_bytes() == before


def _attributes_behind(product, linked, mode):
    """The file that holds the product's attributes, at `mode`: `.gitattributes` itself, or the
    file it links to."""
    if not linked:
        return _held_attributes(product, mode)
    target = product / "attributes"
    target.write_bytes(_OWN_ATTRIBUTES)
    target.chmod(mode)
    _gitattributes(product).symlink_to("attributes")
    return target


_ATTRIBUTES_REFUSALS = {
    _UNREADABLE: (
        "it cannot be read — the product is its own repository, so the skeleton launcher reads "
        f"this file to keep {_RULE} in it, and it writes nothing while it cannot"
    ),
    _UNWRITABLE: (
        "it cannot be written — the product is its own repository, so the skeleton launcher keeps "
        f"{_RULE} in this file, and it writes nothing while it cannot"
    ),
}


@pytest.mark.parametrize("mode", [_UNREADABLE, _UNWRITABLE], ids=["unreadable", "unwritable"])
@pytest.mark.parametrize("linked", [False, True], ids=["a_file", "a_link_to_a_file"])
@pytest.mark.parametrize("flags", [(), ("--dry-run",)], ids=["real_run", "dry_run"])
def test_a_gitattributes_the_run_cannot_use_is_refused_before_anything_is_written(
    run, mode, linked, flags
):
    _skip_under_the_superuser()
    product = _external_product(run, with_sdd=False)
    run.tree("pylang", files={".gitignore": "dist/\n"})
    (product / ".gitignore").write_text("mine/\n")
    held = _attributes_behind(product, linked, mode)
    head = _git(product, "rev-parse", "HEAD")
    before = _snapshot(product)

    try:
        result = run("example-product", *flags)
        after = _snapshot(product)
    finally:
        held.chmod(0o644)

    assert result.returncode == 1
    assert (
        f"product-skeleton: {_gitattributes(product)}: {_ATTRIBUTES_REFUSALS[mode]}"
    ) in result.stderr.splitlines()
    assert "Traceback" not in result.stderr
    assert "would append to .gitattributes" not in result.stdout
    assert after == before
    assert _git(product, "rev-parse", "HEAD") == head
    assert held.read_bytes() == _OWN_ATTRIBUTES


def test_an_unwritable_gitattributes_that_holds_the_rule_is_left_and_the_run_goes_on(run):
    _skip_under_the_superuser()
    product = _external_product(run, with_sdd=False)
    held = f"{_RULE}\n".encode()
    attributes = _held_attributes(product, _UNWRITABLE, held)

    result = _run_ok(run)

    assert f".gitattributes: already carries {_RULE} — untouched" in result.stdout.splitlines()
    assert attributes.read_bytes() == held
    assert _committed_files(product) == ["main.py"]


def test_a_product_inside_the_instance_is_not_refused_for_a_gitattributes_it_cannot_read(run):
    _skip_under_the_superuser()
    run.happy()
    attributes = _held_attributes(run.product_root(), 0)

    try:
        result = run("example-product")
    finally:
        attributes.chmod(0o644)

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert (run.product_root() / "main.py").is_file()
    assert attributes.read_bytes() == _OWN_ATTRIBUTES


_RECORDING_GIT = '#!/bin/sh\nprintf \'%s\\n\' "$*" >> "$RECORDED_GIT_CALLS"\nexec git "$@"\n'


def test_git_is_reached_through_the_handed_program(run, tmp_path_factory, warm_executables):
    product = _external_product(run, with_sdd=False)
    scratch = tmp_path_factory.mktemp("git-recorder")
    recorder = warm_executables.link(scratch / "git-recorder.sh", _RECORDING_GIT)
    calls = scratch / "calls"
    env = dict(
        run.env,
        LAUNCH_PRODUCT_SKELETON_GIT=str(recorder),
        RECORDED_GIT_CALLS=str(calls),
    )

    _run_ok(run, use_env=env)

    instance = run.root.resolve()
    recorded = [
        line.replace(str(run.root), str(instance)) for line in calls.read_text().splitlines()
    ]
    product_at = str(product).replace(str(run.root), str(instance))
    assert sorted(recorded) == sorted(
        [
            f"-C {product_at} rev-parse --show-toplevel",
            f"-C {product_at} rev-parse --path-format=absolute --git-common-dir",
            f"-C {instance} rev-parse --path-format=absolute --git-common-dir",
            f"-C {product_at} rev-parse --git-dir",
        ]
    )


def test_the_bash_half_names_git_only_as_the_overrides_default():
    bare_calls = [
        (lineno, line.strip())
        for lineno, line in _bash_code_lines()
        if re.search(r'(?<![\w$"{.-])git\s+-', line)
    ]

    assert not bare_calls, f"git is run by name, past LAUNCH_PRODUCT_SKELETON_GIT: {bare_calls}"
    assert any(
        'GIT="${LAUNCH_PRODUCT_SKELETON_GIT:-git}"' in line for _lineno, line in _bash_code_lines()
    )
