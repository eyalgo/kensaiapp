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
    _LAUNCHER_PATH,
    _SCRIPT,
    run,
)
from test_product_skeleton_refusal_atomicity import (
    _card_with_no_sdd,
)
from test_product_skeleton_manifest import (
    _halves,
)



# --- the run commits, in the product's own repo ----------------------------------------------------
#
# The launcher spawns no model, so nobody was left to commit what it wrote and the owner found the
# tree sitting uncommitted after the first two live runs. It commits through the one builder
# (`<CORE>/tools/kensai/entrypoints/commit_builder/commit_builder.py`)
# rather than calling git itself — same trailers as every other commit in the fleet, with
# `Surface: product-skeleton` and no `Co-Authored-By:`, because no model authored these bytes.
# The owner's call, 2026-09-03.


def _git(root, *args):
    return subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, text=True, check=True
    ).stdout


def _init_repo(root):
    """`root` as a git repository of its own, holding one seed commit."""
    root.mkdir(parents=True, exist_ok=True)
    for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        _git(root, *args)
    (root / "README.md").write_text("product\n")
    _git(root, "add", "README.md")
    _git(root, "commit", "-qm", "seed")
    return root


def _init_product_repo(run, product_path="products/thing"):
    return _init_repo(run.product_root(product_path))


def _log(root, fmt="%B"):
    return subprocess.run(
        ["git", "-C", str(root), "log", "-1", f"--format={fmt}"], capture_output=True, text=True
    ).stdout


