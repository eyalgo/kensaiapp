# Architecture open issues — launchers

> Companion to `adr/` and `nfdr.md`. The Principal Architect owns these records.
> Answer inline in each **Answer:** slot, commit this file, then re-run `product-architecture`.
> It folds the answers into the records and removes resolved items. Before folding, it preserves
> the answered companion under `docs/trail/architecture/`.

## 1. Open issues — questions with no answer yet

None.

## 2. Choices to confirm — the Principal Architect drafted a best-effort answer; confirm or override

None.

## 3. Raised from downstream — an item from a seat that did not write these records

### 3.1 The product names no dependency audit

- **Raised by:** PM — 2026-12-14
- **Which record:** `nfdr.md`, the dependency-audit obligation to be recorded
- **Tracked by:** `launchers · nemawashi · 2026-08-21_instance-root-is-read-only-as-the-first-argument`
- **What it blocks:** A security review cannot run a product-named dependency audit until the
  records name one. This asks for the obligation to be settled, without choosing its command.
- **Where it shows:** `git ls-tree --name-only af8637c34cc95cfa0c07c9015b05a65786d4e5d9 -- core/launchers/docs/nfdr.md`
  returned no path. The launchers use the shared locked Python runner
  (`core/tools/pin_run.sh:157-158`, `locked_python.sh` invocation).
- **If a document has to be written:** `nfdr.md`, through `product-architecture`, should state
  which dependency audit the product owes and how it is run, or record the reason none is owed.
- **Answer:** <the owner fills this in>
