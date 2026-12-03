"""An MCP server that reads journeys, asks for moves, and starts, stops and previews launchers.

A session starts the server as its own process by running its start file,
core/mcp/kensaiapp_server.py, through core/tools/locked_python.sh. So does the agent runner,
core/tools/agent_run.py, before the change chain's plan step. It starts the server with --role
tech-lead and with no seat stamp, fetches the Tech Lead's two skills over the skills extension, and
closes the connection before the step's run starts. Either client talks to the server over the Model
Context Protocol's stdio transport, one JSON-RPC 2.0 message per line on standard input and standard
output. The server serves until its standard input closes.

The server does five things, and the last is its boundary.

- It reads. read_journey reads a project's journey files, and read_change_step reads the two state
  files a project's change walk is kept in under system/logs/, the change launcher's and the walk
  launcher's. read_walk_states reads the state files the launchers keep there for the project's four
  kinds of walk, and the next moves of the project's latest refine report. Each call reads the files
  as they stand when it is made, so a later call sees what was written since.
- It asks for a move on the list in core/mcp/kensai_mcp/domain/journey/journey_moves.py. A move
  tool, such as ask_shukuba_retire, asks the skill launcher, launchers/skill/launcher.sh, to start
  the move's skill as a run of its own, under the agent of the seat that owns the move. It returns
  as soon as the launcher has answered, and it does not wait for the run, read the run's output or
  follow its end.
- It starts, stops and previews the owner's five launchers under launchers/: walk, change,
  build-idea, product-docs and prd-and-finish-line. A start tool, such as start_walk, runs one
  launcher for a project with the project alone, as the owner runs it by hand. stop_launcher runs a
  named launcher's --stop. preview_launcher runs a named launcher's --dry-run and returns what it
  printed. The five start tools, stop_launcher and preview_launcher are the launcher tools. Each
  returns as soon as the launcher exits, and it does not wait for or follow anything the launcher
  started.
- It serves skills, through the Model Context Protocol's skills extension,
  io.modelcontextprotocol/skills. It lists the skills, gets one and reads any file of one for the
  skills of each role in SERVED_ROLES, below, read from that role's group,
  skills/<role>/.claude/skills/. A start given --role serves that role's skills when the role is in
  SERVED_ROLES and none otherwise, and a start with no role serves every served role's. A client
  shows each skill under the name it was added by, such as kensaiapp:development-plan. A
  start under a seat stamp serves no skill, and a start that serves no skill declares no skills
  extension. A skill's listing is read from the bytes the server serves, by a reader that reads a
  closed subset of YAML exactly as a YAML parser does and refuses every other shape, so it always
  agrees with the file. A skill whose listing cannot be told truly is left out, with a line on
  standard error: one that is not UTF-8, has no closed frontmatter, writes its frontmatter in a
  shape the reader refuses, has no name equal to its served name, or holds a file that cannot be
  read. Claude Code asks for skills only of a server that answers the 2026-07-28 revision's
  server/discover, which this one does.
- It writes no file in any journey folder. That holds for the server's own process, whether it is
  starting or answering a call. What a started run or a started launcher writes there afterwards is
  that move's or that launcher's own work.

This file holds the tools, the checks on their inputs, and the wiring of the process to its
standard input and output, and it is the one place that builds the adapters. The rules of each
reading, the move set, the owner's launchers, the ending of a run, the ports with their adapters
and the protocol itself each live in a module of their own beside this one. The file takes three
options. --launcher points the server at another program to run in the skill launcher's place.
--launchers-folder points it at another folder to find the owner's five launchers in, each as
<folder>/<name>/launcher.sh, in place of launchers/ in the core/ folder that holds the server.
--role names the seat whose tools the server lists, as the section on the tools below says.

The tools:

Which tools a start lists is fixed when the server starts, by its --role option and by the seat
stamp. The seat stamp is the environment variable KENSAIAPP_SEAT, which the agent runner sets in
the runs it launches, the steps of the change chain among them. The server reads it the way
core/tools/seat.py does, so a value that holds only whitespace is no stamp.

- Under a stamp, the server lists no tool, whatever seat the stamp names and whatever role the
  start was given.
- With role pm, principal-pm or scrum-master and no stamp, it lists the three reading tools, then
  one move tool for each move it can ask for that the seat owns, and no launcher tool.
- With any other role and no stamp, it lists the three reading tools, no move tool and no launcher
  tool.
- With no role and no stamp, it lists the three reading tools, then one move tool for each move it
  can ask for, then the seven launcher tools: the five start tools, then stop_launcher, then
  preview_launcher.

A listing keeps the order of the entries below. A call that names a tool the start does not list is
answered as a call to a tool the server does not hold, and it runs nothing.

Each entry gives a tool's name as the server lists it, then its inputs and its outputs, by the
names its input and output schemas declare. An input in square brackets may be left out. Every tool
needs project, the name of one project. instance_root, the absolute path of an instance root, may
be left out of any call. A move tool's other inputs are the arguments its skill's launcher.md
declares, under the same names. stop_launcher and preview_launcher also need launcher, the name of
one of the five launchers, and a start tool takes no other input.

A call that leaves instance_root out answers for the instance root at or above the server's working
directory: that directory itself when it is an instance root, else the nearest folder above it that
is one. An instance root is a folder holding a file AGENTS.md and a folder system/projects/, so a
change worktree is an instance root of its own. For a move tool, that root is the one the move runs
in. For a launcher tool, it is the working directory the launcher runs in. The server finds that
root once, when it starts. When there is none, a call that leaves instance_root out is refused, and
the refusal names instance_root and asks for its absolute path. A call that gives instance_root
answers for the root it names, whatever the working directory.

read_journey returns the project's picked seed and the stations on its checklist, the entries of
the project's trail, and its open stations, each with the absolute path of the file it was read
from. read_change_step returns the path of the state file it read, a status, the change that walk
carries, and the steps the project's change walk is waiting on. It reads both
system/logs/chain-change-<project>-state.json, which the change launcher keeps, and
system/logs/chain-walk-<project>-state.json, which the walk launcher keeps for the change it
carries, and it answers from the one whose walk has no end, else the one that ended, and from the
later-started one when both are in the same group. When no step is returned, the
status says why.

read_walk_states returns walks, one entry for each of the four state files the launchers keep for
the project under system/logs/: the walk, the change walk, the build-idea queue and the
product-docs walk, in that order. Each entry gives the walk's kind, the path of its state file, a
case, the steps the walk is on, its end and its reason. The case says whether the file is there,
whether it can be read, whether it holds a walk of its kind, and whether that walk has an end. The
end is given as the file records it, and the reason as the file writes it. read_walk_states also
returns latest_report, the project's latest shukuba-refine or nemawashi-refine report, with its
path and its kind, and next_moves, the rows of that report's "## Next moves" table, each cell as
the report writes it. latest_report is null when the project has no refine report. The latest
report is the one whose content entered the repository's history last, so moving a report does
not make it later. The tool only reads. It writes no file and starts no run, and the one program
it runs is git, to read the history of the report folders.

Every move tool returns the same outputs. move names the move's skill and seat names the seat that
owns it. outcome is started when the launcher exits with status 0, and refused in every other case.
Started means the run was started, not that the move was made. The result carries the launcher's
exit status, or the signal that ended it, or the reason it could not be run, with what it wrote to
standard output and to standard error, each kept apart.

Every launcher tool returns launcher, the name of the launcher it ran, and instance_root, the
folder it ran the launcher in. The result carries the launcher's exit status, or the signal that
ended it, or the reason it could not be run, with what it wrote to standard output and to standard
error, each kept apart. Each stream comes back as the launcher wrote it, except that a byte that is
not UTF-8 comes back as U+FFFD. A start tool's outcome is started when the launcher exits with
status 0, and refused in every other case. Started means the launcher started its work, not that
the work was done. stop_launcher's outcome is stopped when the launcher exits with status 0, and
refused in every other case. preview_launcher returns no outcome. A dry run that exits with a
status other than 0 is the launcher's own answer that a start would be refused, and the preview
returns it as it came. The walk and change launchers' dry runs print the step a start would enter
at, in a line such as walk: entry step=specs. A call is refused before any launcher runs when its
project is empty, is "." or "..", holds a "/", a backslash or a NUL character, or begins with "-",
or when launcher is missing or is not one of the five.

A move whose launcher.md is missing or cannot be read, names another seat's agent, or declares
arguments that do not read is left out of the list, with a line on standard error when the server
starts.

    read_journey
        inputs: [instance_root], project
        outputs: project, instance_root, journey, seed_picked, seed_path, stations, trail,
            open_stations
    read_change_step
        inputs: [instance_root], project
        outputs: project, instance_root, state_file, status, change, steps
    read_walk_states
        inputs: [instance_root], project
        outputs: project, instance_root, walks, latest_report, next_moves
    every move tool
        outputs: move, seat, instance_root, outcome, exit_status, signal, launch_error, stdout,
            stderr
    ask_seed_pick
        inputs: [instance_root], project
    ask_stations_from_seed
        inputs: [instance_root], project, [review-path]
    ask_stations_blind_review
        inputs: [instance_root], project
    ask_shukuba_open
        inputs: [instance_root], project
    ask_tobiishi_open
        inputs: [instance_root], project
    ask_shukuba_refine
        inputs: [instance_root], project, [unit-key]
    ask_tobiishi_drop
        inputs: [instance_root], project, key, reason
    ask_shukuba_retire
        inputs: [instance_root], project, [station]
    ask_nemawashi_retire
        inputs: [instance_root], project
    ask_nemawashi_refine
        inputs: [instance_root], project, [seed]
    ask_seeds_from_product_docs
        inputs: [instance_root], project
    ask_product_fdr
        inputs: [instance_root], project
    start_walk
        inputs: [instance_root], project
        outputs: launcher, instance_root, outcome, exit_status, signal, launch_error, stdout,
            stderr
    start_change
        inputs: [instance_root], project
        outputs: launcher, instance_root, outcome, exit_status, signal, launch_error, stdout,
            stderr
    start_build_idea
        inputs: [instance_root], project
        outputs: launcher, instance_root, outcome, exit_status, signal, launch_error, stdout,
            stderr
    start_product_docs
        inputs: [instance_root], project
        outputs: launcher, instance_root, outcome, exit_status, signal, launch_error, stdout,
            stderr
    start_prd_and_finish_line
        inputs: [instance_root], project
        outputs: launcher, instance_root, outcome, exit_status, signal, launch_error, stdout,
            stderr
    stop_launcher
        inputs: [instance_root], project, launcher
        outputs: launcher, instance_root, outcome, exit_status, signal, launch_error, stdout,
            stderr
    preview_launcher
        inputs: [instance_root], project, launcher
        outputs: launcher, instance_root, exit_status, signal, launch_error, stdout, stderr

Adding the server to a session:

Each line below adds the server under the name kensaiapp and starts it on the Python the
instance's .python-version names. Each provider has two lines. The first is run from the instance
root and names the server's files by paths relative to it, so the server starts when it is
launched from there. The second adds the server for every session of the user and names the files
by absolute paths, so the server starts wherever it is launched from. In the second line,
<instance-root> stands for the absolute path of the instance root, and is replaced by that path
before the line is run. Claude Code's second line adds the server at user scope with --scope user.
Codex has no scope option, and the server it adds is in the user's own configuration, so its
second line differs from its first only in its paths.

Claude Code starts a server added at user scope in the folder the session was started in. A call
that leaves instance_root out then answers for the instance that folder is in, and is refused
when the session was started outside every instance.

The lines below give no role, so the server they add lists every tool outside a launched run. To
add the server for one seat, end its line with --role and that seat's name, such as --role pm.

    claude mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py
    claude mcp add --scope user kensaiapp -- <instance-root>/core/tools/locked_python.sh <instance-root>/core/mcp/kensaiapp_server.py
    codex mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py
    codex mcp add kensaiapp -- <instance-root>/core/tools/locked_python.sh <instance-root>/core/mcp/kensaiapp_server.py

Seat-owned skills with no tool:

Each skill below has a launcher.md whose Agent field names pm, principal-pm or scrum-master, and
the server offers no tool for it, because the server offers a tool only for a skill on the list of
moves in core/mcp/kensai_mcp/domain/journey/journey_moves.py. Each entry says what its skill is and
that it is not on that list.

    tobiishi-seal: The seal is the last step of the change pipeline, and the change chain runs it.
        The skill is not on the list of moves in journey_moves.py.
    nemawashi-unpick: Un-picking sets a picked seed down unfinished, back in the candidate pool.
        It is not a turn of the journey's loop. The skill is not on the list of moves in
        journey_moves.py.
    nemawashi-drop: Dropping kills a seed that was ruled out or superseded. It is not a turn of
        the journey's loop. The skill is not on the list of moves in journey_moves.py.

Licences:

The server's files are its start file, core/mcp/kensaiapp_server.py, this file, and the modules
they import, directly or through another of them: the modules under core/mcp/kensai_mcp/,
core/tools/skill_path.py and core/tools/seat.py. They import nothing but Python's standard library
and each other. Everything else they import is listed here with its licence.

    standard library: Python Software Foundation License (PSF-2.0)
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

import seat
from kensai_mcp.entrypoints.kensaiapp import __version__
from kensai_mcp.adapters.journey import (
    DiskChangeStateFiles,
    DiskInstanceRootMarks,
    DiskJourneyFiles,
    DiskLauncherDeclarations,
    DiskSkillFiles,
    SubprocessLauncherProcess,
)
from kensai_mcp.domain.journey.change_step_reading import (
    ChangeStatus,
    ChangeStepReader,
    ChangeStepReading,
)
from kensai_mcp.domain.journey.instance_root import nearest_instance_root
from kensai_mcp.domain.journey.journey_moves import (
    MOVES,
    LeftOutMove,
    LeftOutReason,
    MoveAsker,
    MoveDeclaration,
    MoveRefused,
    RefusalReason,
    declared_moves,
)
from kensai_mcp.domain.journey.journey_reading import (
    JourneyReader,
    JourneyReading,
    UnknownProjectError,
)
from kensai_mcp.domain.journey.launcher_call import LauncherEnding
from kensai_mcp.domain.journey.mcp_stdio import StdioServer, Tool, ToolResult
from kensai_mcp.domain.journey.skill_serving import ServedSkill, SkillCatalogue
from kensai_mcp.domain.journey.owner_launchers import (
    LAUNCHERS,
    LauncherOperation,
    LauncherRefusalReason,
    LauncherRefused,
    LauncherRunner,
)
from kensai_mcp.domain.journey.refine_reports_reading import (
    NextMove,
    RefineReport,
    RefineReportReader,
    ReportKind,
)
from kensai_mcp.domain.journey.walk_states_reading import (
    DocumentStep,
    QueueRowStep,
    Step,
    WalkCase,
    WalkKind,
    WalkState,
    WalkStatesReader,
    WalkStatesReading,
)
from kensai_mcp.ports.journey import SkillFiles

READ_JOURNEY = "read_journey"
READ_CHANGE_STEP = "read_change_step"
READ_WALK_STATES = "read_walk_states"
SERVER_NAME = "kensaiapp"
# What a session reads once the server has answered initialize: when to reach for the tools.
_INSTRUCTIONS = (
    "Use this server for any question about where a KensaiApp project stands, what is running, "
    "what waits on the owner, or what comes next. "
    "Use it instead of reading the project's journey files or its logs yourself. "
    "read_journey returns a project's journey as data, read_change_step returns the steps its "
    "change walk is waiting on, and read_walk_states returns where each of its walks stands. "
    "These three only read, and none of them writes a file. "
    "A tool whose name begins ask_ asks for a move on the server's list to be started as a run "
    "of its own. "
    "A tool whose name begins start_ starts one of the owner's launchers for a project. "
    "stop_launcher runs one launcher's stop for a project. "
    "preview_launcher returns what a launcher's dry run prints, and starts nothing. "
    "Call a start_ tool, stop_launcher or an ask_ tool only when the owner asks for that start, "
    "that stop or that move. "
    "An outcome of started means that the launcher or the move's run has started its work, not "
    "that the work was done. "
    "Every tool needs the project's name. instance_root may be left out. "
    "The server then answers for the instance root at or above its working directory, "
    "and refuses the call, naming instance_root, when there is none."
)

_TOOL_DESCRIPTION = (
    "Read one project's journey from an instance's files and return it as data. "
    "The reading has three parts. "
    "The stations are one per checklist line of the picked seed in journey/nemawashi/, "
    "in the order the lines stand, each with its name, whether it is ticked, "
    "and the path of the seed file it was read from. "
    "When journey/nemawashi/ holds no seed or more than one, no seed is picked, "
    "the reading says so, and it has no stations. "
    "The trail is one entry per .md file in journey/shukuba/trail/, in file-name order, "
    "each with its path. "
    "The open stations are one per .md file in journey/shukuba/ other than README.md, "
    "in file-name order, each with its path and the text of its \"## Reached when\" section, "
    "or none when it has no such section. "
    "Every path is absolute. The tool only reads, and it writes no file."
)
_INSTANCE_ROOT_DESCRIPTION = (
    "The absolute path of the instance root to read from: the folder that holds system/projects/. "
    "Leave it out and the server reads from the instance root at or above its working "
    "directory. When there is none, the call is refused. A relative path is refused."
)
_PROJECT_DESCRIPTION = (
    "The name of one project: a folder directly under system/projects/ in the instance root. "
    "A path, \".\", \"..\" or an empty name is refused."
)
_CHANGE_STEP_DESCRIPTION = (
    "Read the steps one project's change walk is waiting on, "
    "from the state files its change walk is kept in, and return them as data. "
    "A change walk is kept in one of two files in the instance root, where <project> is the "
    "project's name: system/logs/chain-change-<project>-state.json, which the change launcher "
    "keeps, and system/logs/chain-walk-<project>-state.json, which the walk launcher keeps for "
    "the change it carries. Both are read. "
    "The answer is from the file whose change walk has no end, running or between two launches; "
    "else from the one whose walk ended. When both files are in the same one of those two "
    "groups, the answer is from the one whose walk started later. When that cannot be told, a "
    "running walk wins over one between launches, and then the change launcher's file. When "
    "neither holds a change walk, the answer is from the change launcher's file, or from the walk "
    "launcher's when the change launcher's is not there. "
    "The files are read afresh on every call, so a call made after the chain moves on returns "
    "the new step. "
    "The result always holds the project, the instance root, the path of the state file the "
    "answer is from, a status, the change, and a list of steps. "
    "The change is the key of the change that file's walk carries, or null when it records none. "
    "The status is running when the file holds a change walk with no end "
    "that waits on at least one step. "
    "The steps are then one per step the walk waits on, in the order the file holds them. "
    "Each step has a name and a run. "
    "The run is the key the walk holds the step under. "
    "The name is the one the chain records for the step, or the run when the chain records none. "
    "The runs of one step, such as an audit of each skill, share the step's name "
    "and differ by run. "
    "Every other status says why no step is returned, and the list of steps is empty. "
    "The status is no-state-file when neither file is there, "
    "unreadable when it cannot be read or does not hold JSON, "
    "not-a-change-walk when it holds anything but a change walk, "
    "ended when the walk has an end, "
    "and nothing-pending when the walk has no end and waits on no step, "
    "as between two launches. "
    "The tool reads the files alone, "
    "and it does not check whether the walk's launches are still alive. "
    "Every path is absolute. The tool only reads, and it writes no file."
)
_CHANGE_STEP_INSTANCE_ROOT_DESCRIPTION = (
    "The absolute path of the instance root to read from: the folder that holds system/logs/. "
    "Leave it out and the server reads from the instance root at or above its working "
    "directory. When there is none, the call is refused. A relative path is refused."
)
_CHANGE_STEP_PROJECT_DESCRIPTION = (
    "The name of one project, which is the name of its folder under system/projects/. "
    "The tool reads system/logs/chain-change-<project>-state.json and "
    "system/logs/chain-walk-<project>-state.json in the instance root, "
    "where <project> is this name, and it does not need the project's folder to exist. "
    "A path, \".\", \"..\" or an empty name is refused."
)
_WALK_STATES_DESCRIPTION = (
    "Read where each of one project's four walks stands, and the next moves of its latest refine "
    "report, and return them as data. The walks are read from the state files the launchers keep "
    "for the project in system/logs/ in the instance root: chain-walk-<project>-state.json for the "
    "walk, chain-change-<project>-state.json for the change walk, build-idea-<project>-state.json "
    "for the build-idea queue and chain-<project>-state.json for the product-docs walk, where "
    "<project> is the project's name. The files are read afresh on every call, so a call made "
    "after a walk moves on returns its new state. The result always holds the project, the "
    "instance root, four walks, the latest report and a list of next moves. The walks come in the "
    "order walk, change, build-idea, product-docs, each with its kind, the path of its state file, "
    "a case, an end, a reason and a list of steps. The case is no-state-file when the file is not "
    "there, unreadable when it cannot be read or does not hold JSON, not-a-walk-of-its-kind when "
    "it holds anything but a walk of its kind, ended when it holds a walk of its kind that has an "
    "end, and running when it holds a walk of its kind with no end. Which kind of walk a file "
    "holds is read from what it holds, never from its name. The end is the end as the file records "
    "it when the case is ended, and null otherwise. The reason is the reason the file records, "
    "whenever it records one that is not empty, and null otherwise. Only a running walk has steps, "
    "in the order the file holds them, and its list is empty when it waits on no step, as between "
    "two launches. A step of the walk or the change walk has a name and a run, as read_change_step "
    "gives them. A step of the build-idea queue has the number of a row the queue waits on and the "
    "move that row records, or null when it records none. The product-docs walk has one step, the "
    "document its pending launch is writing, else the document it records as current, and none "
    "when it names neither. A refine report is a file whose name ends _report.md: a shukuba-refine "
    "report sits in one of the project's seed folders, directly in "
    "system/projects/<project>/journey/nemawashi/ or in its trail/ folder, and a nemawashi-refine "
    "report sits in system/projects/<project>/docs/nemawashi-refine/. A seed in unpicked/ or drop/ "
    "holds none. The latest report is the one whose content entered the repository's history last, "
    "read from git by the author time of the earliest commit that holds that content, so moving a "
    "report does not make it later. A report not yet committed is later than every committed one. "
    "Between two reports that cannot be told apart, the nemawashi-refine report is the latest, and "
    "then the one whose path sorts last. The latest report gives its path, its kind, "
    "shukuba-refine or nemawashi-refine, that author time in UTC, or null when its content is in "
    "no commit or the history cannot be read, and whether it could be read. The next moves are the "
    "rows of its \"## Next moves\" table, in table order, each with its number, move, whose, "
    "command, after and from cells as the report writes them, with the spaces at their two ends "
    "removed, and null for a cell the row does not have. A report with no such table, or one that "
    "could not be read, gives no next moves, and an earlier report never fills in for it. When the "
    "project has no refine report, the latest report is null and the list of next moves is empty, "
    "and the call is not refused. The tool reads the files alone, and it does not check whether a "
    "walk's launches are still alive. Every path is absolute. The tool only reads, and it writes "
    "no file."
)
_WALK_STATES_INSTANCE_ROOT_DESCRIPTION = (
    "The absolute path of the instance root to read from: the folder that holds system/logs/ and "
    "system/projects/. Leave it out and the server reads from the instance root at or above its "
    "working directory. When there is none, the call is refused. A relative path is refused."
)
_WALK_STATES_PROJECT_DESCRIPTION = (
    "The name of one project, which is the name of its folder under system/projects/. The tool "
    "reads the project's four state files in system/logs/ and its refine reports under "
    "system/projects/<project>/ in the instance root, where <project> is this name, and it does "
    "not need the project's folder to exist. A path, \".\", \"..\" or an empty name is refused."
)

_NO_ROOT_FOUND = (
    "No instance root was found at or above the server's working directory, "
    "so none could be used in its place. "
)
_INSTANCE_ROOT_NOT_FOUND = (
    "instance_root is missing. "
    + _NO_ROOT_FOUND
    + "Give the absolute path of the instance root whose project's journey you want to read."
)
_CHANGE_STEP_INSTANCE_ROOT_NOT_FOUND = (
    "instance_root is missing. "
    + _NO_ROOT_FOUND
    + "Give the absolute path of the instance root whose system/logs/ holds the change walk "
    "you want to read."
)
_WALK_STATES_INSTANCE_ROOT_NOT_FOUND = (
    "instance_root is missing. "
    + _NO_ROOT_FOUND
    + "Give the absolute path of the instance root whose project's walks and refine reports "
    "you want to read."
)
_INSTANCE_ROOT_NOT_A_STRING = "instance_root must be a string holding an absolute path."
_INSTANCE_ROOT_RELATIVE = (
    "instance_root '{instance_root}' is not an absolute path. "
    "Give the instance root as an absolute path. "
    "A relative one is not resolved against the server's working directory."
)
_PROJECT_MISSING = (
    "project is missing. "
    "Give the name of one folder directly under system/projects/ in the instance root."
)
_PROJECT_NOT_A_STRING = "project must be a string holding one folder name under system/projects/."
_PROJECT_EMPTY = (
    "project is empty. "
    "Give the name of one folder directly under system/projects/ in the instance root."
)
_PROJECT_IS_DOT = (
    "project '{project}' is not a project name. "
    "Give the name of one folder directly under system/projects/, not '.' or '..'."
)
_PROJECT_HOLDS_A_SEPARATOR = (
    "project '{project}' holds a '/' or a '\\'. "
    "Give one folder name directly under system/projects/, not a path."
)
_NO_JOURNEY_FOLDER = (
    "No journey folder for project '{project}' under '{instance_root}'. "
    "A project's journey is read from system/projects/{project}/journey/ in that root. "
    "Check the name against the folders in system/projects/."
)
_FILE_COULD_NOT_BE_READ = (
    "A file in the journey of project '{project}' could not be read, "
    "so no reading was returned: {error}"
)
_UNDECLARED_ARGUMENT = (
    "'{name}' is not an input of this tool. The inputs are instance_root and project."
)

_MOVE_INSTANCE_ROOT_NOT_FOUND = (
    "instance_root is missing. "
    + _NO_ROOT_FOUND
    + "Give the absolute path of the instance root the move is to run in: "
    "the folder that holds system/projects/."
)
_MOVE_UNDECLARED_ARGUMENT = "'{name}' is not an input of this tool. Its inputs are {inputs}."
_MOVE_INSTANCE_ROOT_DESCRIPTION = (
    "The absolute path of the instance root the move runs in: the folder that holds "
    "system/projects/. The skill launcher is run there and is given this root. "
    "Leave it out and the move runs in the instance root at or above the server's working "
    "directory. When there is none, the call is refused and nothing is started. "
    "A relative path is refused."
)
_MOVE_INPUT_DESCRIPTIONS = {
    "project": (
        "The name of one project: a folder directly under system/projects/ in the instance "
        "root. A name the skill launcher does not find there is refused by the launcher, "
        "and its refusal comes back as the result."
    ),
    "key": (
        "The change key of a change unit: the name of its folder under journey/tobiishi/, "
        "in the form YYYY-MM-DD_<slug>."
    ),
    "reason": (
        "The reason for the move, in the caller's own words. It is passed to the skill as given."
    ),
    "station": (
        "The dated stem of a station: its file name under journey/shukuba/, without .md. "
        "Leave it out and the skill works out the station from the project alone."
    ),
    "unit-key": (
        "The change key of the sealed or halted change unit to review. Leave it out and "
        "the skill reviews the unit the project's contexts/CONTEXT_PM.md names as sealed, "
        "or stops and says which is missing."
    ),
    "seed": (
        "The name of the retired seed to answer, as it stands in journey/nemawashi/trail/. "
        "Leave it out and the skill answers the seed the project's latest retire commit names."
    ),
}
_MOVE_INPUT_DESCRIPTION_FALLBACK = (
    "The {name} argument of the {skill} skill, as that skill's launcher.md declares it."
)
_MOVE_REFUSALS = {
    RefusalReason.MISSING: (
        "{argument} is missing. The {skill} move needs it, so nothing was started."
    ),
    RefusalReason.AFTER_A_MISSING_ARGUMENT: (
        "{argument} is given, but an optional input declared before it is not. "
        "The skill launcher takes its arguments by position, so it would read {argument} "
        "as that earlier input. Give the earlier input as well, or leave {argument} out. "
        "Nothing was started."
    ),
    RefusalReason.NOT_A_STRING: "{argument} must be a string. Nothing was started.",
    RefusalReason.HOLDS_A_NUL: (
        "{argument} holds a NUL character, which the skill launcher cannot be given. "
        "Nothing was started."
    ),
    RefusalReason.LOOKS_LIKE_A_FLAG: (
        "{argument} '{value}' would be read by the skill launcher as one of its own options, "
        'not as a value, because it begins with "--", or begins with "-" and holds no '
        "whitespace. Nothing was started."
    ),
}

_LEFT_OUT_LINES = {
    LeftOutReason.NO_LAUNCHER_MD: (
        "kensaiapp: left out the {skill} move: no single skill folder holding a "
        "launcher.md was found for {skill}, so the skill launcher cannot start it. "
        "{tool} is not listed."
    ),
    LeftOutReason.UNREADABLE_LAUNCHER_MD: (
        "kensaiapp: left out the {skill} move: its launcher.md could not be read: "
        "{detail}. {tool} is not listed."
    ),
    LeftOutReason.ANOTHER_AGENT: (
        "kensaiapp: left out the {skill} move: its launcher.md names the agent "
        "{detail}, and the move is the {seat} seat's. {tool} is not listed."
    ),
    LeftOutReason.UNREADABLE_ARGUMENTS: (
        "kensaiapp: left out the {skill} move: its launcher.md's Arguments line could "
        "not be read at {detail}. Each argument there is written <name> when it is required "
        "and [<name>] when it is optional, with every required one first and no name twice. "
        "{tool} is not listed."
    ),
}
# The same reason, when the file names no agent at all.
_LEFT_OUT_NO_AGENT = (
    "kensaiapp: left out the {skill} move: its launcher.md names no agent, and the move "
    "is the {seat} seat's. {tool} is not listed."
)
_LAUNCHER_OPTION_HELP = (
    "The program to run in the skill launcher's place when a move tool is called. It is read "
    "once, when the server starts. A relative path is taken against the working directory "
    "the server starts in. Without this option the server runs launchers/skill/launcher.sh "
    "in the core/ folder that holds the server."
)
_ROLE_OPTION_HELP = (
    "The seat whose move tools the server lists: pm, principal-pm or scrum-master. With one of "
    "them, the server lists the three reading tools and that seat's move tools, and no launcher "
    "tool. With any other value, it lists the three reading tools only. Without this option it "
    "lists every tool: the three reading tools, every move tool, and the seven launcher tools "
    "that start, stop and preview the owner's launchers. It is read once, when the server "
    "starts. When KENSAIAPP_SEAT holds more than whitespace, as it does in a launched run, the "
    "server lists no tool, whatever its role."
)
_LAUNCHERS_FOLDER_OPTION_HELP = (
    "The folder to find the owner's five launchers in when a start, stop or preview tool is "
    "called, each as <folder>/<name>/launcher.sh, where <name> is walk, change, build-idea, "
    "product-docs or prd-and-finish-line. It replaces all five at once. It is read once, when "
    "the server starts. A relative path is taken against the working directory the server "
    "starts in. Without this option the server runs the launchers in launchers/ in the core/ "
    "folder that holds the server."
)
_LAUNCHERS_FOLDER = "launchers"
_LAUNCHER_PARTS = (_LAUNCHERS_FOLDER, "skill", "launcher.sh")

# Each move's description, one paragraph, as change_text.md gives it.
_MOVE_DESCRIPTIONS = {
    "seed-pick": (
        "Ask for a project's next seed to be picked. The run chooses one seed from the "
        "project's journey/nemawashi/unpicked/ pool and lifts it to the seedbed root, "
        "journey/nemawashi/. The move is the PM's, and the run goes under the pm agent. "
        "This tool asks the skill launcher, launchers/skill/launcher.sh, to start the "
        "seed-pick skill as a run of its own in the instance root given. It returns as "
        "soon as the launcher has answered, without waiting for the run or reading the "
        "run's output. The outcome is started when the launcher exits with status 0, and "
        "refused in every other case. The result carries the launcher's exit status, or "
        "the signal that ended it, or the reason it could not be run, with what it wrote "
        "to standard output and to standard error, each kept apart. Started means the run "
        "was started, not that the move was made: the run's own checks may still stop it "
        "after it starts. A call is refused before the launcher runs, with a message "
        "naming the input, when an input is missing or is not one of this tool's, or when "
        "a value would be read by the launcher as one of its own options. The server "
        "writes no file in the journey. What the started run writes there is the move's "
        "own work."
    ),
    "stations-from-seed": (
        "Ask for the station checklist of a project's picked seed, the single seed at the "
        "root of journey/nemawashi/, to be re-cut into the stations that will be walked. "
        "The run re-cuts it from the proposal the seed arrived with. The move is the "
        "PM's, and the run goes under the pm agent. This tool asks the skill launcher, "
        "launchers/skill/launcher.sh, to start the stations-from-seed skill as a run of "
        "its own in the instance root given. It returns as soon as the launcher has "
        "answered, without waiting for the run or reading the run's output. The outcome "
        "is started when the launcher exits with status 0, and refused in every other "
        "case. The result carries the launcher's exit status, or the signal that ended "
        "it, or the reason it could not be run, with what it wrote to standard output and "
        "to standard error, each kept apart. Started means the run was started, not that "
        "the move was made: the run's own checks may still stop it after it starts. A "
        "call is refused before the launcher runs, with a message naming the input, when "
        "an input is missing or is not one of this tool's, or when a value would be read "
        "by the launcher as one of its own options. The server writes no file in the "
        "journey. What the started run writes there is the move's own work."
    ),
    "stations-blind-review": (
        "Ask for a blind review of the station checklist of a project's picked seed, the "
        "single seed at the root of journey/nemawashi/. The run is a fresh session that "
        "did not write the checklist, and it writes its review in the project's docs/ "
        "folder. The move is the PM's, and the run goes under the pm agent. This tool "
        "asks the skill launcher, launchers/skill/launcher.sh, to start the "
        "stations-blind-review skill as a run of its own in the instance root given. It "
        "returns as soon as the launcher has answered, without waiting for the run or "
        "reading the run's output. The outcome is started when the launcher exits with "
        "status 0, and refused in every other case. The result carries the launcher's "
        "exit status, or the signal that ended it, or the reason it could not be run, "
        "with what it wrote to standard output and to standard error, each kept apart. "
        "Started means the run was started, not that the move was made: the run's own "
        "checks may still stop it after it starts. A call is refused before the launcher "
        "runs, with a message naming the input, when an input is missing or is not one of "
        "this tool's, or when a value would be read by the launcher as one of its own "
        "options. The server writes no file in the journey. What the started run writes "
        "there is the move's own work."
    ),
    "shukuba-open": (
        "Ask for a project's next station to be opened. The run opens the next unticked "
        "station on the picked seed as a file in journey/shukuba/. The move is the PM's, "
        "and the run goes under the pm agent. This tool asks the skill launcher, "
        "launchers/skill/launcher.sh, to start the shukuba-open skill as a run of its own "
        "in the instance root given. It returns as soon as the launcher has answered, "
        "without waiting for the run or reading the run's output. The outcome is started "
        "when the launcher exits with status 0, and refused in every other case. The "
        "result carries the launcher's exit status, or the signal that ended it, or the "
        "reason it could not be run, with what it wrote to standard output and to "
        "standard error, each kept apart. Started means the run was started, not that the "
        "move was made: the run's own checks may still stop it after it starts. A call is "
        "refused before the launcher runs, with a message naming the input, when an input "
        "is missing or is not one of this tool's, or when a value would be read by the "
        "launcher as one of its own options. The server writes no file in the journey. "
        "What the started run writes there is the move's own work."
    ),
    "tobiishi-open": (
        "Ask for a project's next change unit to be opened. When a station is open, the "
        "run writes the change request that station determines, under journey/tobiishi/. "
        "When no station is open, the run takes the one next move instead. The move is "
        "the PM's, and the run goes under the pm agent. This tool asks the skill "
        "launcher, launchers/skill/launcher.sh, to start the tobiishi-open skill as a run "
        "of its own in the instance root given. It returns as soon as the launcher has "
        "answered, without waiting for the run or reading the run's output. The outcome "
        "is started when the launcher exits with status 0, and refused in every other "
        "case. The result carries the launcher's exit status, or the signal that ended "
        "it, or the reason it could not be run, with what it wrote to standard output and "
        "to standard error, each kept apart. Started means the run was started, not that "
        "the move was made: the run's own checks may still stop it after it starts. A "
        "call is refused before the launcher runs, with a message naming the input, when "
        "an input is missing or is not one of this tool's, or when a value would be read "
        "by the launcher as one of its own options. The server writes no file in the "
        "journey. What the started run writes there is the move's own work."
    ),
    "shukuba-refine": (
        "Ask for a project's route to be re-read after a change unit has landed. The run "
        "reviews the sealed or halted unit against the picked seed's route, and writes "
        "the route's moves, a report and recommendations beside the seed. The move is the "
        "PM's, and the run goes under the pm agent. This tool asks the skill launcher, "
        "launchers/skill/launcher.sh, to start the shukuba-refine skill as a run of its "
        "own in the instance root given. It returns as soon as the launcher has answered, "
        "without waiting for the run or reading the run's output. The outcome is started "
        "when the launcher exits with status 0, and refused in every other case. The "
        "result carries the launcher's exit status, or the signal that ended it, or the "
        "reason it could not be run, with what it wrote to standard output and to "
        "standard error, each kept apart. Started means the run was started, not that the "
        "move was made: the run's own checks may still stop it after it starts. A call is "
        "refused before the launcher runs, with a message naming the input, when an input "
        "is missing or is not one of this tool's, or when a value would be read by the "
        "launcher as one of its own options. The server writes no file in the journey. "
        "What the started run writes there is the move's own work."
    ),
    "tobiishi-drop": (
        "Ask for a halted change unit whose request will not be walked as written to be "
        "dropped. The run moves the unit to journey/tobiishi/drop/, closes its worktrees "
        "and keeps its branches. The move is the PM's, and the run goes under the pm "
        "agent. This tool asks the skill launcher, launchers/skill/launcher.sh, to start "
        "the tobiishi-drop skill as a run of its own in the instance root given. It "
        "returns as soon as the launcher has answered, without waiting for the run or "
        "reading the run's output. The outcome is started when the launcher exits with "
        "status 0, and refused in every other case. The result carries the launcher's "
        "exit status, or the signal that ended it, or the reason it could not be run, "
        "with what it wrote to standard output and to standard error, each kept apart. "
        "Started means the run was started, not that the move was made: the run's own "
        "checks may still stop it after it starts. A call is refused before the launcher "
        "runs, with a message naming the input, when an input is missing or is not one of "
        "this tool's, or when a value would be read by the launcher as one of its own "
        "options. The server writes no file in the journey. What the started run writes "
        "there is the move's own work."
    ),
    "shukuba-retire": (
        "Ask for an open station whose reached-when is met to be closed. The run moves "
        "the station to journey/shukuba/trail/ and ticks its item on the picked seed. The "
        "move is the Scrum Master's, and the run goes under the scrum-master agent. This "
        "tool asks the skill launcher, launchers/skill/launcher.sh, to start the "
        "shukuba-retire skill as a run of its own in the instance root given. It returns "
        "as soon as the launcher has answered, without waiting for the run or reading the "
        "run's output. The outcome is started when the launcher exits with status 0, and "
        "refused in every other case. The result carries the launcher's exit status, or "
        "the signal that ended it, or the reason it could not be run, with what it wrote "
        "to standard output and to standard error, each kept apart. Started means the run "
        "was started, not that the move was made: the run's own checks may still stop it "
        "after it starts. A call is refused before the launcher runs, with a message "
        "naming the input, when an input is missing or is not one of this tool's, or when "
        "a value would be read by the launcher as one of its own options. The server "
        "writes no file in the journey. What the started run writes there is the move's "
        "own work."
    ),
    "nemawashi-retire": (
        "Ask for a project's picked seed to be retired once its whole checklist is "
        "walked. The run moves the seed to journey/nemawashi/trail/. The move is the "
        "Scrum Master's, and the run goes under the scrum-master agent. This tool asks "
        "the skill launcher, launchers/skill/launcher.sh, to start the nemawashi-retire "
        "skill as a run of its own in the instance root given. It returns as soon as the "
        "launcher has answered, without waiting for the run or reading the run's output. "
        "The outcome is started when the launcher exits with status 0, and refused in "
        "every other case. The result carries the launcher's exit status, or the signal "
        "that ended it, or the reason it could not be run, with what it wrote to standard "
        "output and to standard error, each kept apart. Started means the run was "
        "started, not that the move was made: the run's own checks may still stop it "
        "after it starts. A call is refused before the launcher runs, with a message "
        "naming the input, when an input is missing or is not one of this tool's, or when "
        "a value would be read by the launcher as one of its own options. The server "
        "writes no file in the journey. What the started run writes there is the move's "
        "own work."
    ),
    "nemawashi-refine": (
        "Ask for a retired seed to be answered and the project's pool of candidate seeds "
        "to be re-read. The run processes every recommendation the seed's walk left, "
        "keeps, modifies or drops candidate seeds, and writes its report under the "
        "project's docs/nemawashi-refine/ folder. The move is the Principal PM's, and the "
        "run goes under the principal-pm agent. This tool asks the skill launcher, "
        "launchers/skill/launcher.sh, to start the nemawashi-refine skill as a run of its "
        "own in the instance root given. It returns as soon as the launcher has answered, "
        "without waiting for the run or reading the run's output. The outcome is started "
        "when the launcher exits with status 0, and refused in every other case. The "
        "result carries the launcher's exit status, or the signal that ended it, or the "
        "reason it could not be run, with what it wrote to standard output and to "
        "standard error, each kept apart. Started means the run was started, not that the "
        "move was made: the run's own checks may still stop it after it starts. A call is "
        "refused before the launcher runs, with a message naming the input, when an input "
        "is missing or is not one of this tool's, or when a value would be read by the "
        "launcher as one of its own options. The server writes no file in the journey. "
        "What the started run writes there is the move's own work."
    ),
    "seeds-from-product-docs": (
        "Ask for the settled documents of the product a project's card names to be cut "
        "into seeds. The run writes candidate seeds, each with a proposed station "
        "checklist, into the project's journey/nemawashi/unpicked/ pool. The move is the "
        "Principal PM's, and the run goes under the principal-pm agent. This tool asks "
        "the skill launcher, launchers/skill/launcher.sh, to start the "
        "seeds-from-product-docs skill as a run of its own in the instance root given. It "
        "returns as soon as the launcher has answered, without waiting for the run or "
        "reading the run's output. The outcome is started when the launcher exits with "
        "status 0, and refused in every other case. The result carries the launcher's "
        "exit status, or the signal that ended it, or the reason it could not be run, "
        "with what it wrote to standard output and to standard error, each kept apart. "
        "Started means the run was started, not that the move was made: the run's own "
        "checks may still stop it after it starts. A call is refused before the launcher "
        "runs, with a message naming the input, when an input is missing or is not one of "
        "this tool's, or when a value would be read by the launcher as one of its own "
        "options. The server writes no file in the journey. What the started run writes "
        "there is the move's own work."
    ),
    "product-fdr": (
        "Ask for the FDR, the behavioural contract of the product a project's card names, "
        "to be written or revised. The run writes the FDR in the product's docs/ folder "
        "from the product's PRD, and from its SRS and SDD where the product has them. What "
        "the run cannot settle it writes into a companion file beside the FDR for the owner"
        " to answer, and a later run folds the answers in. The move is the Principal PM's, "
        "and the run goes under the principal-pm agent. This tool asks the skill launcher, "
        "launchers/skill/launcher.sh, to start the product-fdr skill as a run of its own in"
        " the instance root given. It returns as soon as the launcher has answered, without"
        " waiting for the run or reading the run's output. The outcome is started when the "
        "launcher exits with status 0, and refused in every other case. The result carries "
        "the launcher's exit status, or the signal that ended it, or the reason it could "
        "not be run, with what it wrote to standard output and to standard error, each kept"
        " apart. Started means the run was started, not that the move was made: the run's "
        "own checks may still stop it after it starts. A call is refused before the "
        "launcher runs, with a message naming the input, when an input is missing or is not"
        " one of this tool's, or when a value would be read by the launcher as one of its "
        "own options. The server writes no file in the journey or in the product's docs/ "
        "folder. What the started run writes there is the move's own work."
    ),
}

_STRING = {"type": "string"}
_NULLABLE_STRING = {"type": ["string", "null"]}


def _array_of(properties: dict) -> dict:
    return {
        "type": "array",
        "items": {"type": "object", "properties": properties, "required": list(properties)},
    }


_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "instance_root": {**_STRING, "description": _INSTANCE_ROOT_DESCRIPTION},
        "project": {**_STRING, "description": _PROJECT_DESCRIPTION},
    },
    "required": ["project"],
    "additionalProperties": False,
}

_OUTPUT_PROPERTIES = {
    "project": _STRING,
    "instance_root": _STRING,
    "journey": _STRING,
    "seed_picked": {"type": "boolean"},
    "seed_path": _NULLABLE_STRING,
    "stations": _array_of({"name": _STRING, "ticked": {"type": "boolean"}, "path": _STRING}),
    "trail": _array_of({"name": _STRING, "path": _STRING}),
    "open_stations": _array_of(
        {"name": _STRING, "path": _STRING, "reached_when": _NULLABLE_STRING}
    ),
}
_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": _OUTPUT_PROPERTIES,
    "required": list(_OUTPUT_PROPERTIES),
}

_CHANGE_STEP_INPUT_SCHEMA = {
    **_INPUT_SCHEMA,
    "properties": {
        "instance_root": {**_STRING, "description": _CHANGE_STEP_INSTANCE_ROOT_DESCRIPTION},
        "project": {**_STRING, "description": _CHANGE_STEP_PROJECT_DESCRIPTION},
    },
}

_CHANGE_STEP_OUTPUT_PROPERTIES = {
    "project": _STRING,
    "instance_root": _STRING,
    "state_file": _STRING,
    "status": {**_STRING, "enum": [status.value for status in ChangeStatus]},
    "change": _NULLABLE_STRING,
    "steps": _array_of({"step": _STRING, "run": _STRING}),
}
_CHANGE_STEP_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": _CHANGE_STEP_OUTPUT_PROPERTIES,
    "required": list(_CHANGE_STEP_OUTPUT_PROPERTIES),
}

_WALK_STATES_INPUT_SCHEMA = {
    **_INPUT_SCHEMA,
    "properties": {
        "instance_root": {**_STRING, "description": _WALK_STATES_INSTANCE_ROOT_DESCRIPTION},
        "project": {**_STRING, "description": _WALK_STATES_PROJECT_DESCRIPTION},
    },
}


def _closed_object(properties: dict, *, nullable: bool = False) -> dict:
    """An object schema that requires every property it declares and allows no other."""
    return {
        "type": ["object", "null"] if nullable else "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


# A step is one of three shapes, so each property is optional and the shape is the kind's.
_STEP_PROPERTIES = {
    "step": _STRING,
    "run": _STRING,
    "row": _STRING,
    "move": _NULLABLE_STRING,
    "document": _STRING,
}
_WALK_STATE_PROPERTIES = {
    "kind": {**_STRING, "enum": [kind.value for kind in WalkKind]},
    "state_file": _STRING,
    "case": {**_STRING, "enum": [case.value for case in WalkCase]},
    # The end is any JSON value the file records, so the schema gives no type.
    "end": {
        "description": (
            "The end is the end as the file records it when the case is ended, and null otherwise."
        )
    },
    "reason": _NULLABLE_STRING,
    "steps": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": _STEP_PROPERTIES,
            "additionalProperties": False,
        },
    },
}
_WALK_STATES_OUTPUT_PROPERTIES = {
    "project": _STRING,
    "instance_root": _STRING,
    "walks": {"type": "array", "items": _closed_object(_WALK_STATE_PROPERTIES)},
    "latest_report": _closed_object(
        {
            "path": _STRING,
            "kind": {**_STRING, "enum": [kind.value for kind in ReportKind]},
            "written_at": _NULLABLE_STRING,
            "readable": {"type": "boolean"},
        },
        nullable=True,
    ),
    "next_moves": {
        "type": "array",
        "items": _closed_object(
            {
                "number": _NULLABLE_STRING,
                "move": _NULLABLE_STRING,
                "whose": _NULLABLE_STRING,
                "command": _NULLABLE_STRING,
                "after": _NULLABLE_STRING,
                "from": _NULLABLE_STRING,
            }
        ),
    },
}
_WALK_STATES_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": _WALK_STATES_OUTPUT_PROPERTIES,
    "required": list(_WALK_STATES_OUTPUT_PROPERTIES),
}

_READ_ONLY = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": False,
}

_STARTED = "started"
_REFUSED = "refused"
_NULLABLE_INTEGER = {"type": ["integer", "null"]}
_MOVE_OUTPUT_PROPERTIES = {
    "move": _STRING,
    "seat": _STRING,
    "instance_root": _STRING,
    "outcome": {**_STRING, "enum": [_STARTED, _REFUSED]},
    "exit_status": _NULLABLE_INTEGER,
    "signal": _NULLABLE_INTEGER,
    "launch_error": _NULLABLE_STRING,
    "stdout": _STRING,
    "stderr": _STRING,
}
_MOVE_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": _MOVE_OUTPUT_PROPERTIES,
    "required": list(_MOVE_OUTPUT_PROPERTIES),
}
# A move tool asks for a run to be started, so it is not read-only; a second call starts a second
# run, so it is not idempotent; and the run reaches files the server never sees, so it is
# open-world.
_MOVE_ASKING = {
    "readOnlyHint": False,
    "destructiveHint": True,
    "idempotentHint": False,
    "openWorldHint": True,
}

# The seven launcher tools. A preview starts nothing and writes nothing, and its program reads files
# the server never sees: so it is read-only and idempotent, and open-world as a move is.
_PREVIEW_READING = {
    "readOnlyHint": True,
    "destructiveHint": False,
    "idempotentHint": True,
    "openWorldHint": True,
}
STOP_LAUNCHER = "stop_launcher"
PREVIEW_LAUNCHER = "preview_launcher"
_STOPPED = "stopped"
_START_TOOL_PREFIX = "start_"
_LAUNCHER_INSTANCE_ROOT = "instance_root"
_LAUNCHER_PROJECT = "project"
_LAUNCHER_NAME = "launcher"
_LAUNCHER_OUTCOME_WORDS = {
    LauncherOperation.START: _STARTED,
    LauncherOperation.STOP: _STOPPED,
    LauncherOperation.PREVIEW: None,
}

_LAUNCHER_NOT_RUN = "No launcher was run."
_LAUNCHER_INSTANCE_ROOT_NOT_FOUND = (
    "instance_root is missing. "
    + _NO_ROOT_FOUND
    + "Give the absolute path of the instance root the launcher is to run in: "
    "the folder that holds system/projects/. " + _LAUNCHER_NOT_RUN
)
_LAUNCHER_UNDECLARED_ARGUMENT = (
    "'{name}' is not an input of this tool. Its inputs are {inputs}. " + _LAUNCHER_NOT_RUN
)
_START_INPUTS = "instance_root and project"
_STOP_PREVIEW_INPUTS = "instance_root, project and launcher"
_FIVE_NAMES = "walk, change, build-idea, product-docs or prd-and-finish-line"
_LAUNCHER_REFUSALS = {
    (_LAUNCHER_INSTANCE_ROOT, LauncherRefusalReason.HOLDS_A_NUL): (
        "instance_root holds a NUL character, which no working directory can hold. "
        + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_PROJECT, LauncherRefusalReason.MISSING): (
        "project is missing. "
        "Give the name of one folder directly under system/projects/ in the instance root. "
        + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_PROJECT, LauncherRefusalReason.NOT_A_STRING): (
        "project must be a string holding one folder name under system/projects/. "
        + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_PROJECT, LauncherRefusalReason.EMPTY): (
        "project is empty. "
        "Give the name of one folder directly under system/projects/ in the instance root. "
        + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_PROJECT, LauncherRefusalReason.IS_DOT): (
        "project '{project}' is not a project name. "
        "Give the name of one folder directly under system/projects/, not '.' or '..'. "
        + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_PROJECT, LauncherRefusalReason.HOLDS_A_SEPARATOR): (
        "project '{project}' holds a '/' or a '\\'. "
        "Give one folder name directly under system/projects/, not a path. " + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_PROJECT, LauncherRefusalReason.HOLDS_A_NUL): (
        "project holds a NUL character, which a launcher cannot be given. " + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_PROJECT, LauncherRefusalReason.LOOKS_LIKE_A_FLAG): (
        "project '{project}' begins with \"-\". "
        "A name given to a launcher may not, because the launcher could take it for one of its "
        "own options. Give the name of one folder directly under system/projects/. "
        + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_NAME, LauncherRefusalReason.MISSING): (
        "launcher is missing. Give the name of one of the five launchers: "
        + _FIVE_NAMES
        + ". "
        + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_NAME, LauncherRefusalReason.NOT_A_STRING): (
        "launcher must be a string naming one of the five launchers: "
        + _FIVE_NAMES
        + ". "
        + _LAUNCHER_NOT_RUN
    ),
    (_LAUNCHER_NAME, LauncherRefusalReason.NOT_A_LAUNCHER): (
        "launcher '{launcher}' is not one of the five launchers this tool runs: "
        + _FIVE_NAMES
        + ". "
        + _LAUNCHER_NOT_RUN
    ),
}

_LAUNCHER_INSTANCE_ROOT_DESCRIPTION = (
    "The absolute path of the instance root the launcher runs in: the folder that holds "
    "system/projects/. The launcher is run with this folder as its working directory, which is "
    "where it reads the instance root from. Leave it out and the launcher runs in the instance "
    "root at or above the server's working directory. When there is none, the call is refused and "
    "no launcher is run. A relative path, or one holding a NUL character, is refused."
)
_LAUNCHER_PROJECT_DESCRIPTION = (
    "The name of one project: a folder directly under system/projects/ in the instance root. It "
    "is given to the launcher as its first argument. "
    'A name that is empty, is "." or "..", holds a "/", a "\\" or a NUL character, or begins '
    'with "-" is refused before the launcher runs. '
    "A name the launcher does not find is refused by the launcher, and its refusal comes back in "
    "the result."
)
_LAUNCHER_NAME_DESCRIPTION = (
    "Which of the owner's five launchers to run: " + _FIVE_NAMES + ", each the name of its "
    "folder under launchers/. Any other name is refused before anything runs."
)

# What every call to a tool is refused for, up to the project's name.
_LAUNCHER_NAME_REFUSED_WHEN = (
    'is empty, is "." or "..", holds a "/", a "\\" or a NUL character, or begins with "-".'
)
_START_DESCRIPTION = (
    "Start the owner's {launcher} launcher, launchers/{launcher}/launcher.sh, for a project. "
    "{about} "
    "This tool runs the launcher once, as launchers/{launcher}/launcher.sh <project>, with the "
    "instance root given as its working directory and no other argument. "
    "It returns as soon as the launcher exits, without waiting for the {subject} or following it. "
    "The outcome is started when the launcher exits with status 0, and refused in every other "
    "case. "
    "The result carries the launcher's exit status, or the signal that ended it, or the reason it "
    "could not be run, with what it wrote to standard output and to standard error, each kept "
    "apart. "
    "Started means the launcher started its work, not that the work was done. "
    "A call is refused before the launcher runs, with a message naming the input, when an input "
    "is missing or is not one of this tool's, or when the project's name "
    + _LAUNCHER_NAME_REFUSED_WHEN
    + " The server writes no file in the journey. "
    "What the started {subject} writes there is the launcher's own work."
)
# For each launcher: what its start tool tells a session about it, and what it calls its run.
_START_ABOUT = {
    "walk": (
        "The walk carries a change unit through its whole life, from the picked seed's route and "
        "the station that names it to the seal that lands it on main, and on to the "
        "shukuba-refine run after it when the unit serves a station. "
        "When the project's card names a definition walk on its Definition: line, the launcher "
        "has that walk run before the change.",
        "walk",
    ),
    "change": (
        "The change walk carries the project's one active change unit through the change "
        "pipeline, from its change request to sealed on main, and starts each step as a run of "
        "its own.",
        "change walk",
    ),
    "build-idea": (
        'The launcher reads the "## Next moves" table of a refine report and runs its rows as a '
        "queue, in the order their After column sets. "
        "No unit key is passed, so the report is the one for the sealed unit the project's "
        "contexts/CONTEXT_PM.md names.",
        "build-idea queue",
    ),
    "product-docs": (
        "The product-docs walk goes through the documents of the product the project's card "
        "names, upstream first, from the PRD down to the NFDR. "
        "A document already on disk with no companion is passed without starting anything.",
        "product-docs walk",
    ),
    "prd-and-finish-line": (
        "The walk takes the project's PRD first, then its finish line, and stops there. "
        "The launcher shares one walk per project with the product-docs launcher, so a start is "
        "refused while a product-docs walk is live on the project.",
        "walk",
    ),
}
_STOP_DESCRIPTION = (
    "Stop what one of the owner's five launchers is running for a project. "
    "launcher names the launcher: " + _FIVE_NAMES + ". "
    "This tool runs that launcher once, as launchers/<launcher>/launcher.sh <project> --stop, "
    "with the instance root given as its working directory and no other argument. "
    "What a stop ends is the launcher's own to decide. "
    "The walk, change and product-docs launchers stop every run their walk has in flight, end the "
    "walk stopped and keep its state file. "
    "The walk launcher's stop also removes every pending-launch record the project has, so no "
    "walk waiting on a definition walk starts afterwards. "
    "It does not stop the definition walk itself, which the product-docs or prd-and-finish-line "
    "launcher's own stop ends. "
    "The build-idea launcher stops the queue's runs in flight and ends the queue, and its stop "
    "holds until a plain start clears it. "
    "The prd-and-finish-line launcher's stop ends the project's walk, whichever of it and the "
    "product-docs launcher started that walk. "
    "This tool returns as soon as the launcher exits. "
    "The outcome is stopped when the launcher exits with status 0, and refused in every other "
    "case. "
    "The result carries the launcher's exit status, or the signal that ended it, or the reason it "
    "could not be run, with what it wrote to standard output and to standard error, each kept "
    "apart. "
    "A call is refused before any launcher runs, with a message naming the input, when an input "
    "is missing or is not one of this tool's, when launcher is not one of the five, or when the "
    "project's name " + _LAUNCHER_NAME_REFUSED_WHEN + " "
    "The server writes no file in the journey. What the stop writes there is the launcher's own "
    "work."
)
_PREVIEW_DESCRIPTION = (
    "Return what one of the owner's five launchers prints for a project's dry run. "
    "A dry run starts nothing. "
    "launcher names the launcher: " + _FIVE_NAMES + ". "
    "This tool runs that launcher once, as launchers/<launcher>/launcher.sh <project> --dry-run, "
    "with the instance root given as its working directory and no other argument. "
    "The walk and change launchers print the change a start would carry and the step it would "
    "enter at, in a line such as walk: entry step=specs. "
    "The build-idea launcher prints each row a start would run, with its After and its command. "
    "Every launcher prints the engine command a start would run. "
    "The result carries the launcher's exit status, or the signal that ended it, or the reason it "
    "could not be run, with what it wrote to standard output and to standard error, each kept "
    "apart. "
    "Each stream comes back as the launcher wrote it, except that a byte that is not UTF-8 comes "
    "back as U+FFFD. "
    "The result has no outcome. "
    "A status other than 0 is the launcher's own answer that a start would be refused, and its "
    "reason is in what it wrote. "
    "A call is refused before any launcher runs, with a message naming the input, when an input "
    "is missing or is not one of this tool's, when launcher is not one of the five, or when the "
    "project's name " + _LAUNCHER_NAME_REFUSED_WHEN + " "
    "The server writes no file in the journey."
)


def journey_tools(reader: JourneyReader, *, default_root: Path | None) -> list[Tool]:
    """`read_journey`'s tool, reading through the given reader: one of the server's reading
    tools. A call that leaves out `instance_root` reads `default_root`."""

    def read_journey(arguments: dict) -> ToolResult:
        refusal = _inputs_refusal(arguments, default_root, _INSTANCE_ROOT_NOT_FOUND)
        if refusal is not None:
            return ToolResult.refusal(refusal)
        instance_root, project = _instance_root_of(arguments, default_root), arguments["project"]
        try:
            reading = reader.read(instance_root, project)
        except UnknownProjectError:
            return ToolResult.refusal(
                _NO_JOURNEY_FOLDER.format(project=project, instance_root=instance_root)
            )
        except (OSError, UnicodeDecodeError) as error:
            return ToolResult.refusal(
                _FILE_COULD_NOT_BE_READ.format(project=project, error=error)
            )
        return ToolResult.data(_structured(reading))

    return [
        Tool(
            name=READ_JOURNEY,
            description=_TOOL_DESCRIPTION,
            input_schema=_INPUT_SCHEMA,
            output_schema=_OUTPUT_SCHEMA,
            annotations=_READ_ONLY,
            handler=read_journey,
        )
    ]


def change_step_tools(reader: ChangeStepReader, *, default_root: Path | None) -> list[Tool]:
    """The `read_change_step` tool, reading through the given reader. A call that leaves out
    `instance_root` reads `default_root`."""

    def read_change_step(arguments: dict) -> ToolResult:
        refusal = _inputs_refusal(arguments, default_root, _CHANGE_STEP_INSTANCE_ROOT_NOT_FOUND)
        if refusal is not None:
            return ToolResult.refusal(refusal)
        reading = reader.read(_instance_root_of(arguments, default_root), arguments["project"])
        return ToolResult.data(_change_step_structured(reading))

    return [
        Tool(
            name=READ_CHANGE_STEP,
            description=_CHANGE_STEP_DESCRIPTION,
            input_schema=_CHANGE_STEP_INPUT_SCHEMA,
            output_schema=_CHANGE_STEP_OUTPUT_SCHEMA,
            annotations=_READ_ONLY,
            handler=read_change_step,
        )
    ]


def walk_states_tools(
    walk_states_reader: WalkStatesReader,
    refine_report_reader: RefineReportReader,
    *,
    default_root: Path | None,
) -> list[Tool]:
    """The `read_walk_states` tool, reading through the two readers it is handed. A call that
    leaves out `instance_root` reads `default_root`."""

    def read_walk_states(arguments: dict) -> ToolResult:
        refusal = _inputs_refusal(arguments, default_root, _WALK_STATES_INSTANCE_ROOT_NOT_FOUND)
        if refusal is not None:
            return ToolResult.refusal(refusal)
        instance_root = _instance_root_of(arguments, default_root)
        project = arguments["project"]
        reading = walk_states_reader.read(instance_root, project)
        report = refine_report_reader.latest(instance_root, project)
        return ToolResult.data(_walk_states_structured(reading, report))

    return [
        Tool(
            name=READ_WALK_STATES,
            description=_WALK_STATES_DESCRIPTION,
            input_schema=_WALK_STATES_INPUT_SCHEMA,
            output_schema=_WALK_STATES_OUTPUT_SCHEMA,
            annotations=_READ_ONLY,
            handler=read_walk_states,
        )
    ]


def move_tool_name(skill: str) -> str:
    """The name a move's tool is listed under: `ask_` and the skill with each `-` made `_`."""
    return "ask_" + skill.replace("-", "_")


