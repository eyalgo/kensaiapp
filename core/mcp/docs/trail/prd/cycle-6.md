# PRD open issues — mcp

> Companion to `PRD.md`. The CPO authored the PRD non-interactively; this file holds
> what it could not settle from the inputs. **Answer inline** — fill each **Answer** /
> **Confirm-or-override** slot — **commit this file**, then re-run `product-prd`. It folds
> your answers into the PRD and drops the resolved items. When nothing is left unresolved,
> `product-prd` clears this file: no file = the PRD is done.
>
> **Commit before re-running.** The run that finishes a round removes this file, and git
> refuses to remove a file with uncommitted edits in it — so an uncommitted answer stops
> that run before it can commit anything, and the round's work is left on the floor.
>
> Your answers are never thrown away. Each time the CPO folds them in, it first copies
> this file whole to `docs/trail/prd/` — so what you decided, and why, stays readable
> and citable for good.
>
> **§§ 1–3 are the CPO's own questions. § 4 is not.** It holds what a seat downstream of the PRD —
> one that never wrote a line of it — found missing while working from the documents the PRD
> grounds. Same file, same fold, different asker.

---

## 1. Open issues — product-defining questions with no answer yet

None.

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

None.

## 3. Directives — an external action the owner confirms as a gate

None.

## 4. Raised from downstream — an item from a seat that did not write the PRD

### 4.1 Two sentences say a launched run is served no skill, and the change chain's plan step now is
- **Raised by:** PM — 2026-12-01
- **Tracked by:** `mcp · nemawashi · 2026-11-26_a-chain-plan-step-gets-the-tech-leads-skills-from-the-journey-server`
- **What it blocks:** the PRD describing today truly. Its *(verified: …)* notes say the server serves
  no skill to a start under a seat stamp, and that still holds. What no longer holds is the wider
  claim about launched runs: the change chain's plan step, a run launched under the `tech-lead` seat,
  now runs on `development-plan` and `ad-hoc-plan` as the server served them. The agent runner starts
  the server itself with the seat stamp withheld, fetches the two skills over the skills extension,
  and hands the run the files it wrote.
- **Where it shows:** `PRD.md:143` (§ Core Features, *Serving skills*: "a run launched under a seat
  is served none") and `PRD.md:184-185` (§ UX Notes, *Degraded*: "and today any run launched under a
  seat, is served no skill, and its session sees no skills from the server"). The product as it
  stands: `core/tools/chain_development.py:5065-5066` marks the plan step's launch;
  `core/tools/kensai/adapters/skill_server.py` withholds `KENSAIAPP_SEAT` from the server it starts;
  `core/tools/kensai/domain/served_skill_fetch.py` fetches and writes the two skills.
- **If a document has to be written:** none — the PRD states it. Each sentence keeps what still holds
  (a start under a seat stamp is served no skill) and says that the plan step's run, launched by the
  chain on Claude Code or Codex, gets the Tech Lead's two skills from the server through the agent
  runner. On Gemini the plan step is launched as before.
- **Answer:** Correct both sentences as the item proposes, and add the plan step's failure case. In
  § Core Features, *Serving skills*, and in § UX Notes, *Degraded*, keep that a start under a seat
  stamp is served no skill, and replace "a run launched under a seat is served none" / "today any
  run launched under a seat, is served no skill" with: the change chain's plan step is the one
  launched run that gets skills from the server — on Claude Code (including a Claude Code run aimed
  at another endpoint) and on Codex, the agent runner starts the server itself under the Tech
  Lead's role with the seat stamp withheld, fetches `development-plan` and `ad-hoc-plan`, checks
  every file, and hands the run that copy; on Gemini the plan step is launched as before, with no
  skill from the server; every other launched run is still served none. *Degraded* also says what
  happens when that fetch fails: no plan-step run starts, and one line names the skill and what
  failed — the run is never started on the old copies instead. Reasoning and evidence:
  `core/mcp/docs/trail/prd/self_answer-7.md` (stand-in answer, not the owner's)

**How it closes.** `product-prd` folds the answer on its next run exactly as it folds §§ 1–3, and
this file's own lifecycle is unchanged.
