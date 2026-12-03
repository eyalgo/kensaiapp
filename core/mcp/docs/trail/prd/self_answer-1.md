# Self-answer report — core/mcp/docs/PRD.md

## Header

- **Companion:** core/mcp/docs/PRD_open_issues.md
- **Document:** core/mcp/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-11-27
- **Sources re-read:** https://developers.openai.com/codex/skills, re-read 2026-11-27. It now
  redirects to https://learn.chatgpt.com/docs/build-skills, which says "Codex reads skills from
  repository, user, admin, and system locations" (`.agents/skills`, `$HOME/.agents/skills`,
  `/etc/codex/skills`, the skills bundled with Codex). It says nothing about skills served by an MCP
  server or the skills extension. Its only MCP mention is that a plugin may bundle MCP server
  configuration. Also read, as research and not as reference:
  https://www.arcade.dev/blog/skills-over-mcp-explained (dated 2026-09-08). It reports that OpenAI
  shipped Skills Over MCP "in its plugins" on 2026-08-26, as "a packaging pipeline, not a runtime
  protocol": skills are taken as a snapshot when a plugin is submitted, so later changes on the
  server do not reach OpenAI users. It does not mention Codex. Item 2.1 rests on these two. No other
  answer rests on an outside source.

## Items worked

### 2.1 — The server is used from Claude Code and Codex, not Claude Code alone

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** Confirmed. The server is used from Claude Code and from Codex, and skills must reach a
  Codex run through the server too. Serving skills is not a promise for Claude Code alone. The
  addition changes how the Risk is put.
  - *Whose call it is.* The question asks what the product promises its users, which would
    ordinarily be the owner's. But the owner has already answered it. On 2026-09-22 the owner ruled
    that Claude and Codex are equal providers: every feature works for both, and anything
    provider-specific lives only in the code that talks to the provider (`agent_run.py`'s
    adapters). A Claude-only skills promise is the shape that ruling forbids. The owner's own words
    on the skills seed point the same way: "interactive and the chains' and the future `ka-desk`
    will use skills from the MCP server", with no provider named
    (`tools · nemawashi · 2026-11-26_every-role-gets-its-skills-only-from-the-journey-server`,
    § Source). The instance's own description says each run goes to Claude Code or Codex
    (`kensaiapp.md` § *What this is about*). So I am applying a ruling the owner made, not making
    one.
  - *Why the draft holds, and the one place it does not.* Dependencies naming both clients is right.
    The changelog gives a `codex mcp remove` line beside every `claude mcp remove` line
    (`core/tools/CHANGELOG.md` lines 9–11), so Codex is a client of the server today. The Risk is
    the weak part. It ties "skills only from the server" to whether Codex's own client asks a server
    for skills. That is one way skills could reach a Codex run, not the only one. The plan already
    cut for the chain says the chain's agent runner "acts as the MCP client, fetches the Tech Lead's
    skills from the journey server and writes them as files for the print-mode plan step, for Claude
    and Codex alike"
    (`tools · nemawashi · 2026-11-26_a-chain-plan-step-gets-the-tech-leads-skills-from-the-journey-server`).
    Codex skill runs already register skill folders through Codex's own app-server and not through
    added directories (`core/tools/codex_skill_run.py`, module header). So for any run that
    kensaiapp starts, the server can be the only source for Codex as well. How that is done is for
    the steps after the PRD, not for the PRD.
  - *What the Risk should say instead.* The risk that stays is the interactive Codex session, where
    no kensaiapp runner stands between Codex and the server. I re-read OpenAI's skills page
    (Sources re-read, above): it lists only local skill folders and says nothing about a server.
    A third-party report says OpenAI's skills-over-MCP support is plugin packaging, taken as a
    snapshot, not something read from a running server. That is research, not reference, so the
    PRD should keep "not established" and not state it as fact. If Codex's client never takes
    skills from a server, an interactive Codex session either needs something to hand the skills
    over, or it does not get skills "only from the server". The PRD should name that gap as the
    risk rather than the broader one it names now.
  - *Failure paths.* Absent: if a Codex run's skills cannot be fetched from the server, that run
    must not quietly go ahead without its skills. That is the same rule as the PRD's "Degraded"
    state, and the SRS-level design should say whether such a run is refused. Stale: a
    snapshot-style delivery, like the one reported for OpenAI plugins, would serve skills that are
    older than the server's. That is another reason for kensaiapp's runner, which reads the server
    at the start of each run, to be the path.
  - *What would have changed my answer.* If the owner's parity ruling did not exist, or had been
    limited to the chain, I would have left this item for the owner with this same answer.

