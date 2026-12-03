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

> **No producing run wrote this file.** The PM opened it from the PRD's companion template on
> 2026-11-28, through `shukuba-refine`, to raise § 4.1: the PRD is `Settled` and had no companion, so
> this file is the only way the item reaches `product-prd`.

---

## 1. Open issues — product-defining questions with no answer yet

none

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

none

## 3. Directives — an external action the owner confirms as a gate

none

## 4. Raised from downstream — an item from a seat that did not write the PRD

### 4.1 The PRD's `verified:` notes name where the server's files no longer are

- **Raised by:** PM — 2026-11-28
- **Tracked by:** `mcp · nemawashi · 2026-11-27_the-server-moves-from-tools-to-mcp`
- **What it blocks:** nothing is blocked; a fact the PRD states is now false. Its `verified:` notes
  point a reader at `core/tools/kensai/entrypoints/kensaiapp/server.py`, and git tracks nothing
  there now. The server's entry is `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py`, started by
  `core/mcp/kensaiapp_server.py`.
- **Where it shows:** `core/mcp/docs/PRD.md:61`, `:79` and `:124` name
  `core/tools/kensai/entrypoints/kensaiapp/server.py`. `git ls-files core/tools/kensai/entrypoints/kensaiapp`
  prints nothing. The notes that cite a bare `server.py` or `journey_reading.py` module header (`:134`,
  `:135`, `:141`, `:161`, `:173`, `:178`) still resolve by name, under `core/mcp/kensai_mcp/`.
- **If a document has to be written:** none — the PRD is the document, and `product-prd` folds it.
- **Answer:** Repoint the notes, four of them and not three. The three this item names (`:61`, `:79`,
  `:124`) take `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py`. The fourth is `:170`, which
  names `core/tools/kensai/domain/journey/journey_reading.py` in full, a path git also tracks nothing
  at now; it takes `core/mcp/kensai_mcp/domain/journey/journey_reading.py`, and its empty-journey
  test is now `core/mcp/tests/unit/test_journey_reading.py`. Each note's claim still holds at the new
  path: the server's header says a session starts it as its own process over stdio, that a seat
  stamp lists no tool and serves no skill, and `SERVED_ROLES` is still the tech lead's alone. Only the
  path moves. `:223`'s citation of `core/tools/CHANGELOG.md` is still true and takes no change. The
  bare `server.py` and `journey_reading.py` notes stay as they are. This is a correction with no
  change of scope. Report: `core/mcp/docs/trail/prd/self_answer-5.md` (stand-in answer, not the owner's)

**How it closes.** `product-prd` folds the answer on its next run exactly as it folds §§ 1–3, and
this file's own lifecycle is unchanged.