def move_tools(
    moves: tuple[MoveDeclaration, ...], asker: MoveAsker, *, default_root: Path | None
) -> list[Tool]:
    """One move-asking tool for each declaration, in the order given, asking through `asker`.
    A call that leaves out `instance_root` runs the move in `default_root`."""
    return [_move_tool(move, asker, default_root) for move in moves]


def _move_tool(move: MoveDeclaration, asker: MoveAsker, default_root: Path | None) -> Tool:
    inputs = ["instance_root", *(argument.name for argument in move.arguments)]

    def ask_for_move(arguments: dict) -> ToolResult:
        undeclared = sorted(set(arguments) - set(inputs))
        if undeclared:
            return ToolResult.refusal(
                _MOVE_UNDECLARED_ARGUMENT.format(name=undeclared[0], inputs=", ".join(inputs))
            )
        root_refusal = _instance_root_refusal(
            arguments, default_root, _MOVE_INSTANCE_ROOT_NOT_FOUND
        )
        if root_refusal is not None:
            return ToolResult.refusal(root_refusal)
        values = {name: arguments[name] for name in inputs[1:] if name in arguments}
        instance_root = arguments.get("instance_root", default_root)
        outcome = asker.ask(move, Path(instance_root), values)
        if isinstance(outcome, MoveRefused):
            return ToolResult.refusal(_move_refusal(move, outcome, arguments))
        return ToolResult.data(_move_structured(move, str(instance_root), outcome))

    return Tool(
        name=move_tool_name(move.skill),
        description=_MOVE_DESCRIPTIONS[move.skill],
        input_schema=_move_input_schema(move),
        output_schema=_MOVE_OUTPUT_SCHEMA,
        annotations=_MOVE_ASKING,
        handler=ask_for_move,
    )


