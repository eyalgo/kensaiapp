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

### 4.1 The bar "Nothing of it is left behind" never says what makes a file the server's once its original is gone from `core/mcp/`
- **Raised by:** PM — 2026-11-28
- **Tracked by:** `mcp · nemawashi · 2026-11-27_the-server-moves-from-tools-to-mcp`
- **What it blocks:** saying whether the check that guards `core/tools/kensai/` meets the bar. The
  bar asks for a check that "fails when `core/tools/kensai/` holds any module, test or entry point of
  the server". The check built for it judges marks: an old folder, an old port or adapter file name,
  a name shared with a file now under `core/mcp/kensai_mcp/` or `core/mcp/tests/`, or a `kensai_mcp`
  import. A server module that is removed from `core/mcp/` in one commit and put back below
  `core/tools/kensai/` in the next carries none of those marks at either commit, so the check passes
  it. Measured 2026-11-28 in a disposable clone: `core/mcp/kensai_mcp/domain/journey/launcher_call.py`
  removed and committed, then the same file added as `core/tools/kensai/domain/launcher_call.py` and
  staged; `check_server_marks.py --staged` exited 0, and the file imports nothing of `kensai_mcp`.
- **Where it shows:** `PRD.md:99-100` (the bar); `core/tools/kensai/domain/server_marks.py`, whose
  name mark compares against the names `core/mcp/` holds at the commit being judged.
- **If a document has to be written:** none — the PRD states it. The choice is between two readings:
  (a) a file of the server is one carrying one of those marks, and a file that carries none, however
  it got there, is outside the bar; or (b) the bar reaches a file that was once the server's, which
  asks the check to know the server's names from somewhere that outlives their removal from
  `core/mcp/`, such as a fixed list or the repository's history. The lean is (a), because the server
  cannot run from a copy that nothing imports, and (b) adds a record to keep up for a return no one
  has made. Under (b) the check needs further work; under (a) the PRD says so and nothing else moves.
- **Answer:** (a), with one case named. A file of the server is one that carries one of the check's
  marks: an old folder, an old port or adapter file name, a name shared with a file under
  `core/mcp/kensai_mcp/` or `core/mcp/tests/`, or a `kensai_mcp` import. A file under
  `core/tools/kensai/` that carries none is outside the bar, however it got there, and the check as
  built meets it. The PRD says so beside the bar, and names the one case the marks do not see: a
  module under `core/tools/kensai/` that the server's own package imports would be code the server
  runs from there, and it carries no mark. The server's package imports nothing of `kensai` today, so
  that case does not occur, and the check owes no work for it until it does. (b) is not taken: a
  record of the server's past names is upkeep for a return no one has made. The reasoning is in
  `core/mcp/docs/trail/prd/self_answer-6.md`. (stand-in answer, not the owner's)

**How it closes.** `product-prd` folds the answer on its next run exactly as it folds §§ 1–3, and
this file's own lifecycle is unchanged.