def _committed_files(root):
    """The paths the last commit touched, sorted."""
    return sorted(
        subprocess.run(
            ["git", "-C", str(root), "show", "--name-only", "--format=", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
    )


def test_the_run_commits_what_it_wrote_in_the_product_repo(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    tracked = subprocess.run(
        ["git", "-C", str(root), "ls-files"], capture_output=True, text=True
    ).stdout.split()
    # What the launcher wrote is committed. The fixture's own docs/SDD.md is not, and must not be:
    # the launcher commits what it wrote, not whatever happened to be lying around.
    assert "main.py" in tracked
    assert "src/connect-unit/.gitkeep" in tracked
    assert "docs/SDD.md" not in tracked


def test_the_commit_carries_surface_product_skeleton_and_no_model(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    assert run("example-product").returncode == 0

    message = _log(root)
    assert "Surface: product-skeleton" in message
    assert "Co-Authored-By:" not in message
    assert "Role: Product" in message


def test_the_commit_carries_the_products_own_finish_line_directional(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    assert run("example-product").returncode == 0

    assert "Finish-line: example-product" in _log(root)


def test_the_commit_body_names_the_launchers_path(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    assert run("example-product").returncode == 0

    assert (
        f"Written by {_LAUNCHER_PATH}, run by the owner after the foundation step settled. No "
        "model ran: language frames are copied from <CORE>/templates/skeleton-templates/, and "
        "the product's own SDD section 3 determines each unit's path, language and kind."
    ) in _log(root)


_NO_SDD_BODY = (
    f"Written by {_LAUNCHER_PATH}, run by the owner. No model ran: language frames are copied "
    "from <CORE>/templates/skeleton-templates/. The product has no docs/SDD.md, so each frame "
    "sits at the folder the card's Language roots: names for its language, or at the product "
    "root, and no part directory is made."
)


def _assert_no_sdd_commit(root, subject):
    assert _log(root, "%s").strip() == subject
    lines = _log(root).splitlines()
    assert _NO_SDD_BODY in lines
    assert (
        "Finish-line: example-product — progress: the product has the frame its declared "
        "languages call for"
    ) in lines
    assert "Role: Product" in lines
    assert "Surface: product-skeleton" in lines
    assert not any(line.startswith("Co-Authored-By:") for line in lines)


def test_the_no_sdd_commit_claims_no_sdd_and_no_parts(run):
    root = _init_product_repo(run)
    # Card order is not alphabetical here, a README-only language is copied from nowhere, and the
    # combined .gitignore is committed without being counted.
    _card_with_no_sdd(run, languages="zlang, shelllang, pylang", roots="zlang=z")
    run.tree("zlang", files={"z.txt": "z\n", ".gitignore": "dist/\n"})
    run.tree("shelllang", readme_only=True)

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    _assert_no_sdd_commit(root, "skeleton: 2 files, from: zlang, pylang")
    assert _committed_files(root) == [".gitattributes", ".gitignore", "main.py", "z/z.txt"]


def test_a_no_sdd_commit_with_every_frame_built_counts_no_file_and_no_tree(run):
    root = _init_product_repo(run)
    _card_with_no_sdd(run)
    run.tree("pylang", files={".gitignore": "dist/\n"})
    (root / "main.py").write_text("print('mine')\n")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    _assert_no_sdd_commit(root, "skeleton: 0 files, from: no tree")
    assert _committed_files(root) == [".gitattributes", ".gitignore"]


def test_the_sdd_commit_keeps_its_subject_and_directional(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    assert run("example-product").returncode == 0

    assert _log(root, "%s").strip() == "skeleton: 3 files and 1 part directories, from: pylang"
    assert (
        "Finish-line: example-product — progress: the product has the frame its declared "
        "languages call for and a directory per part its SDD names"
    ) in _log(root).splitlines()


def test_no_marker_line_reaches_the_owner(run):
    _init_product_repo(run)
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert result.returncode == 0, result.stderr
    assert "__SKELETON_" not in result.stdout


def test_a_dry_run_commits_nothing(run):
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")
    head = _log(root, "%H")

    result = run("example-product", "--dry-run")

    assert result.returncode == 0, result.stderr
    assert _log(root, "%H") == head


def test_a_run_that_writes_nothing_makes_no_commit(run):
    """Re-running on a product that already has its skeleton changes no file, so there is nothing to
    commit and an empty commit would be a lie about what happened."""
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")
    assert run("example-product").returncode == 0
    head = _log(root, "%H")

    second = run("example-product")

    assert second.returncode == 0, second.stderr
    assert _log(root, "%H") == head


def test_the_commit_stages_only_what_the_launcher_wrote(run):
    """The product may hold the owner's own uncommitted work; the run must not sweep it in."""
    root = _init_product_repo(run)
    run.happy("example-product", lang="pylang")
    (root / "mine.txt").write_text("not the launcher's\n")

    assert run("example-product").returncode == 0

    status = subprocess.run(
        ["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True
    ).stdout
    assert "mine.txt" in status


def test_a_product_that_is_not_a_git_repo_still_gets_its_tree(run):
    """The tree is the job; the commit is bookkeeping on top of it. A product with no repo yet keeps
    what was written and is told the commit did not happen, rather than losing the run."""
    run.happy("example-product", lang="pylang")

    result = run("example-product")

    assert (run.product_root() / "main.py").is_file()
    assert "commit" in (result.stdout + result.stderr).lower()


def test_the_python_heredoc_is_never_nested_in_a_substitution():
    """The landmine that cost a full implementation pass, 2026-09-03.

    Inside `$( )` or `< <( )`, bash keeps parsing the body of a quoted heredoc and chokes on an ODD
    number of backticks in it. The Python half's comments carry 97. The failure passes `bash -n`
    and appears only at runtime as `bad substitution: no closing )`, which names neither the
    heredoc nor the backtick — so the obvious shape for handing the written paths back to the shell
    is a trap that looks correct and is not.

    The launcher's answer is a pipe off a brace group, which does no such re-parse. This holds it
    there: an editor reaching for `$(locked_python.sh - ... <<'PYEOF')` gets told why it will not
    work rather than discovering it from a runtime message about a paren nobody wrote."""
    text = _SCRIPT.read_text()
    opener = re.search(
        r"^(?P<prefix>.*)\"\$CORE_DIR/tools/locked_python.sh\" - .*<<'PYEOF'$", text, re.MULTILINE
    )
    assert opener, "the Python half no longer opens with a `locked_python.sh - ... <<'PYEOF'` line"
    prefix = opener.group("prefix")

    assert "$(" not in prefix and "<(" not in prefix, (
        f"the Python heredoc is nested inside a substitution: {prefix!r}. Bash re-parses the "
        "heredoc body there and an odd backtick count in the Python half's comments breaks the "
        "launcher at runtime while `bash -n` still passes. Pipe off a brace group instead."
    )


def test_the_two_halves_spell_the_markers_the_same_way():
    """The path handover is a string contract across a language boundary: Python prints the marker,
    bash matches it. Nothing but this test connects the two spellings, and a mismatch would mean a
    run that writes the tree and silently commits nothing."""
    text = _SCRIPT.read_text()
    _, body = _halves()

    for marker in ("__SKELETON_PATH__", "__SKELETON_SUMMARY__", "__SKELETON_SHAPE__"):
        assert marker in body, f"the Python half no longer emits {marker}"
        after = text[text.index("\nPYEOF") :]
        assert marker in after, f"the shell half no longer reads {marker}"
