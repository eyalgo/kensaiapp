"""Tests for journey_reading: the text rules, the disk port and the journey reader.

The reader is handed a checked mock of the item reading, whose answers are the item grammar's own
(`parse_items`), mapped field for field into the records the reader takes. So what a station is
comes from the grammar, and this file states no rule of it.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from kensai.domain.seed_items import Tick, parse_items
from kensai_mcp.adapters.journey import DiskJourneyFiles
from kensai_mcp.domain.journey.journey_reading import (
    JourneyReader,
    OpenStation,
    Station,
    TrailEntry,
    UnknownProjectError,
    reached_when,
)
from kensai_mcp.domain.journey.seed_item_reading import (
    ItemTick,
    SeedItemReading,
    SeedItems,
    SeedItemsUnreadable,
)
from kensai_mcp.ports.journey import JourneyFiles
from testing.seed_item_lines import SHARED_ITEMS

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
STATIONS_HEADING = "## Stations"


def _readings_of_the_parser(text: str) -> tuple[SeedItemReading, ...]:
    """What the item grammar reads from the text, field for field, as the reader takes it."""
    return tuple(
        SeedItemReading(
            tick=None if item.tick is None else ItemTick(item.tick.name.lower()),
            name=item.name,
            slug=item.slug,
        )
        for item in parse_items(text)
    )


def _items_of_the_parser():
    """A checked mock of the item reading, answering as the item grammar reads the text."""
    items = create_autospec(SeedItems, spec_set=True, instance=True)
    items.read.side_effect = _readings_of_the_parser
    return items


def test_a_root_with_no_journey_folder_raises_unknown_project_naming_the_project():
    files = create_autospec(JourneyFiles, spec_set=True, instance=True)
    files.is_dir.return_value = False
    reader = JourneyReader(files, _items_of_the_parser())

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
    reader = JourneyReader(files, _items_of_the_parser())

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
    return JourneyReader(DiskJourneyFiles(), _items_of_the_parser()).read(root, PROJECT)


def _stations_of(root: Path, route_section: str) -> list[tuple[str, bool]]:
    """The stations read from a picked seed whose route section holds the given text."""
    _write(root, "nemawashi/a-seed.md", f"# A seed\n\n{STATIONS_HEADING}\n{route_section}\n")
    return [(station.name, station.ticked) for station in _read(root).stations]


def test_one_file_seed_gives_its_stations_each_carrying_the_seeds_path(tmp_path):
    text = "# Seed\n## Stations\n- [x] one — d\n- [ ] two\n- [x] three\n"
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
    seed = _write(tmp_path, "nemawashi/a-seed/seed.md", "## Stations\n- [ ] only\n")

    reading = _read(tmp_path)

    assert reading.seed_path == seed
    assert reading.stations == (Station("only", False, seed),)


def test_a_folder_with_no_seed_file_beside_one_file_seed_does_not_count(tmp_path):
    seed = _write(tmp_path, "nemawashi/real.md", "## Stations\n- [ ] a\n")
    _write(tmp_path, "nemawashi/not-a-seed/notes.md", "## Stations\n- [ ] b\n")

    reading = _read(tmp_path)

    assert reading.seed_path == seed
    assert reading.stations == (Station("a", False, seed),)


def test_the_seedbed_folders_readme_and_other_files_are_not_seeds(tmp_path):
    seed = _write(tmp_path, "nemawashi/real.md", "## Stations\n- [ ] a\n")
    for folder in ("drop", "trail", "unpicked"):
        _mkdir(tmp_path, f"nemawashi/{folder}")
    _write(tmp_path, "nemawashi/README.md", "## Stations\n- [ ] not\n")
    _write(tmp_path, "nemawashi/notes.txt", "## Stations\n- [ ] not\n")
    _mkdir(tmp_path, "nemawashi/seed.md")

    reading = _read(tmp_path)

    assert reading.seed_path == seed
    assert reading.stations == (Station("a", False, seed),)


def test_two_seeds_pick_none_and_the_rest_of_the_reading_still_returns(tmp_path):
    _write(tmp_path, "nemawashi/one.md", "## Stations\n- [ ] a\n")
    _write(tmp_path, "nemawashi/two/seed.md", "## Stations\n- [ ] b\n")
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
    _write(reading_root, "nemawashi/seed.md", "## Stations\n- [ ] a\n")
    _write(reading_root, "shukuba/trail/t.md")
    _write(reading_root, "shukuba/s.md")

    absolute = _read(reading_root)
    monkeypatch.chdir(tmp_path)
    relative = JourneyReader(DiskJourneyFiles(), _items_of_the_parser()).read(
        Path("rel"), PROJECT
    )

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


# --- the stations: what the reader keeps of what the item reading returns (layer 1) ---


@pytest.mark.parametrize("entry", SHARED_ITEMS, ids=[entry.name for entry in SHARED_ITEMS])
def test_each_shared_item_in_a_route_section_gives_the_station_its_own_fields_say(
    tmp_path, entry
):
    text = f"# A seed\n\n{STATIONS_HEADING}\n{entry.text}\n"
    seed = _write(tmp_path, "nemawashi/a-seed.md", text)

    stations = _read(tmp_path).stations

    if entry.tick in (Tick.OPEN, Tick.TICKED):
        name = entry.name if entry.slug is None else entry.slug
        assert stations == (Station(name, entry.tick is Tick.TICKED, seed),)
    else:
        assert stations == ()


def test_the_items_port_gets_the_seeds_text_and_its_open_and_ticked_readings_become_stations():
    """The reader's own rule, apart from the grammar: what it hands the port, what it keeps of the
    readings the port returns, in the order returned, and how each kept one is named."""
    seed_text = "## Stations\nwhatever the port is handed\n"
    files = create_autospec(JourneyFiles, spec_set=True, instance=True)
    files.is_dir.return_value = True
    files.is_file.return_value = True
    files.names.side_effect = lambda directory: ["seed.md"] if directory.name == "nemawashi" else []
    files.read_text.return_value = seed_text
    items = create_autospec(SeedItems, spec_set=True, instance=True)
    items.read.return_value = (
        SeedItemReading(tick=ItemTick.TICKED, name="1. **first-one**", slug="first-one"),
        SeedItemReading(tick=ItemTick.WITHDRAWN, name="gone-one", slug="gone-one"),
        SeedItemReading(tick=None, name="unread-one", slug="unread-one"),
        SeedItemReading(tick=ItemTick.OPEN, name="**No slug here**", slug=None),
        SeedItemReading(tick=ItemTick.OPEN, name="last-one", slug="last-one"),
    )
    seed = Path("/some/root") / JOURNEY / "nemawashi" / "seed.md"

    reading = JourneyReader(files, items).read(Path("/some/root"), PROJECT)

    assert items.read.mock_calls == [call(seed_text)]
    assert reading.stations == (
        Station("first-one", True, seed),
        Station("**No slug here**", False, seed),
        Station("last-one", False, seed),
    )


def test_a_box_line_outside_the_route_section_gives_no_station(tmp_path):
    text = "- [x] outside \u2014 d\n## Stations\n- [ ] inside\n## Next\n- [ ] after\n"
    seed = _write(tmp_path, "nemawashi/a-seed.md", text)

    assert _read(tmp_path).stations == (Station("inside", False, seed),)


def test_a_wrapped_item_gives_one_station_named_by_the_slug_on_its_first_line(tmp_path):
    wrapped = (
        "- [x] `the-stack-is-audited` \u2014 a blind subagent reads\n"
        "      the skill and the doctrine."
    )

    assert _stations_of(tmp_path, wrapped) == [("the-stack-is-audited", True)]


def test_a_ticked_line_with_a_description_gives_its_name_and_ticked(tmp_path):
    line = "- [x] some-station \u2014 what it is"

    assert _stations_of(tmp_path, line) == [("some-station", True)]


@pytest.mark.parametrize("indent", [" ", "  ", "\t"], ids=["one space", "two spaces", "a tab"])
def test_an_indented_box_line_is_a_station(tmp_path, indent):
    line = f"{indent}- [ ] Rename the skill and its prompt"

    assert _stations_of(tmp_path, line) == [("Rename the skill and its prompt", False)]


@pytest.mark.parametrize("line", ["- [X] Capital box", "- [-] a", "-[x] a"])
def test_a_capital_x_a_dash_box_and_a_box_with_no_marker_space_give_no_station(tmp_path, line):
    assert _stations_of(tmp_path, line) == []


def test_the_name_stops_at_the_first_splitting_dash(tmp_path):
    assert _stations_of(tmp_path, "- [ ] one \u2014 two \u2014 three") == [("one", False)]


@pytest.mark.parametrize("uncut", ["a-b", "a \u2013 b", "a\u2014b", "a -- b"])
def test_a_name_with_no_spaced_em_dash_is_not_cut(tmp_path, uncut):
    assert _stations_of(tmp_path, f"- [ ] {uncut}") == [(uncut, False)]


def test_a_name_has_the_spaces_around_it_removed(tmp_path):
    assert _stations_of(tmp_path, "- [x]   padded name   \u2014 d") == [("padded name", True)]
    assert _stations_of(tmp_path, "- [ ] trailing   ") == [("trailing", False)]


def test_a_box_with_no_space_after_it_still_gives_its_name(tmp_path):
    assert _stations_of(tmp_path, "- [ ]name") == [("name", False)]


def test_a_bare_box_is_a_station_with_the_empty_name(tmp_path):
    assert _stations_of(tmp_path, "- [ ]") == [("", False)]


def test_stations_come_in_text_order_over_a_mixed_text(tmp_path):
    section = "\n".join(
        [
            "- [x] first \u2014 done",
            "Some prose here.",
            "  - [ ] second",
            "### Heading",
            "- [ ] third \u2014 pending",
            "- [x] fourth",
        ]
    )

    assert _stations_of(tmp_path, section) == [
        ("first", True),
        ("second", False),
        ("third", False),
        ("fourth", True),
    ]


def test_a_text_with_no_item_gives_no_station(tmp_path):
    assert _stations_of(tmp_path, "") == []
    assert _stations_of(tmp_path, "Just prose.\n- a bullet") == []


@pytest.mark.parametrize("separator", ["\u2028", "\x0c"], ids=["line separator", "form feed"])
def test_a_line_separator_character_inside_a_line_does_not_split_it(tmp_path, separator):
    line = f"- [ ] before{separator}after \u2014 the description"

    assert _stations_of(tmp_path, line) == [(f"before{separator}after", False)]


def test_a_star_marker_box_is_now_a_station(tmp_path):
    assert _stations_of(tmp_path, "* [x] a") == [("a", True)]


def test_a_seed_with_box_lines_and_no_stations_line_gives_no_stations_and_is_picked(tmp_path):
    seed = _write(tmp_path, "nemawashi/a-seed.md", "# A seed\n- [x] one\n- [ ] two\n")

    reading = _read(tmp_path)

    assert reading.seed_path == seed
    assert reading.stations == ()


def test_with_no_seed_picked_the_items_port_is_not_called(tmp_path):
    _mkdir(tmp_path, "nemawashi")
    items = _items_of_the_parser()

    reading = JourneyReader(DiskJourneyFiles(), items).read(tmp_path, PROJECT)

    assert reading.seed_path is None
    assert items.read.mock_calls == []


def test_an_unreadable_reading_from_the_items_port_is_not_swallowed(tmp_path):
    _write(tmp_path, "nemawashi/a-seed.md", f"{STATIONS_HEADING}\n- [ ] a\n")
    items = create_autospec(SeedItems, spec_set=True, instance=True)
    items.read.side_effect = SeedItemsUnreadable("the grammar fell over")

    with pytest.raises(SeedItemsUnreadable, match="the grammar fell over"):
        JourneyReader(DiskJourneyFiles(), items).read(tmp_path, PROJECT)
