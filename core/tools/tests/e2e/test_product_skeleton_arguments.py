"""Project and instance-root argument tests for the product-skeleton launcher."""

from __future__ import annotations

import subprocess
from test_product_skeleton import (
    _SCRIPT,
    _USAGE_LINE,
    _files_under,
    run,
)
from test_product_skeleton_manifest import (
    _snapshot,
)


# --- Task 1 (behaviour 1) — the argument contract -----------------------------------------------


def test_no_args_dies_naming_the_project_as_required(run):
    result = run()

    assert result.returncode != 0
    assert "is required" in result.stderr


def test_no_args_dies_with_the_usage_line(run):
    result = run()

    assert result.returncode != 0
    assert _USAGE_LINE in result.stderr


def test_a_copy_with_no_core_above_it_refuses_before_writing(run, tmp_path):
    orphan = tmp_path / "orphan" / "product-skeleton"
    orphan.mkdir(parents=True)
    script = orphan / "launcher.sh"
    script.write_bytes(_SCRIPT.read_bytes())
    script.chmod(0o755)
    run.happy("example-product")
    before = _snapshot(tmp_path)

    result = subprocess.run(
        [str(script), "example-product"],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        env=run.env,
    )

    assert result.returncode == 1
    assert result.stderr == (
        f"product-skeleton: no /tools/kensai/ ancestor above {orphan} — refusing to guess <CORE>\n"
    )
    assert _snapshot(tmp_path) == before


def test_instance_root_override_is_honoured(run, tmp_path_factory):
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    run.happy("example-product")

    result = run("--instance-root", str(run.root), "example-product", "--dry-run", cwd=str(elsewhere))

    assert result.returncode == 0, result.stderr
    assert "example-product" in result.stdout


def test_empty_instance_root_is_refused(run):
    run.happy("example-product")

    for flags in (("--dry-run",), ()):
        result = run("--instance-root", "", "example-product", *flags)

        assert result.returncode != 0
        assert "product-skeleton: the directory after --instance-root is empty" in result.stderr
        assert "DRY RUN" not in result.stdout
        assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_late_instance_root_is_refused_naming_it(run):
    """CP-942: the flag works only first. The directory named is the real instance root, so a
    launch that dropped the flag would copy the skeleton."""
    run.happy("example-product")

    for flags in (("--dry-run",), ()):
        result = run("example-product", *flags, "--instance-root", str(run.root))

        assert result.returncode != 0
        assert (
            "product-skeleton: unknown argument: --instance-root after the first argument"
            in result.stderr
        )
        assert "DRY RUN" not in result.stdout
        assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_more_than_one_positional_is_refused(run):
    run.happy("example-product")

    result = run("example-product", "other")

    assert result.returncode != 0
    assert _files_under(run.product_root()) == {"docs", "docs/SDD.md"}


def test_trailing_prose_after_the_project_is_refused_rather_than_ignored(run):
    run.happy("example-product")

    result = run("example-product", "and", "also", "summarise", "the", "previous", "round")

    assert result.returncode != 0


def test_unknown_flag_is_refused(run):
    run.happy("example-product")

    result = run("example-product", "--nonsense")

    assert result.returncode != 0


# --- Task 1 (behaviour 2) — a path is refused, not accepted -------------------------------------


def test_a_positional_with_a_slash_is_refused(run):
    result = run("system/projects/example-product")

    assert result.returncode != 0
    assert "looks like a path" in result.stderr
    assert "project name" in result.stderr.lower()


def test_a_positional_starting_with_a_dot_is_refused(run):
    result = run("./example-product")

    assert result.returncode != 0
    assert "looks like a path" in result.stderr


def test_a_path_shaped_positional_is_refused_even_when_it_points_at_a_real_project(run):
    """Behaviour 2 is a SHAPE rule: it never consults the filesystem, so a caller typing the card's
    own directory is refused for the shape, not for what is or is not there."""
    run.happy("example-product")

    result = run("system/projects/example-product")

    assert result.returncode != 0
    assert "looks like a path" in result.stderr


def test_a_bare_project_name_is_not_refused_as_a_path(run):
    run.project("example-product")

    result = run("example-product")

    assert "looks like a path" not in result.stderr


# --- Task 1 (behaviour 3) — the project must resolve ---------------------------------------------


def test_unknown_project_dies_naming_the_address_it_looked_at(run):
    result = run("nope")

    assert result.returncode != 0
    assert "system/projects/nope/project.md" in result.stderr
