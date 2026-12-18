"""Tests for refine_reports_reading: which report is latest, and the next moves it names."""

from __future__ import annotations

import hashlib
from pathlib import Path
from unittest.mock import call, create_autospec

import pytest
from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.domain.journey.launcher_call import LauncherProcess
from kensai_mcp.ports.journey import JourneyFiles
from kensai_mcp.domain.journey.refine_reports_reading import (
    NextMove,
    RefineReport,
    RefineReportReader,
    ReportKind,
)

ROOT = Path("/some/instance")
PROJECT = "widgets"
NEMAWASHI = f"system/projects/{PROJECT}/journey/nemawashi"
REFINE_DOCS = f"system/projects/{PROJECT}/docs/nemawashi-refine"
TEN = 1_795_000_000
ELEVEN = TEN + 3600
TWELVE = TEN + 7200

HEADER = "| # | Move | Whose | Command | After | From |\n|---|---|---|---|---|---|\n"


def _report(title: str, *rows: str) -> str:
    """The text of a report whose title tells it from another; each row is one table line."""
    table = HEADER + "".join(f"{row}\n" for row in rows)
    return f"# {title}\n\n## Considered\n\nnothing\n\n## Next moves\n\n{table}\n## Notes\n\nnone\n"


def _blob_id(text: str, algorithm: str = "sha1") -> str:
    data = text.encode("utf-8")
    return hashlib.new(algorithm, b"blob %d\0" % len(data) + data).hexdigest()


def _log(*commits: tuple[int, tuple[str, ...]], algorithm: str = "sha1") -> str:
    """Crafted `git log --raw` text, newest commit first: each commit adds the given texts."""
    zero = "0" * (40 if algorithm == "sha1" else 64)
    lines: list[str] = []
    for author_time, texts in commits:
        lines += [f"@{author_time}", ""]
        lines += [
            f":000000 100644 {zero} {_blob_id(text, algorithm)} A\tsome/path" for text in texts
        ]
        lines += [f":100644 000000 {_blob_id('gone', algorithm)} {zero} D\tgone", ""]
    return "\n".join(lines)


def _files(tree: dict[str, object]):
    """A checked mock of the journey's files over a tree of relative paths and their texts.

    A text that is an exception is raised when the file is read. The port has no clock, and
    `names` answers in reverse order so that the reader's own sort is what orders a listing.
    """
    files = create_autospec(JourneyFiles, spec_set=True, instance=True)
    folders: set[str] = set()
    for path in tree:
        parts = path.split("/")
        folders.update("/".join(parts[:count]) for count in range(1, len(parts)))

    def relative(path: Path) -> str:
        return path.relative_to(ROOT).as_posix()

    def names(directory: Path) -> list[str]:
        prefix = relative(directory) + "/"
        children = {
            entry[len(prefix) :].split("/")[0]
            for entry in {*tree, *folders}
            if entry.startswith(prefix)
        }
        return sorted(children, reverse=True)

    def read_text(path: Path) -> str:
        value = tree[relative(path)]
        if isinstance(value, BaseException):
            raise value
        return value  # type: ignore[return-value]

    files.is_dir.side_effect = lambda path: relative(path) in folders
    files.is_file.side_effect = lambda path: relative(path) in tree
    files.names.side_effect = names
    files.read_text.side_effect = read_text
    return files


def _history(stdout: str = "", *, exit_status: int | None = 0, launch_error: str | None = None):
    history = create_autospec(LauncherProcess, spec_set=True, instance=True)
    history.run.return_value = LauncherEnding(
        exit_status=exit_status, signal=None, stdout=stdout, stderr="", launch_error=launch_error
    )
    return history


def _latest(tree: dict[str, object], history=None) -> RefineReport | None:
    return RefineReportReader(_files(tree), history or _history()).latest(ROOT, PROJECT)


def _seed(folder: str, *reports: tuple[str, object]) -> dict[str, object]:
    """A seed folder: its seed.md and the reports (name, text) directly in it."""
    tree: dict[str, object] = {f"{NEMAWASHI}/{folder}/seed.md": "# seed\n"}
    tree.update({f"{NEMAWASHI}/{folder}/{name}": text for name, text in reports})
    return tree


SHUKUBA_TEXT = _report(
    "shukuba", "| 1 | close the reached station | Scrum Master | cmd-a | — | row 1 |"
)
NEMAWASHI_TEXT = _report(
    "nemawashi", "| 1 | refine the seed | Principal PM | cmd-b | — | row 2 |"
)
SHUKUBA_PATH = f"{NEMAWASHI}/seed-a/u1_report.md"
NEMAWASHI_PATH = f"{REFINE_DOCS}/seed-a_report.md"