def _move_input_schema(move: MoveDeclaration) -> dict:
    properties = {"instance_root": {**_STRING, "description": _MOVE_INSTANCE_ROOT_DESCRIPTION}}
    for argument in move.arguments:
        description = _MOVE_INPUT_DESCRIPTIONS.get(
            argument.name,
            _MOVE_INPUT_DESCRIPTION_FALLBACK.format(name=argument.name, skill=move.skill),
        )
        properties[argument.name] = {**_STRING, "description": description}
    return {
        "type": "object",
        "properties": properties,
        "required": [argument.name for argument in move.arguments if argument.required],
        "additionalProperties": False,
    }


def _move_refusal(move: MoveDeclaration, refused: MoveRefused, arguments: dict) -> str:
    return _MOVE_REFUSALS[refused.reason].format(
        argument=refused.argument,
        skill=move.skill,
        value=arguments.get(refused.argument),
    )


def _move_structured(move: MoveDeclaration, instance_root: str, ending: LauncherEnding) -> dict:
    return {
        "move": move.skill,
        "seat": move.seat,
        "instance_root": instance_root,
        "outcome": _STARTED if ending.started else _REFUSED,
        "exit_status": ending.exit_status,
        "signal": ending.signal,
        "launch_error": ending.launch_error,
        "stdout": ending.stdout,
        "stderr": ending.stderr,
    }


