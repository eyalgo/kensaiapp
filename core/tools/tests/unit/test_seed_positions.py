"""Tests of which seed a repository path holds."""

from __future__ import annotations

import pytest

from kensai.domain.seed_positions import SEEDBED_FOLDERS, seed_name

SEEDBEDS = ("system/nemawashi", "system/projects/demo/journey/nemawashi")


@pytest.mark.parametrize("seedbed", SEEDBEDS)
@pytest.mark.parametrize("folder", ["", "unpicked/", "trail/", "drop/"])
@pytest.mark.parametrize("tail", ["2026-01-01_an-idea.md", "2026-01-01_an-idea/seed.md"])
def test_each_seed_position_gives_its_name(seedbed, folder, tail):
    assert seed_name(f"{seedbed}/{folder}{tail}") == "2026-01-01_an-idea"


@pytest.mark.parametrize(
    "path",
    [
        "system/nemawashi/README.md",
        "system/nemawashi/trail/README.md",
        "system/nemawashi/.gitkeep",
        "system/nemawashi/.md",
        "system/nemawashi/trail/.md",
        "system/nemawashi/a.txt",
        "system/nemawashi/a",
        "system/nemawashi/an-idea/notes.md",
        "system/nemawashi/trail/an-idea/notes.md",
        "system/nemawashi/an-idea/deeper/seed.md",
        "system/projects/demo/journey/shukuba/2026-01-01_a-station.md",
        "system/projects/demo/nemawashi/a.md",
        "system/projects/journey/nemawashi/a.md",
        "system/projects/demo/deeper/journey/nemawashi/a.md",
        "core/templates/journey-templates/nemawashi_template.md",
        "core/templates/instance_setup_seed_template.md",
        "docs/system/nemawashi/a.md",
        "nemawashi/a.md",
        "system/nemawashi.md",
    ],
)
def test_a_non_seed_path_gives_none(path):
    assert seed_name(path) is None


@pytest.mark.parametrize(
    "path",
    [
        "system/archive/projects/x/y/journey/nemawashi/a.md",
        "system/archive/nemawashi/a.md",
    ],
)
def test_a_path_under_the_archive_gives_none(path):
    assert seed_name(path) is None


@pytest.mark.parametrize("folder", ["unpicked", "trail", "drop"])
def test_trail_seed_md_is_the_seed_named_seed_in_trail(folder):
    assert seed_name(f"system/nemawashi/{folder}/seed.md") == "seed"


@pytest.mark.parametrize("name", ["-x", "two words", "a'b\"c", "$HOME", "ünïcode", "a\x1bb"])
def test_names_with_a_leading_dash_spaces_quotes_or_a_dollar_are_read(name):
    assert seed_name(f"system/nemawashi/{name}.md") == name
    assert seed_name(f"system/nemawashi/{name}/seed.md") == name


def test_the_seedbed_folders_to_list_cover_both_levels():
    assert SEEDBED_FOLDERS == ("system/nemawashi", "system/projects")
