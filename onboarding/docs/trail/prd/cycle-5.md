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

### 4.1 The PRD states four groups and a *Needed by nothing — gh* group; the owner ruled gh is not in the doctor at all
- **Raised by:** Developer — 2026-12-02
- **Tracked by:** `onboarding · nemawashi · 2026-11-26_a-fresh-clone-sets-up-in-one-step`
- **What it blocks:** the doctor and the install list cannot be held to the PRD as written. The PRD describes a doctor with four groups that reports gh, and the owner ruled that gh leaves the doctor and the install list entirely, so the doctor has three groups (Required, Needed by the product, Optional) and no *Needed by nothing*. Whoever reads the PRD for what the doctor reports finds a group and a tool the doctor no longer has.
- **Where it shows:** `onboarding/docs/PRD.md`
  - § Goals, *The full ambition* — "the doctor's four groups".
  - § Key Use Cases, item 1 — says what it found "in the four groups".
  - § Key Use Cases, item 3 — the doctor's four groups, "needed by nothing" among them.
  - § Core Features, *The four groups* — the bullet "**Needed by nothing** — gh", with its sentence that gh's presence never changes the verdict and that the install list does not install it.
  - § Core Features, *The doctor* — "A tool with no minimum version — the browser, and gh — is reported present or missing only".
  - § UX Notes — "four labelled groups and one verdict line".
  - § Scope (In) — "the four groups".
  - § Risks, *The groups go stale* — gh as the tool the doctor calls needed by nothing.
- **If a document has to be written:** none beyond the PRD's own fold; the PRD is the CPO's.
- **Answer:** Fold the owner's ruling: gh leaves the doctor and the install list entirely, and with it the *Needed by nothing* group, which has no other member. The PRD has three groups everywhere — Required, Needed by the product, Optional — and the setup script reports the same three as the doctor, so neither names *Needed by nothing*. In each place the item lists: § Goals and § Scope (In) read "three groups"; § Key Use Cases 1 reads "in the three groups", and 3 drops "needed by nothing" from its list; § Core Features drops the *Needed by nothing — gh* bullet and its heading reads *The three groups*; § The doctor's "the browser, and gh" reads "the browser"; § UX Notes reads "three labelled groups". § Risks, *The groups go stale*, keeps gh as its example with the reverse meaning: gh gaining a use elsewhere in KensaiApp while the doctor does not check it at all puts the doctor back to misleading. The § Problem Statement's gh sentence stays: it describes the doctor before onboarding changed it. The install list lines that say "not gh" / "without gh" stay true and may stay. Reasoning: `onboarding/docs/trail/prd/self_answer-4.md` § 4.1 (stand-in answer, not the owner's)

### 4.2 The PRD reports the browser with no condition, though the owner ruled it is reported only for a product that needs one
- **Raised by:** Developer — 2026-12-02
- **Tracked by:** `onboarding · nemawashi · 2026-11-26_a-fresh-clone-sets-up-in-one-step`
- **What it blocks:** the doctor's report of the browser cannot be held to the PRD as written. The owner ruled that the doctor reports the browser under *Needed by the product* only for a product that needs one, and otherwise not at all. The PRD's *The four groups* places the browser there "when they open one", but its *The doctor* reports the browser as present or missing with no such condition, and nothing in the PRD says the doctor leaves it out for a clone none of whose products needs one.
- **Where it shows:** `onboarding/docs/PRD.md`
  - § Core Features, *The four groups* — the *Needed by the product* bullet, which conditions the browser on a product's behaviour scenarios opening one.
  - § Core Features, *The doctor* — the browser reported "present or missing only", with no condition on when.
- **If a document has to be written:** none beyond the PRD's own fold; the PRD is the CPO's.
- **Answer:** Fold the owner's ruling into § Core Features, *The doctor*: the doctor reports the browser, present or missing, under *Needed by the product* only when the clone holds a product whose behaviour scenarios open one; for any other clone — a clone with no project yet included — the doctor gives the browser no line at all. The condition is the browser's alone: Podman and Tart are reported on every clone, as today. The doctor decides it afresh on each run, so a product that comes to need the browser is reported on the next run, and the browser's absence never changes the verdict, since it is not a required tool. The *Needed by the product* bullet in the groups already carries the condition and stays as written. Reasoning: `onboarding/docs/trail/prd/self_answer-4.md` § 4.2 (stand-in answer, not the owner's)

**How it closes.** `product-prd` folds the answer on its next run exactly as it folds §§ 1–3, and
this file's own lifecycle is unchanged.