def start_tool_name(launcher: str) -> str:
    """The name a launcher's start tool is listed under: `start_` and the launcher with each `-`
    made `_`."""
    return _START_TOOL_PREFIX + launcher.replace("-", "_")


def launcher_tools(
    launchers: tuple[str, ...], runner: LauncherRunner, *, default_root: Path | None
) -> list[Tool]:
    """The launcher tools for the launchers given, in order: each one's start tool, then
    `stop_launcher`, then `preview_launcher`. No launcher gives no tool. A call that leaves out
    `instance_root` runs in `default_root`."""
    if not launchers:
        return []
    return [
        *(_start_tool(launcher, launchers, runner, default_root) for launcher in launchers),
        _stop_or_preview_tool(
            STOP_LAUNCHER, LauncherOperation.STOP, launchers, runner, default_root
        ),
        _stop_or_preview_tool(
            PREVIEW_LAUNCHER, LauncherOperation.PREVIEW, launchers, runner, default_root
        ),
    ]


def _start_tool(
    launcher: str, launchers: tuple[str, ...], runner: LauncherRunner, default_root: Path | None
) -> Tool:
    about, subject = _START_ABOUT[launcher]
    return _launcher_tool(
        name=start_tool_name(launcher),
        description=_START_DESCRIPTION.format(launcher=launcher, about=about, subject=subject),
        operation=LauncherOperation.START,
        launchers=launchers,
        own_launcher=launcher,
        runner=runner,
        default_root=default_root,
    )


