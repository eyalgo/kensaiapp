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

none

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

none

## 3. Directives — an external action the owner confirms as a gate

none

## 4. Raised from downstream — an item from a seat that did not write the PRD

### 4.1 The Problem Statement places the doctor and the install list where they no longer are

- **Raised by:** PM — 2026-12-01
- **Tracked by:** `onboarding · nemawashi · 2026-11-26_a-fresh-clone-sets-up-in-one-step`
- **What it blocks:** nothing is built on these lines, but a cold reader is sent to files that no
  longer exist. The doctor, its test and the install list now sit in `onboarding/`
  (`git ls-files | grep -E '(^|/)(doctor\.sh|test_doctor\.py|Brewfile)$'` → `onboarding/Brewfile`,
  `onboarding/doctor.sh`, `onboarding/test_doctor.py`), which is what § Success Metrics, "It is all
  in one place", asks for.
- **Where it shows:** `onboarding/docs/PRD.md` § Problem Statement — the two "verified:" pointers at
  `:45-48` name `core/tools/doctor.sh`, which should name `onboarding/doctor.sh` with the statements
  they support unchanged; and `:58-60`, "The doctor and the install list sit in `core/tools/` and at
  the root", which should either say they sit in `onboarding/` or say it describes the state before
  they moved.
- **If a document has to be written:** none — the PRD is the document, and `product-prd` folds it.
- **Answer:** correct both places, and keep the Problem Statement describing the problem as it
  stood before onboarding, not the clone as it is now. (1) `:45-48` — the two "verified:" pointers
  name `onboarding/doctor.sh`, with the statements they support unchanged: the moved doctor still
  fails when any of six tools is missing, and its gh note still names only the archived proposal.
  Because onboarding's own rewrite of the doctor into the four groups will make those statements
  false of that file, word the paragraph as the doctor before onboarding changed it, so the pointer
  still holds after the rewrite lands. (2) `:58-60` — take the item's second option: say the doctor
  and the install list sat in `core/tools/` and at the root until onboarding moved them into
  `onboarding/`. Do not say they now sit in `onboarding/`: that would leave the paragraph stating a
  problem that no longer exists, and the problem is the reason this product exists. See
  `onboarding/docs/trail/prd/self_answer-3.md`. (stand-in answer, not the owner's)

**How it closes.** `product-prd` folds the answer on its next run exactly as it folds §§ 1–3, and
this file's own lifecycle is unchanged.
