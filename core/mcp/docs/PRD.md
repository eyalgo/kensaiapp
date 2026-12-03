# PRD — mcp (the kensaiapp server)

**Status:** Settled
**Owner:** CPO
**Version:** 7 — the change chain's plan step is now the one launched run served skills by the server, on Claude Code and Codex, and a failed fetch starts no run.

> The PRD is the product source of truth: the product-facing **what and why**, read cold
> by the CTO, the CDO, Principal PM, and Principal Architect. It is updated in place with
> versioning (bump the line above on each material change). Keep the **how** — architecture,
> system requirements, delivery sequencing — out; that belongs to the roles downstream.

---

## Blurb

The kensaiapp server is the local MCP server a coding-agent session starts to see where a
kensaiapp project's journey stands, ask for journey moves and launchers to be started, and get
each role's skills — one stable registration, shipped with core to every instance.

## Purpose

The kensaiapp server is what a session talks to instead of kensaiapp's files: it reads where a
project's journey stands, asks for journey moves to be started under the seat that owns them,
starts, stops and previews the owner's launchers, and serves each role its skills. It is worth
standing up as a product now because it has grown into one — it reads, starts and serves for
every seat — while it still has no folder, suite or record of its own, and every move of its code
so far has broken every clone's registration of it.

## Problem Statement

- **For the people and runs that use it.** Without the server, a session reads journey files and
  logs by hand, starts moves and launchers by hand, and reaches each role's skills through
  directories added to the session. That is every session that asks where a project stands, and
  every run of a seat that needs its skills.
- **For the server itself.** It has no project: its work sits on the `tools` journey beside
  everything else under `core/tools/`, its tests run only inside the tools suite, and its code
  sits inside the `kensai` package's layers under `core/tools/kensai/`. Each time that code moved,
  every clone's registration broke until it was removed and added again — twice in two days.

## Why This

- **Instead of the server:** reading journey files and walk state by hand, running launchers and
  skill launches from a shell, and adding each role's skill directory to a session. The server
  answers the same questions as data, starts the same runs under the right seat, and serves skills
  without any directory added.
- **Instead of a folder of its own:** leaving it inside `core/tools/`. That keeps it working, but
  leaves its tests, its changelog and its layer check carried by another product's, and leaves its
  start path tied to `core/tools/`' internal layout — the thing that broke registrations.
- **Instead of a separate repository:** that is the full ambition (Scope (In), below), and the
  owner chose not to take it now: the server stays in core so it ships with core to every
  satellite without a second thing to install.

## Target Users

- **The owner**, in an interactive coding-agent session, asking where a project stands, what is
  running, what waits on them and what comes next, and starting or stopping a launcher.
- **The seats' agents and the change chain's runs**, which take every role's skills from the
  server, whichever of Claude Code and Codex the run is on. A run launched under a seat is listed
  none of the server's tools: it does not read the journey, ask for a move or start a launcher
  through the server. *(changed — the input had these runs take their tools from the server too;
  verified: `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py` module header, the tools — under a
  seat stamp the server lists no tool; owner-confirmed: `trail/prd/cycle-3.md` § 2.1)*
- **Every satellite instance**, which gets the server with core and registers it in its own clone.

## Goals

- A session answers journey questions and starts journey moves and launchers through the server,
  never by reading or running kensaiapp's files itself.
- Every role's run gets its skills from the server alone — no skill directory added to a session —
  on Claude Code and on Codex alike. *(confirmed by the stand-in, not the owner:
  `trail/prd/cycle-2.md` § 2.1)*
- The server is a product of its own inside core: its own folder beside `core/tools/` and
  `core/launchers/`, its own tests, test command, suite, changelog and place in the structure map,
  and its layers held by the same layer check that holds `kensai`'s.
- A clone registers the server once, and a later move of code inside its folder breaks no
  registration.
- Running it costs nothing beyond the session that starts it: it is a local process with no
  service, account or fee behind it, and it has no revenue story because it is part of
  kensaiapp's own machinery. *(verified: `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py`
  module header — a session starts it as its own process over stdio)*