def _both_reports() -> dict[str, object]:
    return {**_seed("seed-a", ("u1_report.md", SHUKUBA_TEXT)), NEMAWASHI_PATH: NEMAWASHI_TEXT}


def test_the_nemawashi_refine_report_is_latest_when_written_after_the_shukuba_refine_report():
    log = _log((ELEVEN, (NEMAWASHI_TEXT,)), (TEN, (SHUKUBA_TEXT,)))

    latest = _latest(_both_reports(), _history(log))

    assert latest == RefineReport(
        ROOT / NEMAWASHI_PATH,
        ReportKind.NEMAWASHI_REFINE,
        ELEVEN,
        True,
        (NextMove("1", "refine the seed", "Principal PM", "cmd-b", "—", "row 2"),),
    )


def test_the_shukuba_refine_report_is_latest_when_written_after_the_nemawashi_refine_report():
    log = _log((ELEVEN, (SHUKUBA_TEXT,)), (TEN, (NEMAWASHI_TEXT,)))

    latest = _latest(_both_reports(), _history(log))

    assert latest is not None
    assert (latest.path, latest.kind, latest.written_at) == (
        ROOT / SHUKUBA_PATH,
        ReportKind.SHUKUBA_REFINE,
        ELEVEN,
    )
    assert latest.next_moves == (
        NextMove("1", "close the reached station", "Scrum Master", "cmd-a", "—", "row 1"),
    )


def test_a_seed_moved_to_trail_does_not_make_its_reports_later():
    tree = {
        **{
            f"{NEMAWASHI}/trail/seed-a/seed.md": "# seed\n",
            f"{NEMAWASHI}/trail/seed-a/u1_report.md": SHUKUBA_TEXT,
        },
        NEMAWASHI_PATH: NEMAWASHI_TEXT,
    }
    log = _log((TWELVE, (SHUKUBA_TEXT,)), (ELEVEN, (NEMAWASHI_TEXT,)), (TEN, (SHUKUBA_TEXT,)))

    latest = _latest(tree, _history(log))

    assert latest is not None
    assert latest.kind is ReportKind.NEMAWASHI_REFINE
    assert latest.written_at == ELEVEN


def test_a_project_with_no_report_gives_none_and_runs_no_process():
    history = _history()

    assert _latest({f"{NEMAWASHI}/seed-a/seed.md": "# seed\n"}, history) is None
    assert history.mock_calls == []


def test_a_report_only_in_a_seed_under_unpicked_or_drop_is_no_report():
    tree = {
        f"{NEMAWASHI}/unpicked/seed-a/seed.md": "# seed\n",
        f"{NEMAWASHI}/unpicked/seed-a/u1_report.md": SHUKUBA_TEXT,
        f"{NEMAWASHI}/drop/seed-b/seed.md": "# seed\n",
        f"{NEMAWASHI}/drop/seed-b/u1_report.md": SHUKUBA_TEXT,
    }

    assert _latest(tree) is None


def test_a_recommendations_file_is_never_a_report():
    tree = {
        **_seed("seed-a", ("u1_recommendations.md", SHUKUBA_TEXT)),
        f"{REFINE_DOCS}/seed-a_recommendations.md": NEMAWASHI_TEXT,
    }

    assert _latest(tree) is None


def test_a_folder_with_no_seed_md_is_not_a_seed():
    assert _latest({f"{NEMAWASHI}/seed-a/u1_report.md": SHUKUBA_TEXT}) is None


def test_a_report_two_folders_below_a_seed_folder_is_not_a_report():
    tree = {
        **_seed("seed-a"),
        f"{NEMAWASHI}/seed-a/nested/u1_report.md": SHUKUBA_TEXT,
    }

    assert _latest(tree) is None


def test_a_seed_in_trail_counts_and_a_folder_named_trail_at_the_seedbed_root_is_no_seed():
    with_seed = {
        f"{NEMAWASHI}/trail/seed-a/seed.md": "# seed\n",
        f"{NEMAWASHI}/trail/seed-a/u1_report.md": SHUKUBA_TEXT,
    }
    trail_with_seed_md = {
        f"{NEMAWASHI}/trail/seed.md": "# not a seed\n",
        f"{NEMAWASHI}/trail/u1_report.md": SHUKUBA_TEXT,
    }

    found = _latest(with_seed)

    assert found is not None
    assert found.path == ROOT / f"{NEMAWASHI}/trail/seed-a/u1_report.md"
    assert _latest(trail_with_seed_md) is None


def test_a_latest_report_whose_next_moves_section_reads_none_gives_the_report_and_no_rows():
    text = "# nemawashi\n\n## Next moves\n\nNone — nothing is owed.\n"
    tree = {NEMAWASHI_PATH: text}

    latest = _latest(tree, _history(_log((TEN, (text,)))))

    assert latest is not None
    assert latest.path == ROOT / NEMAWASHI_PATH
    assert latest.next_moves == ()


