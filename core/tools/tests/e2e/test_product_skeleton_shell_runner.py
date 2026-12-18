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

from test_product_skeleton_shell_frame import (
    _a_placed_shell_frame,
    _run_the_shell_unit_command,
)
from test_product_skeleton import (
    run,
)



# --- the rest of the runner's contract, from the design's runner contract and the change text ---


def _named_tests(stdout):
    """The test lines the command printed, in the order it printed them."""
    return [line for line in stdout.splitlines() if line.endswith((": passed", ": failed"))]


def test_the_shell_unit_command_runs_every_test_at_any_depth_in_path_order(run):
    """Every `test_*.sh` at any depth under the folder runs, in a fixed order sorted by path."""
    product = _a_placed_shell_frame(run)
    unit = product / "tests/unit"
    (unit / "zeta").mkdir()
    (unit / "alpha" / "deeper").mkdir(parents=True)
    for rel in ("zeta/test_m.sh", "test_b.sh", "alpha/deeper/test_y.sh", "alpha/test_z.sh"):
        (unit / rel).write_text("#!/usr/bin/env bash\nexit 0\n")

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _named_tests(result.stdout) == [
        "tests/unit/alpha/deeper/test_y.sh: passed",
        "tests/unit/alpha/test_z.sh: passed",
        "tests/unit/test_b.sh: passed",
        "tests/unit/test_the_harness_runs.sh: passed",
        "tests/unit/zeta/test_m.sh: passed",
    ]


def test_the_shell_unit_command_runs_no_file_that_is_not_named_test_sh(run):
    """A helper kept in the unit folder, not named `test_*.sh`, is not run as a test."""
    product = _a_placed_shell_frame(run)
    unit = product / "tests/unit"
    fails = "#!/usr/bin/env bash\nexit 1\n"
    (unit / "helper.sh").write_text(fails)
    (unit / "test_notes.txt").write_text(fails)
    (unit / "check_test_x.sh").write_text(fails)

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    assert _named_tests(result.stdout) == ["tests/unit/test_the_harness_runs.sh: passed"]


def test_a_shell_unit_test_runs_from_where_the_command_runs_and_its_output_passes_through(run):
    """A test runs from the caller's directory, and what it prints reaches the caller."""
    product = _a_placed_shell_frame(run)
    (product / "tests/unit/test_where.sh").write_text(
        "#!/usr/bin/env bash\n"
        "echo 'own output of test_where'\n"
        "[ -f tests/run.sh ]\n"
    )

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert "own output of test_where" in lines
    assert "tests/unit/test_where.sh: passed" in lines


def test_the_shell_unit_command_refusals_are_the_change_texts_lines(run):
    """Each refusal is one stderr line, worded as `change_text.md` publishes it."""
    product = _a_placed_shell_frame(run)
    above, folder = product.parent, product.name
    (product / "tests/unit/test_the_harness_runs.sh").unlink()
    usage = "usage: bash {} <folder> — give one folder, and every test_*.sh file under it runs"

    cases = (
        (
            product,
            "bash tests/run.sh tests/unit/",
            "run.sh: no test_*.sh file under tests/unit, so nothing ran — add a test there, "
            "or name the folder that holds the tests",
        ),
        (product, "bash tests/run.sh", "run.sh: " + usage.format("tests/run.sh")),
        (product, 'bash tests/run.sh ""', "run.sh: " + usage.format("tests/run.sh")),
        (
            above,
            f"bash {folder}/tests/run.sh",
            "run.sh: " + usage.format(f"{folder}/tests/run.sh"),
        ),
        (
            product,
            "bash tests/run.sh tests/nowhere/",
            "run.sh: no folder at tests/nowhere/ — "
            "name the folder whose test_*.sh files should run",
        ),
    )

    for cwd, command, line in cases:
        result = _run_the_shell_unit_command(cwd, command)
        assert result.returncode == 1, (command, result.stdout + result.stderr)
        assert result.stdout == "", (command, result.stdout)
        assert result.stderr.splitlines() == [line], (command, result.stderr)