## Success Metrics

The bars below are read when the project's finish line is reached, and each holds at every change
after it. Holding after the finish line is what gives them weight, so each says how it is seen at
a later change. *(confirmed by the stand-in, not the owner: `trail/prd/cycle-2.md` § 2.2)*

- **Its own suite is green.** Observable: the project's test command run from the instance root,
  on every change. Bar: it collects the server's tests and every one passes.
- **Its layers hold by check, not habit.** Observable: the instance's layer test, on every change.
  Bar: it checks `kensai_mcp`'s four layers — domain, ports, adapters, entrypoints — as it checks
  `kensai`'s, and passes.
- **Registration survives a clone.** Observable: a fresh session in this instance and in each
  satellite after it takes the release that carries the server's new home, and after each release
  since. Bar: the session lists the server's tools and skills with no path changed by hand.
- **Skills come only from the server.** Observable: what a role's run is given, after each
  release. Bar: every role's run, on Claude Code and on Codex, gets its skills from the server, and
  no run adds a skill directory to get them.
- **Nothing of it is left behind.** Observable: a check that runs on every change and fails when
  `core/tools/kensai/` holds any module, test or entry point of the server. Bar: it passes.
  *(from the input: the finish-line answer the owner accepted at setup, "with nothing of it left
  under core/tools/kensai/", `system/projects/mcp/trail/finish_line/cycle-1.md` § 1.1; the every-change
  check confirmed by the stand-in, not the owner: `trail/prd/cycle-2.md` § 2.2)*
  A file of the server, for this bar, is one that still carries a sign of being the server's: it
  sits in one of the folders the server used to live in, bears the old name of the server's port
  or adapter file, shares its name with a file of the server under `core/mcp/`, or imports
  `kensai_mcp`. A file under `core/tools/kensai/` that carries none of these is outside the bar,
  however it got there. The signs miss one case: a module under `core/tools/kensai/` that the
  server's own package imports is code the server runs from there, though it carries no sign. That
  case does not occur today, because the server's package imports nothing of `kensai`.
  *(added — not in the input; confirmed by the stand-in, not the owner: `trail/prd/cycle-5.md`
  § 4.1; the signs verified: `core/tools/kensai/domain/server_marks.py`, the marks it judges)*

## Key Use Cases

1. **Read a project's state.** The owner asks "where does `tools` stand?"; the session reads the
   project's journey, the steps its change walk waits on, and where each of its walks stands, as
   data, and answers.
2. **Ask for a journey move.** The owner asks for a station to be retired; the session asks the
   server, which starts that move as a run of its own under the seat that owns it and returns once
   it has started.
3. **Start, stop or preview a launcher.** The owner asks for a project's walk to start, or to see
   what a launcher would do; the session starts it, stops it, or returns its dry run.
4. **Get a role's skills.** A seat's run lists and loads its role's skills from the server, with
   no skill directory added to the session.
5. **Register once.** A clone adds the server once, through one fixed start point in the server's
   folder; a later move of code inside that folder leaves the registration working.

## Core Features

- **Reading.** A project's journey; the steps its change walk is waiting on; where each of its
  walks stands, with the next moves of its latest refine report. Each reading is what the files
  hold when the call is made. *(verified: `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py`
  module header)*
- **Asking for journey moves.** One tool per move on the server's move list; each starts the move
  as its own run, under the agent of the seat that owns it, and returns when the start is
  answered.
- **The owner's launchers.** Start each of the owner's launchers for a project with the project
  alone, as the owner runs it by hand; stop one; preview one's dry run.