def _stop_or_preview_tool(
    name: str,
    operation: LauncherOperation,
    launchers: tuple[str, ...],
    runner: LauncherRunner,
    default_root: Path | None,
) -> Tool:
    description = _STOP_DESCRIPTION if operation is LauncherOperation.STOP else _PREVIEW_DESCRIPTION
    return _launcher_tool(
        name=name,
        description=description,
        operation=operation,
        launchers=launchers,
        own_launcher=None,
        runner=runner,
        default_root=default_root,
    )


def _launcher_tool(
    *,
    name: str,
    description: str,
    operation: LauncherOperation,
    launchers: tuple[str, ...],
    own_launcher: str | None,
    runner: LauncherRunner,
    default_root: Path | None,
) -> Tool:
    """One launcher tool. A start tool fixes its own launcher; stop and preview take the call's."""
    takes_launcher = own_launcher is None
    inputs = [_LAUNCHER_INSTANCE_ROOT, _LAUNCHER_PROJECT]
    if takes_launcher:
        inputs.append(_LAUNCHER_NAME)
    inputs_text = _STOP_PREVIEW_INPUTS if takes_launcher else _START_INPUTS

    def run_launcher(arguments: dict) -> ToolResult:
        undeclared = sorted(set(arguments) - set(inputs))
        if undeclared:
            return ToolResult.refusal(
                _LAUNCHER_UNDECLARED_ARGUMENT.format(name=undeclared[0], inputs=inputs_text)
            )
        root_refusal = _instance_root_refusal(
            arguments, default_root, _LAUNCHER_INSTANCE_ROOT_NOT_FOUND
        )
        if root_refusal is not None:
            return ToolResult.refusal(root_refusal)
        values = {key: arguments[key] for key in inputs[1:] if key in arguments}
        if own_launcher is not None:
            values[_LAUNCHER_NAME] = own_launcher
        instance_root = _instance_root_of(arguments, default_root)
        outcome = runner.run(operation, instance_root, values)
        if isinstance(outcome, LauncherRefused):
            return ToolResult.refusal(_launcher_refusal(outcome, arguments))
        # A runner refuses a call with no launcher, so a passing call always has one.
        launcher = values.get(_LAUNCHER_NAME, "")
        return ToolResult.data(
            _launcher_structured(operation, launcher, str(instance_root), outcome)
        )

    return Tool(
        name=name,
        description=description,
        input_schema=_launcher_input_schema(takes_launcher, launchers),
        output_schema=_launcher_output_schema(operation),
        annotations=_PREVIEW_READING if operation is LauncherOperation.PREVIEW else _MOVE_ASKING,
        handler=run_launcher,
    )


