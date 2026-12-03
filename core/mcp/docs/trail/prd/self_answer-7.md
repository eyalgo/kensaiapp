# Self-answer report — core/mcp/docs/PRD.md

## Header

- **Companion:** core/mcp/docs/PRD_open_issues.md
- **Document:** core/mcp/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-12-01
- **Sources re-read:** None. The one answer rests only on files in this repository: the change
  chain, the skill launcher, the agent runner, the fetch and its server client under
  `core/tools/`, and the server's start file under `core/mcp/`.

## Items worked

### 4.1 — Two sentences say a launched run is served no skill, and the change chain's plan step now is

- **Bucket:** 4. Raised from downstream — an item from a seat that did not write the PRD
- **Verdict:** confirmed with addition
- **Why:** Take the item's correction as it stands, and add the plan step's failure case to
  *Degraded*. The item sits in the raised-from-downstream section and proposes the wording, so it
  was weighed as a draft.
  1. *Whose it is.* The edit lands in the PRD alone, and it corrects a statement about how the
     product behaves today. It commits no person, money or outside party. It is a correction, not a
     widening: the PRD already describes which runs are served skills, and that description is now
     false for one run. So it is this run's, in the owner's seat, and the "not until it occurs"
     rule does not apply.
  2. *The facts the item rests on hold, read from the code.* The change chain marks the plan step's
     launch alone with `KENSAIAPP_SERVED_SKILLS=1` and removes it from every other
     (`core/tools/chain_development.py:5065-5068`, and the comment at `_PLAN_STEP`, `:715-722`). The
     skill launcher reads the mark and passes `--served-skills` on its Claude branch (`claude`, `hf`,
     `ollama`) and on `codex`; its Gemini branch builds the command as before
     (`core/launchers/skill/launcher.sh` § THE PLAN STEP'S SERVED SKILLS, `:168-180`, and `:772`,
     `:807-813`). The agent runner then starts the server through `core/mcp/kensaiapp_server.py`
     with `--role tech-lead` and the seat stamp withheld, fetches the two skills, checks each file
     against the listing's SHA-256 and size, and hands the run the copy
     (`core/tools/agent_run.py` module header, `:18-27`; `core/tools/kensai/adapters/skill_server.py`
     header; `core/tools/kensai/domain/served_skill_fetch.py` header). The server's own header says
     the same, and still says a start under a seat stamp serves no skill
     (`core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py:4-7`, `:36`). So both PRD sentences are
     half right: the seat-stamp half holds, the "any launched run" half is false.
  3. *Addition one — the failure case (check 4, absent and refused).* The item says the plan step
     now gets its skills from the server but not what happens when it cannot. The code is clear: a
     failed fetch starts nothing, writes one line naming the skill, the file where one is involved,
     and what failed, and the runner exits 4 (`agent_run.py:26-27`, `:1504-1505`;
     `served_skill_fetch.py`, `not_fetched`). There is no fallback to the pin's copies. *Degraded*
     is the PRD's section for exactly this, so a correction that adds a served launched run and
     leaves its failure unstated would leave the section describing only the happy path.
  4. *Addition two — "Claude Code" includes `hf` and `ollama`.* Those providers are a Claude Code
     run aimed at another endpoint and take the same branch (`agent_run.py:1500-1502`). The item's
     "Claude Code or Codex" is right; the PRD sentence should not read as if `hf` and `ollama` were
     excluded.
  5. *Nothing settled moves (check 3).* "Tools by seat" (a launched run lists no tool) still holds:
     the plan-step run itself is handed files, not a server connection. "Today it serves the tech
     lead's alone" still holds: the runner asks for the Tech Lead's role. The Goal and Success Metric
     "Skills come only from the server" are unchanged; this is one step toward them.
  6. *Supporting text slightly off.* The item cites the *Degraded* sentence at `PRD.md:184-185`; on
     disk it is `PRD.md:185-186`. The sentence quoted is the right one, so the answer is unaffected.
  What would have tipped it to a plain *confirmed*: if a failed fetch fell back to the pin's
  copies, there would be no new degraded behaviour to state.

## Left for the owner

None this run.

## Skipped

None this run.

## Companions opened

None this run.

## Launchers owed

- **core/mcp/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd mcp`
