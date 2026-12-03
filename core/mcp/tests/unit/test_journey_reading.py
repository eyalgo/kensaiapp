"""Tests for journey_reading: the text rules, the disk port and the journey reader."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from kensai_mcp.adapters.journey import DiskJourneyFiles
from kensai_mcp.domain.journey.journey_reading import (
    ChecklistLine,
    JourneyReader,
    OpenStation,
    Station,
    TrailEntry,
    UnknownProjectError,
    checklist_lines,
    reached_when,
)
from kensai_mcp.ports.journey import JourneyFiles

# --- checklist_lines (layer 1: a pure function over a string) ---


def test_a_ticked_line_with_a_description_gives_its_name_and_ticked():
    assert checklist_lines("- [x] some-station — what it is") == (
        ChecklistLine(name="some-station", ticked=True),
    )


def test_an_indented_line_with_no_description_gives_the_whole_text_unticked():
    expected = (ChecklistLine(name="Rename the skill and its prompt", ticked=False),)

    assert checklist_lines("  - [ ] Rename the skill and its prompt") == expected
    assert checklist_lines("\t- [ ] Rename the skill and its prompt") == expected


def test_only_a_space_or_a_lowercase_x_in_the_box_counts():
    for line in ("- [X] Capital box", "* [x] a", "- [-] a", "-[x] a"):
        assert checklist_lines(line) == (), line


def test_a_name_is_cut_at_the_first_spaced_em_dash_only():
    assert checklist_lines("- [ ] one — two — three") == (ChecklistLine("one", False),)
    for uncut in ("a-b", "a – b", "a—b", "a -- b"):
        assert checklist_lines(f"- [ ] {uncut}") == (ChecklistLine(uncut, False),), uncut


def test_a_name_has_the_spaces_around_it_removed():
    padded = "- [x]   padded name   \u2014 d"

    assert checklist_lines(padded) == (ChecklistLine("padded name", True),)
    assert checklist_lines("- [ ] trailing   ") == (ChecklistLine("trailing", False),)


def test_a_box_with_no_space_after_it_still_gives_its_name():
    assert checklist_lines("- [ ]name") == (ChecklistLine("name", False),)


def test_a_bare_box_is_a_station_with_an_empty_name():
    assert checklist_lines("- [ ]") == (ChecklistLine("", False),)


def test_lines_come_back_in_text_order_over_a_mixed_text():
    text = "\n".join(
        [
            "# Seed",
            "",
            "- [x] first — done",
            "Some prose here.",
            "  - [ ] second",
            "## Heading",
            "- [ ] third — pending",
            "- [x] fourth",
        ]
    )

    assert checklist_lines(text) == (
        ChecklistLine("first", True),
        ChecklistLine("second", False),
        ChecklistLine("third", False),
        ChecklistLine("fourth", True),
    )


def test_a_text_with_no_checklist_gives_no_lines():
    assert checklist_lines("") == ()
    assert checklist_lines("# Title\n\nJust prose.\n- a bullet\n") == ()


def test_a_line_separator_character_inside_a_line_does_not_split_it():
    for separator in (" ", "\x0c"):
        text = f"- [ ] before{separator}after — the description"

        assert checklist_lines(text) == (ChecklistLine(f"before{separator}after", False),)


# --- reached_when (layer 1: a pure function over a string) ---


def test_the_section_runs_to_the_next_level_two_heading_without_its_trailing_blank_line():
    text = "## Reached when\nfirst line\nsecond line\n\n## Guardrail\nnot this\n"

    assert reached_when(text) == "first line\nsecond line"


def test_leading_and_whitespace_only_edge_lines_are_dropped_and_inner_blank_lines_kept():
    text = "## Reached when\n\n   \nfirst\n\nsecond  \n \t\n\n## Next\n"

    assert reached_when(text) == "first\n\nsecond  "


def test_an_inner_lines_leading_spaces_are_kept_in_the_section():
    text = "## Reached when\n\n  indented first\n    - nested item\n\n## Next\n"

    assert reached_when(text) == "  indented first\n    - nested item"


def test_a_level_three_heading_inside_the_section_is_kept():
    text = "## Reached when\nintro\n### Detail\nmore\n## End\n"

    assert reached_when(text) == "intro\n### Detail\nmore"


def test_the_section_runs_to_the_end_of_the_text_when_no_heading_follows():
    assert reached_when("## What\nx\n## Reached when\nonly this\nand this\n") == (
        "only this\nand this"
    )


def test_no_reached_when_heading_gives_none():
    assert reached_when("") is None
    assert reached_when("## What it is\ntext\n") is None
    assert reached_when("## Reached\ntext\n") is None
    assert reached_when("### Reached when\ntext\n") is None


def test_the_first_of_two_reached_when_headings_wins():
    text = "## Reached when\nfirst\n## Reached when\nsecond\n"

    assert reached_when(text) == "first"


def test_a_heading_with_trailing_whitespace_still_matches():
    assert reached_when("## Reached when  \t\nbody\n") == "body"


def test_a_heading_followed_at_once_by_another_level_two_heading_gives_the_empty_string():
    assert reached_when("## Reached when\n## Guardrail\ntext\n") == ""


# --- JourneyReader through a checked mock of the port (layer 1) ---

PROJECT = "demo"
JOURNEY = f"system/projects/{PROJECT}/journey"


def test_a_root_with_no_journey_folder_raises_unknown_project_naming_the_project():
    files = create_autospec(JourneyFiles, spec_set=True, instance=True)
    files.is_dir.return_value = False
    reader = JourneyReader(files)

    with pytest.raises(UnknownProjectError) as raised:
        reader.read(Path("/some/root"), PROJECT)

    assert raised.value.project == PROJECT
    assert PROJECT in str(raised.value)
    assert files.mock_calls == [call.is_dir(Path("/some/root") / JOURNEY)]


def test_a_read_error_from_the_port_is_not_swallowed():
    files = create_autospec(JourneyFiles, spec_set=True, instance=True)
    files.is_dir.return_value = True
    files.is_file.return_value = True
    files.names.side_effect = lambda directory: ["seed.md"] if directory.name == "nemawashi" else []
    files.read_text.side_effect = OSError("disk went away")
    reader = JourneyReader(files)

    with pytest.raises(OSError, match="disk went away"):
        reader.read(Path("/some/root"), PROJECT)


# --- JourneyReader over the real port, on a tree the test builds (layer 2) ---


def _write(root: Path, relative: str, text: str = "") -> Path:
    path = root / JOURNEY / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _mkdir(root: Path, relative: str) -> Path:
    path = root / JOURNEY / relative
    path.mkdir(parents=True, exist_ok=True)
    return path


def _read(root: Path):
    return JourneyReader(DiskJourneyFiles()).read(root, PROJECT)


def test_one_file_seed_gives_its_stations_each_carrying_the_seeds_path(tmp_path):
    text = "# Seed\n- [x] one — d\n- [ ] two\n- [x] three\n"
    seed = _write(tmp_path, "nemawashi/a-seed.md", text)

    reading = _read(tmp_path)

    assert reading.seed_path == seed
    assert reading.stations == (
        Station("one", True, seed),
        Station("two", False, seed),
        Station("three", True, seed),
    )
    assert reading.project == PROJECT
    assert reading.instance_root == tmp_path
    assert reading.journey == tmp_path / JOURNEY


def test_one_folder_seed_gives_stations_from_its_seed_file_each_carrying_that_path(tmp_path):
    seed = _write(tmp_path, "nemawashi/a-seed/seed.md", "- [ ] only\n")

    reading = _read(tmp_path)

    assert reading.seed_path == seed
    assert reading.stations == (Station("only", False, seed),)


def test_a_folder_with_no_seed_file_beside_one_file_seed_does_not_count(tmp_path):
    seed = _write(tmp_path, "nemawashi/real.md", "- [ ] a\n")
    _write(tmp_path, "nemawashi/not-a-seed/notes.md", "- [ ] b\n")

    reading = _read(tmp_path)

    assert reading.seed_path == seed
    assert reading.stations == (Station("a", False, seed),)


def test_the_seedbed_folders_readme_and_other_files_are_not_seeds(tmp_path):
    seed = _write(tmp_path, "nemawashi/real.md", "- [ ] a\n")
    for folder in ("drop", "trail", "unpicked"):
        _mkdir(tmp_path, f"nemawashi/{folder}")
    _write(tmp_path, "nemawashi/README.md", "- [ ] not\n")
    _write(tmp_path, "nemawashi/notes.txt", "- [ ] not\n")
    _mkdir(tmp_path, "nemawashi/seed.md")

    reading = _read(tmp_path)

    assert reading.seed_path == seed
    assert reading.stations == (Station("a", False, seed),)


def test_two_seeds_pick_none_and_the_rest_of_the_reading_still_returns(tmp_path):
    _write(tmp_path, "nemawashi/one.md", "- [ ] a\n")
    _write(tmp_path, "nemawashi/two/seed.md", "- [ ] b\n")
    trail = _write(tmp_path, "shukuba/trail/t.md")
    open_station = _write(tmp_path, "shukuba/s.md", "## Reached when\ndone\n")

    reading = _read(tmp_path)

    assert reading.seed_path is None
    assert reading.stations == ()
    assert reading.trail == (TrailEntry("t.md", trail),)
    assert reading.open_stations == (OpenStation("s.md", open_station, "done"),)


def test_no_seed_picks_none_and_the_rest_of_the_reading_still_returns(tmp_path):
    trail = _write(tmp_path, "shukuba/trail/t.md")
    _mkdir(tmp_path, "nemawashi")
    with_empty_seedbed = _read(tmp_path)
    (tmp_path / JOURNEY / "nemawashi").rmdir()
    with_no_seedbed = _read(tmp_path)

    for reading in (with_empty_seedbed, with_no_seedbed):
        assert reading.seed_path is None
        assert reading.stations == ()
        assert reading.trail == (TrailEntry("t.md", trail),)


def test_trail_entries_are_the_md_files_only_in_ascending_name_order(tmp_path):
    second = _write(tmp_path, "shukuba/trail/b.md")
    first = _write(tmp_path, "shukuba/trail/a.md")
    _write(tmp_path, "shukuba/trail/.gitkeep")
    _mkdir(tmp_path, "shukuba/trail/c.md")

    assert _read(tmp_path).trail == (TrailEntry("a.md", first), TrailEntry("b.md", second))


def test_a_missing_or_empty_trail_folder_gives_no_entries(tmp_path):
    _mkdir(tmp_path, "shukuba")
    assert _read(tmp_path).trail == ()

    _mkdir(tmp_path, "shukuba/trail")
    assert _read(tmp_path).trail == ()


def test_a_shukuba_folder_holding_only_readme_has_no_open_station(tmp_path):
    _write(tmp_path, "shukuba/README.md", "## Reached when\nnot a station\n")
    _mkdir(tmp_path, "shukuba/parked")
    _mkdir(tmp_path, "shukuba/trail")

    assert _read(tmp_path).open_stations == ()


def test_only_md_files_directly_in_shukuba_are_open_stations(tmp_path):
    station = _write(tmp_path, "shukuba/s.md", "## Reached when\ns\n")
    _write(tmp_path, "shukuba/.gitkeep")
    _write(tmp_path, "shukuba/notes.txt", "## Reached when\nnot a station\n")
    _write(tmp_path, "shukuba/folder.md/inner.md", "## Reached when\nnot a station\n")

    assert _read(tmp_path).open_stations == (OpenStation("s.md", station, "s"),)


def test_an_empty_journey_folder_gives_an_empty_reading_and_no_error(tmp_path):
    _mkdir(tmp_path, "")

    reading = _read(tmp_path)

    assert reading.journey == tmp_path / JOURNEY
    assert reading.seed_path is None
    assert (reading.stations, reading.trail, reading.open_stations) == ((), (), ())


def test_two_open_station_files_are_both_returned_in_name_order(tmp_path):
    second = _write(tmp_path, "shukuba/b-station.md", "## Reached when\nb\n")
    first = _write(tmp_path, "shukuba/a-station.md", "## Reached when\na\n")

    assert _read(tmp_path).open_stations == (
        OpenStation("a-station.md", first, "a"),
        OpenStation("b-station.md", second, "b"),
    )


def test_an_open_station_gives_its_reached_when_and_one_without_the_heading_gives_none(tmp_path):
    with_section = _write(
        tmp_path, "shukuba/a.md", "# A\n## Reached when\nline one\nline two\n\n## Guardrail\nx\n"
    )
    without = _write(tmp_path, "shukuba/b.md", "# B\n## What it is\nnothing\n")

    assert _read(tmp_path).open_stations == (
        OpenStation("a.md", with_section, "line one\nline two"),
        OpenStation("b.md", without, None),
    )


def test_every_returned_path_exists_and_is_under_the_given_root(tmp_path, monkeypatch):
    reading_root = tmp_path / "rel"
    _write(reading_root, "nemawashi/seed.md", "- [ ] a\n")
    _write(reading_root, "shukuba/trail/t.md")
    _write(reading_root, "shukuba/s.md")

    absolute = _read(reading_root)
    monkeypatch.chdir(tmp_path)
    relative = JourneyReader(DiskJourneyFiles()).read(Path("rel"), PROJECT)

    for reading, root in ((absolute, reading_root), (relative, Path("rel"))):
        paths = [reading.seed_path]
        paths += [station.path for station in reading.stations]
        paths += [entry.path for entry in reading.trail]
        paths += [station.path for station in reading.open_stations]
        assert len(paths) == 4
        for path in paths:
            assert path.exists()
            assert path.is_relative_to(root)
    assert absolute.seed_path.is_absolute()
    assert not relative.seed_path.is_absolute()