def _launcher_input_schema(takes_launcher: bool, launchers: tuple[str, ...]) -> dict:
    properties = {
        _LAUNCHER_INSTANCE_ROOT: {**_STRING, "description": _LAUNCHER_INSTANCE_ROOT_DESCRIPTION},
        _LAUNCHER_PROJECT: {**_STRING, "description": _LAUNCHER_PROJECT_DESCRIPTION},
    }
    required = [_LAUNCHER_PROJECT]
    if takes_launcher:
        properties[_LAUNCHER_NAME] = {
            **_STRING,
            "enum": list(launchers),
            "description": _LAUNCHER_NAME_DESCRIPTION,
        }
        required.append(_LAUNCHER_NAME)
    return {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }


def _launcher_output_schema(operation: LauncherOperation) -> dict:
    outcome_word = _LAUNCHER_OUTCOME_WORDS[operation]
    properties = {_LAUNCHER_NAME: _STRING, _LAUNCHER_INSTANCE_ROOT: _STRING}
    if outcome_word is not None:
        properties["outcome"] = {**_STRING, "enum": [outcome_word, _REFUSED]}
    properties |= {
        "exit_status": _NULLABLE_INTEGER,
        "signal": _NULLABLE_INTEGER,
        "launch_error": _NULLABLE_STRING,
        "stdout": _STRING,
        "stderr": _STRING,
    }
    return {"type": "object", "properties": properties, "required": list(properties)}


