# Self-answer report — core/mcp/docs/PRD.md

## Header

- **Companion:** core/mcp/docs/PRD_open_issues.md
- **Document:** core/mcp/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-11-28
- **Sources re-read:** None. The one answer rests only on files in this repository: the check's
  judgment module, the server's package and start file under `core/mcp/`, and the finish line.

## Items worked

### 4.1 — The bar "Nothing of it is left behind" never says what makes a file the server's once its original is gone from `core/mcp/`

- **Bucket:** 4. Raised from downstream — an item from a seat that did not write the PRD
- **Verdict:** confirmed with addition
- **Why:** Take reading (a). A file of the server is one carrying one of the check's marks, and a
  file under `core/tools/kensai/` carrying none is outside the bar. Add one case the lean's argument
  does not reach. The item sits in the raised-from-downstream section but carries a lean, so it was
  weighed as a draft.
  1. *Whose it is.* The question is what a PRD bar means, and the edit lands in the PRD alone. The
     answer binds only the PRD's agreement with its finish line and with the check built for it. It
     commits no person, money or outside party. So it is this run's, in the owner's seat. One thing
     would have tipped it to the owner: a statement from the owner that "nothing of it left under
     `core/tools/kensai/`" meant any copy of the server's code there, whether or not anything runs
     it. The setup answer the PRD cites gives the words and not that reading, and nothing else on
     disk gives it.
  2. *The measured failure holds, read from the code.* `core/tools/kensai/domain/server_marks.py`
     takes the server's names from the index and from `HEAD` (`check_staged`, `_last_commit_paths`).
     A file removed from `core/mcp/` in one commit is in neither when it is added back below
     `core/tools/kensai/` in the next, so the name mark cannot see it. This run did not repeat the
     disposable-clone measurement. The code says the same thing.
  3. *The lean is right, and its argument is incomplete.* "The server cannot run from a copy that
     nothing imports" is true of the measured file. `launcher_call.py` placed in `core/tools/kensai/`
     and imported by nothing is a stray copy, not part of the server. But there is a second way back
     that the argument does not reach. The server's own package could import that module as
     `kensai.domain.launcher_call`. Its start file and test bootstrap put `core/tools/` on the import
     path (`core/mcp/kensaiapp_server.py:26`, `core/mcp/conftest.py:26`), so the import would work.
     The server would then run from code under `core/tools/kensai/`. That is exactly what the
     finish line's condition 2 forbids, and the moved file carries no mark. The check judges only
     files under `core/tools/kensai/`, so the import, written in `core/mcp/`, is never judged.
  4. *Why the case is named and not built.* Today the server's package imports nothing of `kensai`:
     a search of `core/mcp/` for a `from kensai` or `import kensai` line found none. So the case does
     not occur, and under the prompt's rule a gap with no occurrence earns no work. The PRD should
     name it as the case the marks do not see, so that its sentence "however it got there, outside
     the bar" is not read as covering a module the server runs from. When the server first imports a
     `kensai` module, the case occurs, and a check of the server's imports is the natural carrier.
     Reading the server's imports needs no record of past names, because it reads the tree at the
     commit judged.
  5. *Why not (b).* A fixed list or a history search of the server's past names is upkeep that
     every later move inside `core/mcp/` must keep current. It guards against a return no one has
     made, and the only measured return is a copy nothing runs. The seed that built the check had
     already recorded that "a rewrite carrying none of these marks is beyond what the check
     catches", so (a) also agrees with how the check was built.
  6. *Failure paths.* **Empty**: a `core/tools/kensai/` holding no server file passes, as it should.
     **Stale**: the name mark is the one that goes stale, by the item's own measurement. That is
     the case (a) puts outside the bar on purpose. **Concurrent**: one branch removes a file from
     `core/mcp/` while another adds it below `core/tools/kensai/`. When the second lands, the first
     may already have removed the name, and the merge's own check passes it. That is the same
     two-step return, and (a) covers it the same way. **Absent**: the import case above is the one
     the marks miss. It is named, and it does not occur today.
  - **Reported, not edited:** the item's `Tracked by:` line cites a journey seed from a file under
    `core/`. A finding recorded on 2026-11-28 shows that the core journey-pointer gate fails on that
    line. This run changed nothing in the item but its slot. The fold that drops the resolved item
    removes the line with it.

## Left for the owner

None this run.

## Skipped

None this run. Sections 1, 2 and 3 hold no item.

## Companions opened

None this run.

## Launchers owed

- **core/mcp/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd mcp`
