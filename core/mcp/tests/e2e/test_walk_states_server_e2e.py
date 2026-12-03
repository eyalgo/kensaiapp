"""Checks that the journey server lists read_walk_states third and that the tool only reads, through
the real server started as its own process.

A stand-in launcher and a stand-in git sit first on the child's PATH, each recording its calls in
a folder outside the instance tree.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest
from kensai_mcp.domain.journey.journey_moves import MOVES
from kensai_mcp.entrypoints.kensaiapp.server import move_tool_name
from server_test_support import (
    LAUNCHER_TOOLS,
    PROJECT,
    START_FILE,
    stand_in,
    _ChildServer,
    _Session,
    _StandIn,
    _suite_environment_without_the_stamp,
)

STAMP = "KENSAIAPP_SEAT"
NEW_TOOL = "read_walk_states"
READING_TOOLS = ["read_journey", "read_change_step", NEW_TOOL]
BASE_TOOLS = ["read_journey", "read_change_step", *(move_tool_name(move.skill) for move in MOVES)]
PM_MOVES = [
    "ask_seed_pick",
    "ask_stations_from_seed",
    "ask_stations_blind_review",
    "ask_shukuba_open",
    "ask_tobiishi_open",
    "ask_shukuba_refine",
    "ask_tobiishi_drop",
]
SCRUM_MASTER_MOVES = ["ask_shukuba_retire", "ask_nemawashi_retire"]
PRINCIPAL_PM_MOVES = ["ask_nemawashi_refine", "ask_seeds_from_product_docs", "ask_product_fdr"]
LISTED_AT_THE_BASE = [*READING_TOOLS, *PM_MOVES, *SCRUM_MASTER_MOVES, *PRINCIPAL_PM_MOVES]
ALL_TOOLS = [*LISTED_AT_THE_BASE, *LAUNCHER_TOOLS]
UNKNOWN_TOOL = (
    "There is no tool named '{name}'. Call tools/list to see the tools this server holds."
)
INVALID_PARAMS = -32602
NO_BLOB = "0" * 40
SHUKUBA_TIME = 1_700_000_000
NEMAWASHI_TIME = SHUKUBA_TIME + 3600
GIT_ARGUMENTS = [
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
]
_STAND_IN_GIT = """#!@PYTHON@
import json, os, sys

here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "git-record.jsonl"), "a", encoding="utf-8") as record:
    record.write(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd()}) + "\\n")
with open(os.path.join(here, "git-log.txt"), encoding="utf-8") as log:
    sys.stdout.write(log.read())
"""
TABLE_HEADER = "| # | Move | Whose | Command | After | From |\n|---|---|---|---|---|---|\n"
SHUKUBA_REPORT = f"# old\n\n## Next moves\n\n{TABLE_HEADER}| 1 | old move | PM | c | — | a |\n"
NEMAWASHI_REPORT = f"# new\n\n## Next moves\n\n{TABLE_HEADER}| 1 | new move | PM | c | — | b |\n"


def _blob_id(text: str) -> str:
    body = text.encode("utf-8")
    return hashlib.sha1(b"blob %d\0" % len(body) + body).hexdigest()  # noqa: S324 - git's own id


class _StandInGit:
    """A stand-in git: it records its calls and prints the history it was given."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        folder.mkdir(parents=True)
        path = folder / "git"
        path.write_text(_STAND_IN_GIT.replace("@PYTHON@", sys.executable), encoding="utf-8")
        path.chmod(0o755)
        self.says("")

    def says(self, log: str) -> None:
        (self.folder / "git-log.txt").write_text(log, encoding="utf-8")

    def calls(self) -> list[dict]:
        record = self.folder / "git-record.jsonl"
        if not record.exists():
            return []
        return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def git(tmp_path: Path) -> _StandInGit:
    return _StandInGit(tmp_path / "git-bin")


@pytest.fixture
def instance(tmp_path: Path) -> Path:
    """An instance holding all four state files and a report of each kind."""
    root = tmp_path / "instance"
    logs = root / "system" / "logs"
    logs.mkdir(parents=True)
    states = {
        f"chain-walk-{PROJECT}-state.json": {"audits": {}, "pending": {"a": {"step": "specs"}}},
        f"chain-change-{PROJECT}-state.json": {"audits": {}, "ended": "sealed"},
        f"build-idea-{PROJECT}-state.json": {
            "rows": [{"number": 2, "move": "walk the next change"}],
            "pending": {"2": {}},
        },
        f"chain-{PROJECT}-state.json": {"spine": [], "current_document": "SRS"},
    }
    for name, state in states.items():
        (logs / name).write_text(json.dumps(state), encoding="utf-8")
    project = root / "system" / "projects" / PROJECT
    seed = project / "journey" / "nemawashi" / "a-seed"
    seed.mkdir(parents=True)
    (seed / "seed.md").write_text("# seed\n", encoding="utf-8")
    (seed / "one_report.md").write_text(SHUKUBA_REPORT, encoding="utf-8")
    refine = project / "docs" / "nemawashi-refine"
    refine.mkdir(parents=True)
    (refine / "two_report.md").write_text(NEMAWASHI_REPORT, encoding="utf-8")
    return root


