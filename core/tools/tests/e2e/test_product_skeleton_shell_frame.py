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

from test_product_skeleton_shell_packet import (
    SHELL_UNIT_COMMAND,
)
from test_product_skeleton import (
    run,
)



# --- the Shell frame, placed by the real launcher from the real templates root -------------------

_SYSTEM_BASH_PATH = "/bin:/usr/bin"


def _real_root_env(run):
    """The run's env with its fake templates root dropped, so the launcher reads the real trees."""
    env = dict(run.env)
    env.pop("LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT", None)
    return env


def _a_placed_shell_frame(run):
    """A card declaring only Shell, no SDD, and a real run that places the real Shell tree."""
    run.project("example-product", languages="Shell", slug="example-product")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)
    result = run("example-product", use_env=_real_root_env(run))
    assert result.returncode == 0, result.stderr
    return product


def _run_the_shell_unit_command(cwd, command=SHELL_UNIT_COMMAND):
    """The pack's command with `shell=False`, on the system bash, from `cwd`."""
    env = dict(os.environ)
    env["PATH"] = f"{_SYSTEM_BASH_PATH}:{env['PATH']}"
    return subprocess.run(
        shlex.split(command), cwd=str(cwd), capture_output=True, text=True, env=env
    )


def test_a_real_shell_card_with_no_sdd_lists_the_harness_test_on_a_dry_run(run):
    run.project("example-product", languages="Shell", slug="example-product")
    run.product_root().mkdir(parents=True, exist_ok=True)

    result = run("example-product", "--dry-run", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    assert "DRY RUN — would create:" in result.stdout
    assert "  file: tests/unit/test_the_harness_runs.sh" in result.stdout.splitlines()
    assert "Shell: README-only skeleton — skipped" not in result.stdout


def test_a_real_shell_package_unit_lists_the_harness_test_under_its_unit(run):
    run.project("example-product", languages="Shell", slug="example-product")
    run.sdd(rows=(("scripts", "scripts"),), units=(("scripts", "Shell", "package"),))

    result = run("example-product", "--dry-run", use_env=_real_root_env(run))

    assert result.returncode == 0, result.stderr
    assert "  file: scripts/tests/unit/test_the_harness_runs.sh" in result.stdout.splitlines()


def test_a_real_run_places_the_shell_frame_and_its_unit_command_passes(run):
    run.project("example-product", languages="Shell", slug="example-product")
    product = run.product_root()
    product.mkdir(parents=True, exist_ok=True)

    placed = run("example-product", use_env=_real_root_env(run))

    assert placed.returncode == 0, placed.stderr
    assert "Copied Shell tree." in placed.stdout
    assert "skipped" not in placed.stdout
    assert (product / "tests/unit/test_the_harness_runs.sh").is_file()
    result = _run_the_shell_unit_command(product)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "tests/unit/test_the_harness_runs.sh: passed" in result.stdout.splitlines()


def test_the_shell_unit_command_does_not_run_a_layer5_test(run):
    product = _a_placed_shell_frame(run)
    (product / "tests/e2e").mkdir(parents=True, exist_ok=True)
    (product / "tests/e2e/test_fails_when_run.sh").write_text("#!/usr/bin/env bash\nexit 1\n")

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "test_fails_when_run" not in result.stdout + result.stderr


def test_the_shell_unit_command_runs_prefixed_from_above_the_product(run):
    product = _a_placed_shell_frame(run)
    above, folder = product.parent, product.name
    command = f"bash {folder}/tests/run.sh {folder}/tests/unit/"

    result = _run_the_shell_unit_command(above, command)

    assert result.returncode == 0, result.stdout + result.stderr
    named = f"{folder}/tests/unit/test_the_harness_runs.sh: passed"
    assert named in result.stdout.splitlines()


def test_a_failing_shell_unit_test_fails_the_command_and_is_named_failed(run):
    product = _a_placed_shell_frame(run)
    (product / "tests/unit/test_fails.sh").write_text("#!/usr/bin/env bash\nexit 1\n")

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 1, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    assert "tests/unit/test_fails.sh: failed" in lines
    assert "tests/unit/test_the_harness_runs.sh: passed" in lines


def test_the_shell_unit_command_refuses_a_folder_with_no_test(run):
    product = _a_placed_shell_frame(run)
    (product / "tests/unit/test_the_harness_runs.sh").unlink()

    empty = _run_the_shell_unit_command(product)
    no_folder = _run_the_shell_unit_command(product, "bash tests/run.sh")
    not_a_folder = _run_the_shell_unit_command(product, "bash tests/run.sh tests/nowhere")
    empty_argument = _run_the_shell_unit_command(product, 'bash tests/run.sh ""')
    two_folders = _run_the_shell_unit_command(product, "bash tests/run.sh tests/unit tests/e2e")

    for result in (empty, no_folder, not_a_folder, empty_argument, two_folders):
        assert result.returncode == 1, result.stdout + result.stderr
        assert ": passed" not in result.stdout and ": failed" not in result.stdout
        assert result.stderr.startswith("run.sh:"), result.stderr


def test_a_shell_unit_test_that_reads_stdin_does_not_stop_the_later_tests(run):
    product = _a_placed_shell_frame(run)
    unit = product / "tests/unit"
    reads_stdin = "#!/usr/bin/env bash\nread -r line || true\nexit 0\n"
    (unit / "test_a_reads_stdin.sh").write_text(reads_stdin)
    (unit / "test_z_after.sh").write_text("#!/usr/bin/env bash\nexit 0\n")

    result = _run_the_shell_unit_command(product)

    assert result.returncode == 0, result.stdout + result.stderr
    lines = result.stdout.splitlines()
    for name in ("test_a_reads_stdin.sh", "test_the_harness_runs.sh", "test_z_after.sh"):
        assert f"tests/unit/{name}: passed" in lines, lines