def _launcher_refusal(refused: LauncherRefused, arguments: dict) -> str:
    return _LAUNCHER_REFUSALS[(refused.input, refused.reason)].format(
        project=arguments.get(_LAUNCHER_PROJECT), launcher=arguments.get(_LAUNCHER_NAME)
    )


def _launcher_structured(
    operation: LauncherOperation, launcher: str, instance_root: str, ending: LauncherEnding
) -> dict:
    structured = {_LAUNCHER_NAME: launcher, _LAUNCHER_INSTANCE_ROOT: instance_root}
    outcome_word = _LAUNCHER_OUTCOME_WORDS[operation]
    if outcome_word is not None:
        structured["outcome"] = outcome_word if ending.started else _REFUSED
    return structured | {
        "exit_status": ending.exit_status,
        "signal": ending.signal,
        "launch_error": ending.launch_error,
        "stdout": ending.stdout,
        "stderr": ending.stderr,
    }


def _inputs_refusal(arguments: dict, default_root: Path | None, not_found: str) -> str | None:
    """The refusal for a call's arguments, or None when they pass: undeclared, root, project."""
    undeclared = sorted(set(arguments) - set(_INPUT_SCHEMA["properties"]))
    if undeclared:
        return _UNDECLARED_ARGUMENT.format(name=undeclared[0])
    return _instance_root_refusal(arguments, default_root, not_found) or _project_refusal(
        arguments
    )


def _instance_root_of(arguments: dict, default_root: Path | None) -> Path:
    """The root a passed call names, or the default when the call leaves the key out."""
    return Path(arguments["instance_root"]) if "instance_root" in arguments else default_root


def _instance_root_refusal(
    arguments: dict, default_root: Path | None, not_found: str
) -> str | None:
    """The refusal for a call's root. Only a call with no `instance_root` key takes the default;
    a key holding anything else is judged as given."""
    if "instance_root" not in arguments:
        return not_found if default_root is None else None
    instance_root = arguments["instance_root"]
    if not isinstance(instance_root, str):
        return _INSTANCE_ROOT_NOT_A_STRING
    if not Path(instance_root).is_absolute():
        return _INSTANCE_ROOT_RELATIVE.format(instance_root=instance_root)
    return None


def _project_refusal(arguments: dict) -> str | None:
    if "project" not in arguments:
        return _PROJECT_MISSING
    project = arguments["project"]
    if not isinstance(project, str):
        return _PROJECT_NOT_A_STRING
    if project == "":
        return _PROJECT_EMPTY
    if project in (".", ".."):
        return _PROJECT_IS_DOT.format(project=project)
    if "/" in project or "\\" in project:
        return _PROJECT_HOLDS_A_SEPARATOR.format(project=project)
    return None


def _structured(reading: JourneyReading) -> dict:
    return {
        "project": reading.project,
        "instance_root": str(reading.instance_root),
        "journey": str(reading.journey),
        "seed_picked": reading.seed_path is not None,
        "seed_path": None if reading.seed_path is None else str(reading.seed_path),
        "stations": [
            {"name": station.name, "ticked": station.ticked, "path": str(station.path)}
            for station in reading.stations
        ],
        "trail": [{"name": entry.name, "path": str(entry.path)} for entry in reading.trail],
        "open_stations": [
            {
                "name": station.name,
                "path": str(station.path),
                "reached_when": station.reached_when,
            }
            for station in reading.open_stations
        ],
    }


def _change_step_structured(reading: ChangeStepReading) -> dict:
    return {
        "project": reading.project,
        "instance_root": str(reading.instance_root),
        "state_file": str(reading.state_file),
        "status": reading.status.value,
        "change": reading.change,
        "steps": [{"step": pending.step, "run": pending.run} for pending in reading.steps],
    }