def _history() -> str:
    def entry(time: int, text: str, path: str) -> str:
        return f"@{time}\n:000000 100644 {NO_BLOB} {_blob_id(text)} A\t{path}\n"

    return entry(SHUKUBA_TIME, SHUKUBA_REPORT, "one_report.md") + entry(
        NEMAWASHI_TIME, NEMAWASHI_REPORT, "two_report.md"
    )


@contextmanager
def _start(
    stand_in: _StandIn,
    git: _StandInGit,
    instance: Path,
    *,
    role: str | None = None,
    stamp: str | None = None,
):
    """The real server as a process, with the stand-in launcher and the stand-in git on its PATH."""
    command = [sys.executable, "-B", str(START_FILE), "--launcher", str(stand_in.path)]
    if role is not None:
        command += ["--role", role]
    environment = _suite_environment_without_the_stamp()
    environment["PATH"] = str(git.folder) + os.pathsep + environment.get("PATH", "")
    if stamp is not None:
        environment[STAMP] = stamp
    child = _ChildServer(command, env=environment)
    try:
        yield _Session(child, instance)
    finally:
        child.close()


def _names(session: _Session) -> list[str]:
    return [tool["name"] for tool in session.listed()]


# Layer 5 — the real server, started as a process.


@pytest.mark.parametrize(
    ("role", "listing"),
    [
        ("pm", [*READING_TOOLS, *PM_MOVES]),
        ("scrum-master", [*READING_TOOLS, *SCRUM_MASTER_MOVES]),
        ("principal-pm", [*READING_TOOLS, *PRINCIPAL_PM_MOVES]),
        ("developer", READING_TOOLS),
        ("PM", READING_TOOLS),
        ("pmm", READING_TOOLS),
        ("", READING_TOOLS),
        (None, ALL_TOOLS),
    ],
)
def test_each_role_with_no_stamp_lists_the_new_tool_third_among_the_reading_tools(
    role, listing, stand_in, git, instance
):
    with _start(stand_in, git, instance, role=role) as session:
        assert _names(session) == listing
    assert len(LISTED_AT_THE_BASE) == 15


@pytest.mark.parametrize("role", [None, "pm", "scrum-master", "principal-pm", "developer"])
def test_a_stamp_lists_nothing_and_a_call_to_the_new_tool_gets_the_unknown_tool_error(
    role, stand_in, git, instance
):
    with _start(stand_in, git, instance, role=role, stamp="developer") as session:
        assert session.listed() == []
        reply = session.child.ask(
            "tools/call", {"name": NEW_TOOL, "arguments": {"project": PROJECT}}
        )

    assert reply["error"]["code"] == INVALID_PARAMS
    assert reply["error"]["message"] == UNKNOWN_TOOL.format(name=NEW_TOOL)
    assert git.calls() == []
    assert stand_in.calls() == []


def test_a_call_over_a_fixture_tree_leaves_every_file_as_it_was_and_runs_no_launcher(
    stand_in, git, instance
):
    git.says(_history())

    with _start(stand_in, git, instance) as session:
        # `_Session.call` holds the tree, folders and bytes, equal before and after the call.
        reply = session.call(
            NEW_TOOL, {"instance_root": str(instance), "project": PROJECT}
        )

    result = reply["result"]
    assert result["isError"] is False
    structured = result["structuredContent"]
    assert [walk["case"] for walk in structured["walks"]] == [
        "running",
        "ended",
        "running",
        "running",
    ]
    assert structured["latest_report"]["kind"] == "nemawashi-refine"
    assert structured["latest_report"]["written_at"] == "2023-11-14T23:13:20Z"
    assert [move["move"] for move in structured["next_moves"]] == ["new move"]
    assert stand_in.calls() == []
    (call,) = git.calls()
    assert call["argv"] == GIT_ARGUMENTS
    assert Path(call["cwd"]).resolve() == instance.resolve()


@pytest.mark.parametrize(
    ("role", "stamp"),
    [
        (None, None),
        ("pm", None),
        ("scrum-master", None),
        ("principal-pm", None),
        ("developer", None),
        (None, "developer"),
        ("pm", "pm"),
    ],
)
def test_no_start_lists_a_name_outside_the_bases_tools_and_the_seven_and_none_twice(
    role, stamp, stand_in, git, instance
):
    with _start(stand_in, git, instance, role=role, stamp=stamp) as session:
        names = _names(session)

    assert len(BASE_TOOLS) == 14
    assert set(names) <= {*BASE_TOOLS, NEW_TOOL, *LAUNCHER_TOOLS}
    assert len(names) == len(set(names))
