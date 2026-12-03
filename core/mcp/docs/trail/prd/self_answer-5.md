# Self-answer report — core/mcp/docs/PRD.md

## Header

- **Companion:** core/mcp/docs/PRD_open_issues.md
- **Document:** core/mcp/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-11-28
- **Sources re-read:** None. The one answer rests only on files in this repository: the server's
  module header and its start file under `core/mcp/`, and what git tracks there.

## Items worked

### 4.1 — The PRD's `verified:` notes name where the server's files no longer are

- **Bucket:** 4. Raised from downstream — an item from a seat that did not write the PRD
- **Verdict:** answered
- **Why:** Repoint the notes. Four of them need it, not the three the item names. The item is a
  correction: a path the PRD states no longer exists. It does not widen the document, so the rule
  that a widening item waits until it occurs does not apply. Its seat is this run's. The edit lands
  in the PRD and nowhere else, and it is file housekeeping, which is never a call reserved for the
  owner. There was no draft, so the answer is decided from scratch.
  1. *The item is right as far as it goes.* `PRD.md:61`, `:79` and `:124` name
     `core/tools/kensai/entrypoints/kensaiapp/server.py`. Git tracks nothing under
     `core/tools/kensai/entrypoints/kensaiapp/`, and the file is now
     `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py`, started by `core/mcp/kensaiapp_server.py`.
  2. *It answers a smaller question than its heading asks.* The heading is about every `verified:`
     note that names where the server's files no longer are. The supporting text then says the notes
     that cite a bare `journey_reading.py` still resolve. But `:170` does not cite it bare. It names
     `core/tools/kensai/domain/journey/journey_reading.py` in full, and git tracks nothing there
     either. It takes `core/mcp/kensai_mcp/domain/journey/journey_reading.py`, and the empty-journey
     test it cites is now `core/mcp/tests/unit/test_journey_reading.py`. The supporting text is
     wrong on this point. That is reported here and not edited.
  3. *Each note's claim still holds at the new path,* so only the path moves. That was checked at
     the new path, not taken from the PRD. The header says a session starts the server as its own
     process over stdio (`:79`). It says a start under a seat stamp lists no tool (`:61`) and serves
     no skill. It describes the reading tools as reading the files as they stand when the call is
     made (`:124`). `SERVED_ROLES` is still `("tech-lead",)`. `journey_reading.py`'s header still
     says a project with no journey folder is an error, and that one with none or more than one seed
     has no picked seed (`:170`).
  4. *`:223` takes no change.* It cites `core/tools/CHANGELOG.md` for the server's re-registration
     entries, and those entries are still there, each with a remove line. The move's own
     re-registration entry is in `core/mcp/CHANGELOG.md`. Adding that file to the note would be an
     improvement, and no reader is missing it.
  5. *Failure paths.* The one that bites is **stale**. These notes cite modules inside `core/mcp/`
     by path, and the fixed start point protects registrations, not the PRD's citations. A later
     move inside the folder will stale them again. Nothing in this answer prevents that. Raising a
     standing guard for it would widen the PRD with no occurrence behind it, so this is recorded as
     an uncovered case and not raised.
  - **Considered and not raised:** the Purpose and Problem Statement describe the server as it was
    before the move. They say it has no folder of its own and that its code sits under
    `core/tools/kensai/`. That is the problem the product removes, stated where a PRD states its
    problem, not a claim about where the files are now. Recasting it at each change would churn the
    document for no reader. A change to the problem itself would tip this.

## Left for the owner

None this run.

## Skipped

None this run. Sections 1, 2 and 3 hold no item.

## Companions opened

None this run.

## Launchers owed

- **core/mcp/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd mcp`
