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

### 4.1 The optional group does not name setting up the notifier

- **Raised by:** Principal PM — 2026-11-27
- **Tracked by:** `onboarding · nemawashi · 2026-11-27_the-setup-offers-the-notifier`
- **What it blocks:** the seed for the notifier's setup. The owner ruled, 2026-11-27, in session:
  "notifier - optional setup." — setting up the notifier, Telegram first, is an optional part of the
  setup, offered with the optional group and never required. The PRD is `Settled` and does not say
  it, so no seed can be cut against it until the PRD does.
- **Where it shows:** `onboarding/docs/PRD.md` § Core Features, *The four groups*, the Optional
  bullet: "the security step's three scanners, the journey server, and the telemetry package the
  context cap uses." § *The setup script*'s list of changes it asks before ("installing a tool,
  writing the providers file … switching on the commit hooks, adding the journey server … and
  installing the telemetry package") does not name it either, nor does § Scope (In). The intent is
  a finding raised in another instance of Eyal's, *The notifier has no installer* (2026-10-12):
  "KensaiApp installs and connects the notifier itself" (`:8-10`); "Telegram as the first channel"
  (`:29`); "A newcomer runs one command or skill and gets a test message." (`:33`). Today KensaiApp
  reads `KENSAIAPP_NOTIFIER` and ships no poster (`core/tools/watch_agent.py:244-247`;
  `about/how-to.md:359-362`, "KensaiApp ships no Telegram script").
- **If a document has to be written:** none — the PRD is the document, and `product-prd` folds it.
- **Answer:** notifier - optional setup. *(the owner's own words, 2026-11-27, in session)*

**How it closes.** `product-prd` folds the answer on its next run exactly as it folds §§ 1–3, and
this file's own lifecycle is unchanged.