def _walk_states_structured(reading: WalkStatesReading, report: RefineReport | None) -> dict:
    return {
        "project": reading.project,
        "instance_root": str(reading.instance_root),
        "walks": [_walk_state_structured(walk) for walk in reading.walks],
        "latest_report": None if report is None else _report_structured(report),
        "next_moves": [] if report is None else list(map(_next_move_structured, report.next_moves)),
    }


def _walk_state_structured(walk: WalkState) -> dict:
    return {
        "kind": walk.kind.value,
        "state_file": str(walk.state_file),
        "case": walk.case.value,
        "end": walk.end,
        "reason": walk.reason,
        "steps": [_step_structured(step) for step in walk.steps],
    }


def _step_structured(step: Step) -> dict:
    """A step laid out by its kind: a walk's `{step, run}`, a queue row's, a document's."""
    if isinstance(step, QueueRowStep):
        return {"row": step.row, "move": step.move}
    if isinstance(step, DocumentStep):
        return {"document": step.document}
    return {"step": step.step, "run": step.run}


def _report_structured(report: RefineReport) -> dict:
    written_at = report.written_at
    return {
        "path": str(report.path),
        "kind": report.kind.value,
        "written_at": None if written_at is None else _iso_8601_utc(written_at),
        "readable": report.readable,
    }


def _iso_8601_utc(seconds: int) -> str:
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _next_move_structured(move: NextMove) -> dict:
    return {
        "number": move.number,
        "move": move.move,
        "whose": move.whose,
        "command": move.command,
        "after": move.after,
        "from": move.source,
    }


def server_tools(
    *,
    journey_reader: JourneyReader,
    change_step_reader: ChangeStepReader,
    walk_states_reader: WalkStatesReader,
    refine_report_reader: RefineReportReader,
    moves: tuple[MoveDeclaration, ...],
    move_asker: MoveAsker,
    launchers: tuple[str, ...],
    launcher_runner: LauncherRunner,
    default_root: Path | None,
) -> list[Tool]:
    """The server's tool list, in listing order: `read_journey`, then `read_change_step`, then
    `read_walk_states`, then one move tool for each declaration, asking through `move_asker`, then
    the launcher tools for the `launchers` given, running through `launcher_runner`. A call that
    leaves out `instance_root` answers for `default_root`."""
    return [
        *journey_tools(journey_reader, default_root=default_root),
        *change_step_tools(change_step_reader, default_root=default_root),
        *walk_states_tools(walk_states_reader, refine_report_reader, default_root=default_root),
        *move_tools(moves, move_asker, default_root=default_root),
        *launcher_tools(launchers, launcher_runner, default_root=default_root),
    ]


def default_launcher(server_file: Path) -> Path:
    """The skill launcher in the `core/` folder that holds the server file, as an absolute path
    that is never canonicalized, so a `core/` reached through a link names the same launcher."""
    return server_file.parents[4].joinpath(*_LAUNCHER_PARTS).absolute()


def default_launchers_folder(server_file: Path) -> Path:
    """The folder of the owner's five launchers in the `core/` folder that holds the server file,
    as an absolute path that is never canonicalized, as `default_launcher` is."""
    return (server_file.parents[4] / _LAUNCHERS_FOLDER).absolute()


def build_server(
    *,
    incoming: TextIO,
    outgoing: TextIO,
    diagnostics: TextIO,
    launcher: Path,
    launchers_folder: Path,
    skills_root: Path,
    working_directory: Path | None,
    role: str | None,
    environment: Mapping[str, str],
) -> StdioServer:
    """The composition root: the only place the ports, the readers, the asker, the launcher runner
    and the server are built. A move left out is written to `diagnostics`, one line each. The
    instance root a call that leaves `instance_root` out answers for is found once, here, from
    `working_directory`; `None` there, a working directory that could not be read, gives no
    default. The launcher runner finds the five launchers under `launchers_folder`.

    The listing is decided here, once: a seat stamp in `environment` lists no tool; a `role` of
    pm, principal-pm or scrum-master lists the reading tools and that seat's moves; any other
    role, the reading tools only; no role, every tool. A call to a tool left unlisted is answered
    by the protocol module as a call to an unknown tool."""
    declared = declared_moves(DiskLauncherDeclarations(skills_root), MOVES)
    default_root = (
        None
        if working_directory is None
        else nearest_instance_root(working_directory, DiskInstanceRootMarks())
    )
    for left_out in declared.left_out:
        diagnostics.write(_left_out_line(left_out) + "\n")
    stamped = seat.verdict([], environment)[0] != seat.NOT_STAMPED
    tools = (
        []
        if stamped
        else server_tools(
            journey_reader=JourneyReader(DiskJourneyFiles()),
            change_step_reader=ChangeStepReader(DiskChangeStateFiles()),
            walk_states_reader=WalkStatesReader(DiskChangeStateFiles()),
            refine_report_reader=RefineReportReader(
                DiskJourneyFiles(), SubprocessLauncherProcess()
            ),
            moves=_moves_listed_for(role, declared.moves),
            move_asker=MoveAsker(SubprocessLauncherProcess(), launcher),
            launchers=_launchers_listed_for(role),
            launcher_runner=LauncherRunner(SubprocessLauncherProcess(), launchers_folder),
            default_root=default_root,
        )
    )
    return StdioServer(
        incoming=incoming,
        outgoing=outgoing,
        diagnostics=diagnostics,
        tools=tools,
        server_name=SERVER_NAME,
        server_version=__version__,
        instructions=_INSTRUCTIONS,
        skills=None if stamped else _skill_catalogue(role, skills_root, diagnostics),
    )


def _skill_catalogue(
    role: str | None, skills_root: Path, diagnostics: TextIO
) -> SkillCatalogue | None:
    """The catalogue of the skills this start serves, or None when it serves none, so a start
    that serves no skill declares no skills extension. A skill left out is written to
    `diagnostics`, one line each."""
    files = DiskSkillFiles()

    def report(line: str) -> None:
        diagnostics.write(f"kensaiapp: {line}.\n")

    skills = served_skills(role, skills_root, files, served_names=SERVED_NAMES)
    catalogue = SkillCatalogue(files, skills, report)
    for left_out in catalogue.left_out:
        diagnostics.write(
            f"kensaiapp: the skill {left_out.skill.served_name} is not served:"
            f" {left_out.reason}.\n"
        )
    return catalogue if catalogue.entries() else None


# The roles whose skills the server serves, each read from its skill group,
# skills/<role>/.claude/skills/, and the name each skill is served under where it differs from its
# folder's. Roles join this table one group at a time, as each group moves to the server.
SERVED_ROLES = ("tech-lead",)
SERVED_NAMES: dict[str, str] = {}


def served_skills(
    role: str | None,
    skills_root: Path,
    files: SkillFiles,
    *,
    served_names: Mapping[str, str],
) -> tuple[ServedSkill, ...]:
    """The skills a start serves: its role's group when the role is in `SERVED_ROLES`, none for
    any other role, and every served role's group when it has no role. A folder of a group is a
    skill when it holds a SKILL.md, served under the name `served_names` gives its folder, else
    under the folder's own."""
    roles = SERVED_ROLES if role is None else tuple(r for r in SERVED_ROLES if r == role)
    found = []
    for served_role in roles:
        group = skills_root / "skills" / served_role / ".claude" / "skills"
        folders = sorted(
            {
                path.parts[0]
                for path in files.files_under(group)
                if len(path.parts) == 2 and path.name == "SKILL.md"
            }
        )
        found.extend(
            ServedSkill(served_name=served_names.get(folder, folder), folder=group / folder)
            for folder in folders
        )
    return tuple(found)


def _moves_listed_for(
    role: str | None, moves: tuple[MoveDeclaration, ...]
) -> tuple[MoveDeclaration, ...]:
    """Every declared move when there is no role, else those the role's seat owns, in the order
    given; a role that owns no move gets none."""
    if role is None:
        return moves
    return tuple(move for move in moves if move.seat == role)


def _launchers_listed_for(role: str | None) -> tuple[str, ...]:
    """The owner's five launchers when there is no role, else none: only a start with no role
    lists the launcher tools."""
    return LAUNCHERS if role is None else ()


def _left_out_line(left_out: LeftOutMove) -> str:
    owner = next(move.seat for move in MOVES if move.skill == left_out.skill)
    template = _LEFT_OUT_LINES[left_out.reason]
    if left_out.reason is LeftOutReason.ANOTHER_AGENT and left_out.detail == "":
        template = _LEFT_OUT_NO_AGENT
    return template.format(
        skill=left_out.skill,
        detail=left_out.detail,
        seat=owner,
        tool=move_tool_name(left_out.skill),
    )


def main(argv: list[str] | None = None) -> int:
    """The composition root: serve the process's standard input to its standard output until it
    closes, through `run`, with the process's environment."""
    return run(
        argv,
        incoming=sys.stdin,
        outgoing=sys.stdout,
        diagnostics=sys.stderr,
        environment=os.environ,
    )


def run(
    argv: list[str] | None,
    *,
    incoming: TextIO,
    outgoing: TextIO,
    diagnostics: TextIO,
    environment: Mapping[str, str],
) -> int:
    """Serve `incoming` to `outgoing` until it closes. The server takes three options,
    `--launcher`, the program to run in the skill launcher's place, `--launchers-folder`, the
    folder to find the owner's five launchers in, and `--role`, the seat whose tools it lists.
    The environment it is handed is handed to `build_server` with them."""
    parser = argparse.ArgumentParser(prog=SERVER_NAME)
    parser.add_argument("--launcher", type=Path, help=_LAUNCHER_OPTION_HELP)
    parser.add_argument("--launchers-folder", type=Path, help=_LAUNCHERS_FOLDER_OPTION_HELP)
    parser.add_argument("--role", help=_ROLE_OPTION_HELP)
    options = parser.parse_args(argv)
    server_file = Path(__file__).absolute()
    launcher = default_launcher(server_file) if options.launcher is None else options.launcher
    launchers_folder = (
        default_launchers_folder(server_file)
        if options.launchers_folder is None
        else options.launchers_folder
    )
    # The MCP stdio transport is UTF-8 whatever the locale says. A byte that is not UTF-8 becomes
    # U+FFFD, so its line is answered as not JSON instead of ending the server.
    incoming.reconfigure(encoding="utf-8", errors="replace")
    build_server(
        incoming=incoming,
        outgoing=outgoing,
        diagnostics=diagnostics,
        launcher=launcher.absolute(),
        launchers_folder=launchers_folder.absolute(),
        skills_root=server_file.parents[5],
        working_directory=_working_directory(),
        role=options.role,
        environment=environment,
    ).serve()
    return 0


def _working_directory() -> Path | None:
    """The folder the process runs in, as the kernel reports it, or None when it cannot be read."""
    try:
        return Path.cwd()
    except OSError:
        return None