- **Serving skills.** Lists, gets and reads the skills of each role it serves, over the Model
  Context Protocol's skills extension, under the name it was added by (for example
  `kensaiapp:development-plan`). Today it serves the tech lead's alone
  *(verified: `server.py`, `SERVED_ROLES`)*, and a start under a seat stamp is served none
  *(verified: `server.py` module header — a start under a seat stamp serves no skill)*. One launched
  run gets skills from the server today: the change chain's plan step. On Claude Code, a Claude Code
  run aimed at another endpoint included, and on Codex, kensaiapp fetches the Tech Lead's two
  skills, `development-plan` and `ad-hoc-plan`, from the server for that run, under the Tech Lead's
  role and with no seat stamp, checks every file, and hands the run that copy. On Gemini the plan
  step is launched as before, with no skill from the server, and every other launched run is still
  served none. *(added — not in the input; confirmed by the stand-in, not the owner:
  `trail/prd/cycle-6.md` § 4.1; verified: `core/tools/agent_run.py` module header, and
  `core/launchers/skill/launcher.sh` § THE PLAN STEP'S SERVED SKILLS)* The product serves every
  role's, a launched run included, on Claude Code and Codex alike.
- **Tools by seat.** Which tools a start lists follows who it runs for. The owner's start, given
  no seat, lists every reading tool, every move and every launcher. A start for the PM, the
  Principal PM or the Scrum Master lists the reading tools and the moves that seat owns; a start
  for any other seat lists the reading tools alone. No start but the owner's lists a launcher, and
  a run launched under a seat lists no tool at all. *(verified: `server.py` module header, the
  tools; owner-confirmed: `trail/prd/cycle-3.md` § 2.1)*
- **A home of its own.** The server lives in `core/mcp/` as the layered package `kensai_mcp` —
  `domain`, `ports`, `adapters` and `entrypoints` — with its tests filed by test layer, unit,
  integration and end-to-end, apart from its modules; its own test command, and a quick command
  that runs the unit layer alone; its own suite, changelog and section in the structure map, and
  its layers in the layer test.
- **One fixed start point.** Registrations name one start point in `core/mcp/` that does not move
  when code inside the folder does.

## UX Notes

The server has no screen: its experience is what a session's agent can list, call and read, and
what the owner sees the session say. The states below are drawn from the server as it runs
today. *(added — not in the input; confirmed by the stand-in, not the owner:
`trail/prd/cycle-2.md` § 2.3)*

- **First run.** In a clone, the owner adds the server once by its fixed start point and opens a
  session. A session started with no seat — the owner's — lists the server's tools and every
  served role's skills; a session started for one seat gets that seat's skills. Nothing else is
  set up. *(verified: `server.py` module header, skills)*
- **Effortless:** asking "where does this project stand" or "start the walk" in plain words, and
  getting an answer read from the journey as it stands now, not from memory.
- **A started move or launcher.** The answer says the work has *started*, never that it is done;
  the server does not follow it.
- **Empty.** A project with nothing open reads as nothing open — an empty journey is an answer, not
  an error. Empty stops at two edges. A project with no journey folder at all is refused, not read
  as empty. And "no seed picked" means none or more than one: a seedbed holding two seeds reads the
  same as one holding none, so "nothing picked" is not always "nothing there". *(verified:
  `core/mcp/kensai_mcp/domain/journey/journey_reading.py` module header, and its test of an empty
  journey folder, `core/mcp/tests/unit/test_journey_reading.py`)*
- **Refused.** A call that names no project, an unknown project, or no instance root it can find
  is refused with a line that names what was missing. *(verified: `server.py`, the input
  refusals)*
- **Degraded.** A skill whose listing cannot be read truly is left out, with a line saying so; the
  rest are still served. A start for a seat the server serves no skills to, and a start under a
  seat stamp, is served no skill, and its session sees no skills from the server. *(verified:
  `server.py` module header)* Of the runs kensaiapp launches, only the change chain's plan step gets
  skills from the server, on Claude Code and Codex; on Gemini it is launched as before, and every
  other launched run is served none. When the plan step's fetch fails, no plan-step run starts, and
  one line names the skill and what failed; the run is never started on the old copies instead.
  *(added — not in the input; confirmed by the stand-in, not the owner: `trail/prd/cycle-6.md`
  § 4.1; verified: `core/tools/agent_run.py` module header — a fetch that fails starts nothing)*
- **Failure.** When a registration points at a path that no longer holds the server, the server
  does not start and the session has none of its tools — the failure the fixed start point exists
  to prevent.

## Scope (In)

- Reading a project's journey, change-walk steps and walk states as data.
- Asking for every journey move on the server's list, under the seat that owns it.
- Starting, stopping and previewing the owner's launchers.
- Serving every role's skills from the server.
- The server in `core/mcp/` as `kensai_mcp`, in its four layers, with nothing of it left under
  `core/tools/kensai/`, and its own tests, test command, suite, changelog and structure-map
  section.
- One fixed start point every clone registers.
- Shipping with core, so every satellite has it.

**The full ambition** is a server apart from core altogether — its own repository, released on its
own. This version stops at a folder of its own inside core: a real separation from `core/tools/`,
without a second thing for each instance to install.

## Out of Scope

- **Writing journey files.** The server writes no file in any journey folder; what a run or
  launcher it started writes is that run's own work.
- **Following what it started.** It does not wait for, read or follow a run or launcher it
  started.
- **A separate repository.** It does not leave core.
- **Deciding what runs next.** The programs under `core/tools/` and the seats decide; the server
  reads and starts.

## Assumptions

- Coding-agent sessions keep speaking the Model Context Protocol over stdio, and the sessions that
  take skills from a server keep asking for them through its skills extension.
- A single registration per clone is acceptable to the owner and to each satellite: adding the
  server is a step each clone takes once.

## Dependencies / Integrations (Conceptual)

- **The Model Context Protocol over stdio**, with its skills extension, as the coding-agent
  session speaks it. The sessions the server is used from are Claude Code and Codex; Claude Code
  asks a server for skills only when the server answers that extension's discovery request, which
  this one does. Both are served alike: skills reach a role's run through the server whichever of
  the two it runs on. *(changed — the input named Claude Code alone; verified:
  `core/tools/CHANGELOG.md`, the server's re-registration entries, which give a remove line for
  each; skills discovery: `server.py` module header; both served alike confirmed by the stand-in,
  not the owner: `trail/prd/cycle-2.md` § 2.1)*
- **The owner's launchers** under `core/launchers/`, and the skill launcher that starts a move's
  run.
- **The instance's journey files and walk state files**, which it reads.

## Data & Privacy

- The server handles no personal data. It reads the instance's own journey files and the state
  files its launchers keep, and stores nothing about the people who use it.

## Risks

- **Skills in an interactive Codex session.** A run kensaiapp itself starts can be handed its
  skills from the server on either provider, because kensaiapp stands between the run and the
  server. An interactive Codex session has nothing standing there, and whether Codex's own client
  takes skills from a server is not established. OpenAI's skills documentation lists local skill
  folders — the repository's, the user's, the machine's shared one and the skills built into
  Codex — and plugins, which it recommends for sharing skills and which can carry skills and an
  MCP server connection together. It says nothing of skills served by an MCP server. *(added — not
  in the input; verified (external): https://learn.chatgpt.com/docs/build-skills, reached from
  https://developers.openai.com/codex/skills; narrowed by the stand-in, not the owner:
  `trail/prd/cycle-2.md` § 2.1, and `trail/prd/cycle-3.md` § 2.2)* A plugin does not answer this
  risk by itself: the skills a plugin includes are skill files packed into it, so a plugin of the
  roles' skills is a folder of skill copies by another name, which the finish line does not count
  (`system/projects/mcp/finish_line.md`, "What condition 4 counts"). What a plugin can carry that
  bears on the risk is the server connection. *(confirmed by the stand-in, not the owner:
  `trail/prd/cycle-3.md` § 2.2)* The question left is whether kensaiapp can hand an interactive
  Codex session its roles' skills from the server, through something a clone sets up once, without
  a skill folder of copies.
- **Re-registration once more.** Moving the server to its new home is itself a path change: every
  clone, this instance's and each satellite's, has to add it once more before the fixed start
  point protects later moves. *(added — not in the input)*

## Open Questions

None.