### 2.2 — When the success bars are read, and one bar I added

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** Confirmed. The bars are read when the finish line is reached and hold at every change
  after it, and the fifth bar stays. Two additions: the fifth bar comes from the owner, and one bar
  needs a check to hold after the finish line.
  - *Whose call it is.* Mine, in the owner's seat. The change lands in the PRD's Success Metrics
    only. It binds the document's own bars and commits nobody to anything outside it.
  - *Why the draft holds, and where its reason is wrong.* The draft calls the fifth bar its own
    addition, "not in the input". It is in the input. In the project-setup interview the owner
    answered the finish-line question with "The server lives in core/mcp/ ... with nothing of it
    left under core/tools/kensai/" (`system/projects/mcp/finish_line_open_issues.md` § 1.1, the
    owner's answer as accepted). The owner's first PRD answer says the same thing in other words:
    "It is moving out of core/tools/kensai/" (`core/mcp/docs/trail/prd/cycle-1.md` § 1.1). So the
    bar is right, but it should be cited as the owner's and its "added" tag dropped. A later reader
    who sees "added" would treat an owner condition as the CPO's guess and might drop it.
  - *Tying the bars to the finish line.* The owner gives no date, so the finish line is the right
    moment. But it is not enough alone. The owner's finish-line answer lists the same conditions as
    these five bars. The finish line is reached exactly when they hold, so reading them at that
    moment cannot fail. The draft's own reason ("a bar that no date ever reads can never fail") is
    met only by the second half, "each holds at every change after it". So that clause carries the
    weight, and it should say how each bar is seen at a later change.
  - *Failure paths: the stale case.* Bars 1 and 2 are seen at every change. Bar 1 is the project's
    own test command (`system/projects/mcp/project.md`, **Test command:**). Bar 2 is the layer
    test, `core/tools/testing/test_architecture.py`, which runs with the `tools` card's command,
    `uv run --locked pytest core/tools/ core/launchers/` (`system/projects/tools/project.md`
    line 8). Bar 5 is not. Nothing runs on a change that would notice a server module
    put back under `core/tools/kensai/`, so the bar would hold by habit after the finish line. Its
    "Observable" should be a check that runs on every change. Which check is for the steps after
    the PRD. Bars 3 and 4 are seen after a release, in each clone. Keeping all five true after the
    project is done is upkeep. The finish line's own header sends upkeep to the instance's upkeep
    register, so that is for the finish line to fold, not the PRD.
  - *What would have changed my answer.* If the owner's finish-line answer had not named
    `core/tools/kensai/`, I would still have kept the bar, as a consequence of "moving out", but
    confirmed it as drafted.

### 2.3 — The experience states in UX Notes are mine

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** Confirmed. The states stay as drafted, with three additions: the empty state is already
  built, empty has two edges the PRD should name, and the first-run state is narrower than what a
  session with no role gets.
  - *Whose call it is.* Mine, in the owner's seat. The change lands in the PRD's UX Notes only. The
    owner reserved no taste here: the owner's only answer on it is where the server is used, "inside
    a coding-agent session" (`core/mcp/docs/trail/prd/cycle-1.md` § 1.9). These states are
    requirements read off how the server behaves, not a matter of style. This project's card reads
    `Definition: prd-and-finish-line`, so no experience document comes after the PRD. UX Notes is
    the only place these states are written down, which is a reason to get them exactly right.
  - *Why the draft holds.* I checked each state against the server. "Started, not done" matches
    the header: "Started means the run was started, not that the move was made" (`server.py`,
    module header). The refusals, the skills left out with a line on standard error, and "a start
    that serves no skill" all match the header too. The draft says the empty-journey line is "not
    something I checked in the code". It holds in the code: "Any other part that is missing gives
    an empty part, and that is not an error" (`core/tools/kensai/domain/journey/journey_reading.py`,
    module header), and the test
    `test_an_empty_journey_folder_gives_an_empty_reading_and_no_error` in `test_journey_reading.py`
    checks it. So the state should be tagged as verified, not as an addition.
  - *Failure paths: where empty stops.* Two edges are missing. Absent: "A project with no journey
    folder is an error, not an empty journey" (same header). The PRD's Refused state names "an
    unknown project", which covers it, but the Empty state should say that a missing journey folder
    is not empty. Otherwise a reader could build "empty" to cover it. Ambiguous: "A seed is picked
    when exactly one is there. With none, or with more than one, no seed is picked" (same header).
    So a seedbed holding two seeds reads the same as one holding none. A session that says "nothing
    is picked" would then be hiding two seeds. The PRD should say that "nothing picked" is not
    always "nothing there". Whether the server should tell the two apart is for the steps after the
    PRD.
  - *First run.* The draft says the session lists the server's tools "and, for the seat it runs
    as, its skills". The header says a start with no role serves every served role's skills, and a
    start with a role serves that role's. The owner's own registration of the server, checked on
    2026-11-27, passes no `--role`, so the owner's interactive session gets every served role's
    skills, not one seat's. The sentence should say so.
  - *What I did not change.* The Failure state (a registration pointing at a path the server has
    left) is the failure the fixed start point exists for. The PRD's Risk on re-registering once
    more already covers the one time it will happen again.
  - *What would have changed my answer.* If the code had made an empty journey an error, I would
    have overridden the Empty state and sent it to the steps after the PRD as a change to make.

## Left for the owner

None this run.

## Skipped

None this run. Sections 1, 3 and 4 hold no item.

## Raised on this document

### 2.4 — A run launched under a seat gets no tools and no skills from the server today

- **What the document is owed:** Core Features (**Tools by seat**), UX Notes (**Degraded**) and
  Target Users should say that a run the agent runner launches, which carries the seat stamp, is
  listed no tool and served no skill today, and keep the seats' runs taking their tools and skills
  from the server as the target. The two "verified" tags should be corrected to what the header
  verifies.
- **Why it is worth a cycle:** *A fact in it is now false* — here, a claim about another file
  (`<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` § The items are
  not the whole of what a document is owed). The PRD tags both statements as verified by the
  server's module header. That header says "Under a stamp, the server lists no tool, whatever seat
  the stamp names and whatever role the start was given" and "A start under a seat stamp serves no
  skill", and that the agent runner sets the stamp "in the runs it launches, the steps of the change
  chain among them" (`core/tools/kensai/entrypoints/kensaiapp/server.py`, module header). The
  role filter the PRD describes is for a start given `--role` with no stamp, and no role ever gets a
  launcher tool. A reader who trusts the tag would plan the chain's runs as already getting their
  tools, and the work the chain-plan seed carries would look unneeded. The item is in
  *choices to confirm* with its slot left open for the next round.

## Companions opened

None this run.

## Launchers owed

- **core/mcp/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd mcp`