def test_a_latest_report_with_no_next_moves_section_gives_no_rows_though_an_earlier_one_has_rows():
    bare = "# nemawashi\n\nnothing else\n"
    tree = {**_seed("seed-a", ("u1_report.md", SHUKUBA_TEXT)), NEMAWASHI_PATH: bare}
    log = _log((ELEVEN, (bare,)), (TEN, (SHUKUBA_TEXT,)))

    latest = _latest(tree, _history(log))

    assert latest is not None
    assert latest.kind is ReportKind.NEMAWASHI_REFINE
    assert latest.next_moves == ()


def test_the_row_cells_are_given_as_written():
    row = (
        "| 1 | close the reached station | Scrum Master "
        "| `<CORE>/launchers/skill/launcher.sh shukuba-retire tools` | — | Considered row 1 |"
    )
    text = _report("r", row)

    latest = _latest({NEMAWASHI_PATH: text}, _history(_log((TEN, (text,)))))

    assert latest is not None
    assert latest.next_moves == (
        NextMove(
            "1",
            "close the reached station",
            "Scrum Master",
            "`<CORE>/launchers/skill/launcher.sh shukuba-retire tools`",
            "—",
            "Considered row 1",
        ),
    )


def test_an_after_cell_of_one_comma_two_is_kept_as_written():
    text = _report("r", "| 3 | m | w | c | 1, 2 | f |")

    latest = _latest({NEMAWASHI_PATH: text})

    assert latest is not None
    assert latest.next_moves[0].after == "1, 2"


def test_the_separator_row_is_dropped_only_when_every_cell_is_dashes():
    separated = "# r\n\n## Next moves\n\n| # | Move |\n|---|:--:|---:|\n| 1 | a |\n"
    unseparated = "# r\n\n## Next moves\n\n| # | Move |\n| 1 | a |\n| 2 | b |\n"

    first = _latest({NEMAWASHI_PATH: separated})
    second = _latest({NEMAWASHI_PATH: unseparated})

    assert first is not None and second is not None
    assert [move.number for move in first.next_moves] == ["1"]
    assert [move.number for move in second.next_moves] == ["1", "2"]


def test_a_header_in_other_letter_case_still_finds_its_columns():
    text = (
        "# r\n\n## Next moves\n\n| # | MOVE | Whose | COMMAND | After | From |\n"
        "|---|---|---|---|---|---|\n| 1 | a | b | c | d | e |\n"
    )

    latest = _latest({NEMAWASHI_PATH: text})

    assert latest is not None
    assert latest.next_moves == (NextMove("1", "a", "b", "c", "d", "e"),)


def test_a_missing_column_or_a_short_row_gives_none_for_the_cell_and_not_an_empty_string():
    no_after = (
        "# r\n\n## Next moves\n\n| # | Move | Whose | Command | From |\n"
        "|---|---|---|---|---|\n| 1 | a | b | c | e |\n"
    )
    short = (
        "# r\n\n## Next moves\n\n| # | Move | Whose | Command | After | From |\n"
        "|---|---|---|---|---|---|\n| 1 | a |\n"
    )

    first = _latest({NEMAWASHI_PATH: no_after})
    second = _latest({NEMAWASHI_PATH: short})

    assert first is not None and second is not None
    assert first.next_moves == (NextMove("1", "a", "b", "c", None, "e"),)
    assert second.next_moves == (NextMove("1", "a", None, None, None, None),)


def test_the_section_starts_at_the_first_next_moves_line_and_ends_at_the_next_heading():
    table = HEADER + "| 1 | a | b | c | d | e |\n"
    text = (
        f"# r\n\n## Next moves\n\nNone — nothing is owed.\n\n## Later\n\n{table}\n"
        f"## Next moves\n\n{table}"
    )

    latest = _latest({NEMAWASHI_PATH: text})

    assert latest is not None
    assert latest.next_moves == ()


def test_a_next_moves_heading_followed_by_spaces_still_starts_the_section():
    text = f"# r\n\n## Next moves   \n\n{HEADER}| 1 | a | b | c | d | e |\n"

    latest = _latest({NEMAWASHI_PATH: text})

    assert latest is not None
    assert latest.next_moves == (NextMove("1", "a", "b", "c", "d", "e"),)


def test_an_uncommitted_report_ranks_after_a_committed_one():
    log = _log((TEN, (NEMAWASHI_TEXT,)))

    latest = _latest(_both_reports(), _history(log))

    assert latest is not None
    assert (latest.kind, latest.written_at) == (ReportKind.SHUKUBA_REFINE, None)


def test_two_equal_times_give_the_nemawashi_refine_report():
    log = _log((TEN, (SHUKUBA_TEXT, NEMAWASHI_TEXT)))

    latest = _latest(_both_reports(), _history(log))

    assert latest is not None
    assert latest.kind is ReportKind.NEMAWASHI_REFINE


