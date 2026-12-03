# PRD open issues — onboarding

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

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

## 3. Directives — an external action the owner confirms as a gate

## 4. Raised from downstream — an item from a seat that did not write the PRD

### 4.1 The PRD offers a providers file with "Codex for every step", though seven launchers run only on Claude
- **Raised by:** PM — 2026-12-02
- **Tracked by:** `onboarding · nemawashi · 2026-11-26_a-fresh-clone-sets-up-in-one-step`
- **What it blocks:** a clone set up with the Codex choice as the PRD states it does not end working. Seven launchers run only on Claude and refuse an entry in the providers file that names anything else, so a providers file with Codex for every step is refused by each of them. The setup script cannot hold to the PRD's words and still leave a clone that works.
- **Where it shows:**
  - `onboarding/docs/PRD.md:199-200`, § Core Features, *The setup script* — "writing the providers file (with Claude Code or Codex for every step, or the example as it is)".
  - `.providers.toml.example:84-86` — "The seven that run only on Claude (cold-read, launch-eval-fix, launch-skill-evals, product-card, launch-apply-packet, launch-audit, launch-fix-author) refuse an entry naming anything else."
  - `core/launchers/cold-read/launcher.sh:216` — the launcher asks for its provider with `--accept claude`.
- **If a document has to be written:** none beyond the PRD's own fold; the PRD is the CPO's.
- **Answer:** Change the PRD's words, not the launchers. The second choice becomes "Codex wherever a step can run on it": every step that can run on Codex goes to Codex, and every step that runs only on Claude Code stays on Claude Code. The question says so in plain words, including that those steps need Claude Code installed to run. The PRD states this as what the choice does and lists no steps. The script reads which steps run only on Claude Code from the example file at the moment it writes, so when a launcher gains or loses Codex support the choice follows it. "Claude Code for every step" and "the example as it is" stay as they are, because no launcher refuses `claude`. Reasoning: `onboarding/docs/trail/prd/self_answer-5.md` (stand-in answer, not the owner's)

**How it closes.** `product-prd` folds the answer on its next run exactly as it folds §§ 1–3, and
this file's own lifecycle is unchanged.
