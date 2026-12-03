"""Where the owner-run launchers sit, held over the real tree and over synthetic cores."""

from __future__ import annotations

from pathlib import Path

import pytest

from testing.launcher_scripts import (
    LAUNCHER_HOMES,
    core_dir_boundary,
    launcher_script,
    launcher_scripts,
)

CORE_DIR = Path(__file__).resolve().parents[2]


def put_launcher(core_dir: Path, relative: str) -> Path:
    script = core_dir / relative / "launcher.sh"
    script.parent.mkdir(parents=True)
    script.write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    return script


def test_both_homes_hold_the_known_launchers():
    scripts = launcher_scripts(CORE_DIR)
    homes = [CORE_DIR / home for home, _ in LAUNCHER_HOMES]

    assert len(scripts) >= 12
    assert all(any(script.is_relative_to(home) for home in homes) for script in scripts)


def test_a_launcher_nested_in_either_home_is_listed_in_sorted_order(tmp_path):
    expected = [
        put_launcher(tmp_path, "tools/kensai/entrypoints/zeta"),
        put_launcher(tmp_path, "tools/kensai/entrypoints/group/nested"),
        put_launcher(tmp_path, "launchers/flat"),
        put_launcher(tmp_path, "launchers/group/nested"),
    ]
    put_launcher(tmp_path, "elsewhere/not-a-home")

    assert launcher_scripts(tmp_path) == sorted(expected)


def test_a_launcher_is_found_by_its_folder_name(tmp_path):
    wanted = put_launcher(tmp_path, "tools/kensai/entrypoints/wanted")
    put_launcher(tmp_path, "launchers/other")

    assert launcher_script(tmp_path, "wanted") == wanted


def test_an_unknown_name_raises_naming_it(tmp_path):
    put_launcher(tmp_path, "launchers/other")

    with pytest.raises(LookupError, match="nope"):
        launcher_script(tmp_path, "nope")


def test_a_name_in_two_places_raises_naming_it(tmp_path):
    put_launcher(tmp_path, "launchers/twice")
    put_launcher(tmp_path, "tools/kensai/entrypoints/twice")

    with pytest.raises(LookupError, match="twice"):
        launcher_script(tmp_path, "twice")


def test_each_home_has_its_own_boundary(tmp_path):
    first = put_launcher(tmp_path, "launchers/one")
    second = put_launcher(tmp_path, "tools/kensai/entrypoints/two")

    assert core_dir_boundary(first, tmp_path) == "/launchers/"
    assert core_dir_boundary(second, tmp_path) == "/tools/kensai/"


def test_the_skeleton_launcher_is_found_once_under_the_kensai_entrypoints():
    skeleton = launcher_script(CORE_DIR, "product-skeleton")

    assert skeleton == CORE_DIR / "tools/kensai/entrypoints/product-skeleton/launcher.sh"
    assert [s for s in launcher_scripts(CORE_DIR) if s.parent.name == "product-skeleton"] == [
        skeleton
    ]
    assert core_dir_boundary(skeleton, CORE_DIR) == "/tools/kensai/"
    assert core_dir_boundary(launcher_script(CORE_DIR, "change"), CORE_DIR) == "/launchers/"


def test_a_script_under_no_home_has_no_boundary(tmp_path):
    stray = put_launcher(tmp_path, "elsewhere/stray")

    with pytest.raises(LookupError, match="stray"):
        core_dir_boundary(stray, tmp_path)