def test_two_reports_with_no_time_are_decided_by_the_kind_then_the_path_that_sorts_last():
    two_shukuba = {
        **_seed("seed-a", ("u1_report.md", _report("a"))),
        **_seed("seed-b", ("u1_report.md", _report("b"))),
    }

    by_path = _latest(two_shukuba)
    by_kind = _latest(_both_reports())

    assert by_path is not None and by_kind is not None
    assert by_path.path == ROOT / f"{NEMAWASHI}/seed-b/u1_report.md"
    assert by_kind.kind is ReportKind.NEMAWASHI_REFINE


@pytest.mark.parametrize(
    "history",
    [_history("", exit_status=128), _history("", exit_status=None, launch_error="no git")],
    ids=["exit 128", "launch error"],
)
def test_a_history_the_process_fails_on_gives_no_time_to_every_report_and_the_tie_rule_decides(
    history,
):
    log = _log((ELEVEN, (SHUKUBA_TEXT,)), (TEN, (NEMAWASHI_TEXT,)))
    history.run.return_value = LauncherEnding(
        history.run.return_value.exit_status, None, log, "", history.run.return_value.launch_error
    )

    latest = _latest(_both_reports(), history)

    assert latest is not None
    assert (latest.kind, latest.written_at) == (ReportKind.NEMAWASHI_REFINE, None)


@pytest.mark.parametrize(
    "error",
    [OSError("denied"), UnicodeDecodeError("utf-8", b"", 0, 1, "x")],
    ids=["OSError", "not UTF-8"],
)
def test_an_unreadable_or_non_utf8_latest_report_is_named_unreadable_with_no_rows_and_no_earlier_one_fills_in(
    error,
):
    tree = {**_seed("seed-a", ("u1_report.md", SHUKUBA_TEXT)), NEMAWASHI_PATH: error}
    log = _log((TEN, (SHUKUBA_TEXT,)))

    latest = _latest(tree, _history(log))

    assert latest == RefineReport(
        ROOT / NEMAWASHI_PATH, ReportKind.NEMAWASHI_REFINE, None, False, ()
    )


def test_the_history_is_run_once_with_exactly_the_stated_arguments_in_the_instance_root():
    history = _history(_log((TEN, (NEMAWASHI_TEXT,))))

    _latest(_both_reports(), history)

    assert history.mock_calls == [
        call.run(
            (
                "git",
                "--no-optional-locks",
                "-c",
                "log.showSignature=false",
                "log",
                "--no-renames",
                "--raw",
                "--no-abbrev",
                "--format=@%at",
                "--",
                f"system/projects/{PROJECT}/journey/nemawashi",
                f"system/projects/{PROJECT}/docs/nemawashi-refine",
            ),
            cwd=ROOT,
        )
    ]


def test_the_answer_depends_only_on_the_history_and_the_content():
    log = _log((ELEVEN, (NEMAWASHI_TEXT,)), (TEN, (SHUKUBA_TEXT,)))
    elsewhere = {
        **{
            f"{NEMAWASHI}/trail/other-seed/seed.md": "# seed\n",
            f"{NEMAWASHI}/trail/other-seed/z9_report.md": SHUKUBA_TEXT,
        },
        f"{REFINE_DOCS}/another_report.md": NEMAWASHI_TEXT,
    }

    here = _latest(_both_reports(), _history(log))
    there = _latest(elsewhere, _history(log))

    assert here is not None and there is not None
    assert (here.kind, here.written_at, here.next_moves) == (
        there.kind,
        there.written_at,
        there.next_moves,
    )
    assert here.path != there.path


def test_history_ids_of_64_hex_characters_are_matched_against_the_sha_256_of_the_blob():
    log = _log((ELEVEN, (SHUKUBA_TEXT,)), (TEN, (NEMAWASHI_TEXT,)), algorithm="sha256")

    latest = _latest(_both_reports(), _history(log))

    assert latest is not None
    assert (latest.kind, latest.written_at) == (ReportKind.SHUKUBA_REFINE, ELEVEN)


def test_the_oldest_commit_holding_a_blob_gives_its_time():
    log = _log((TWELVE, (SHUKUBA_TEXT,)), (TEN, (SHUKUBA_TEXT,)))

    latest = _latest({SHUKUBA_PATH: SHUKUBA_TEXT, **_seed("seed-a")}, _history(log))

    assert latest is not None
    assert latest.written_at == TEN


def test_a_table_with_only_its_header_gives_no_rows():
    text = "# r\n\n## Next moves\n\n| # | Move |\n|---|---|\n"

    latest = _latest({NEMAWASHI_PATH: text})

    assert latest is not None
    assert latest.next_moves == ()
