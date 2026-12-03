# Architecture open issues — tools

> Companion to `adr/` and `nfdr.md`. The Principal Architect authored both records
> non-interactively; this file holds what the run could not settle from its inputs — the SRS, the SDD
> and the FDR.
> **Answer inline** — fill each **Answer** / **Confirm-or-override** slot — **commit this file**, then
> re-run `product-architecture`. It folds your answers into the records and drops the resolved items.
> When nothing is left open, `product-architecture` **deletes this file**: no file = the records are
> done.
>
> Your answers are never thrown away. Each time the Principal Architect folds them in, it first copies
> this file whole to `docs/trail/architecture/` — so what you decided, and why, stays readable and
> citable for good.
>
> **§ 3 is raised, not asked.** These records bind every later change, so the seats that live under
> them find gaps the authoring run could not. § 3 is where such a seat says so, against both records
> — an ADR's binding and an NFDR obligation reach the same file.

---

## 1. Open issues — questions with no answer yet

None.

## 2. Choices to confirm — the Principal Architect drafted a best-effort answer; confirm or override

None.

## 3. Raised from downstream — an item from a seat that did not write these records

### 3.1 ADR-0001 says skills' commands still run the first `python3` on `PATH`, and they no longer do
- **Raised by:** PM — 2026-10-27
- **Which record:** `adr/0001-lock-the-tools-suite-with-uv.md` § Consequences, lines 66–68
- **What it blocks:** nothing is blocked; the record states as current a consequence that is now false.
- **Where it shows:** line 66–67 reads "What stays as it was: the `python3` commands skills give an
  agent still run the `python3` that `PATH` finds first … This record does not move them." Every such
  command under `skills/` now starts `"<CORE>/tools/locked_python.sh"`: `git grep -nw python3 --
  'skills/*.md'` prints only `readme-status/prompts/thin.md:93` (a sentence quoted for a reader) and
  the three `#!/usr/bin/env python3` shebangs in `tobiishi-seal/SKILL.md`, and `git grep -nF
  'locked_python.sh' -- 'skills/*.md' | wc -l` prints 64. The same paragraph's other two meanings
  still hold: a bare `pytest` runs on the machine's pytest, and what a launch hands the processes it
  starts is unchanged.
- **If a document has to be written:** none — an amending note on ADR-0001, or a superseding record,
  is the record owner's choice.
- **Answer:** <the owner fills this in>

### 3.2 ADR-0001 says the instance root declares exactly two dependencies, and it now declares three
- **Raised by:** Architect — 2026-11-19
- **Which record:** `adr/0001-lock-the-tools-suite-with-uv.md` § Decision, the paragraph that begins
  "The instance root is a uv project"
- **What it blocks:** nothing is blocked; the record states as current a dependency count that is
  now false.
- **Where it shows:** § Decision reads "declares exactly two dependencies under
  `[project.dependencies]`, pytest and pytest-xdist, each pinned to an exact version with `==`", and
  goes on "uv installs those two tools". The instance root's `pyproject.toml` now pins three test
  tools: `pytest==9.0.3`, `pytest-xdist==3.8.0` and `pytest-timeout==2.4.0`. `pytest-timeout` gives
  every test of the `core/tools/` and `core/launchers/` suites one time limit, set in
  `core/pytest.ini`. The rule the record lays on a later test tool still holds: § Consequences reads
  "a test tool added at the instance root goes into `pyproject.toml` with an exact pin, and
  `uv.lock` is regenerated in the same change", and the third pin was added that way.
- **If a document has to be written:** none. The corrected count, three dependencies — pytest,
  pytest-xdist and pytest-timeout — and "those three tools", is the record owner's to write, as an
  amending note on ADR-0001 or as a superseding record.
- **Answer:** <the owner fills this in>

### 3.3 The instance root now declares four dependencies, so ADR-0001's count and item 3.2's correction are both wrong
- **Raised by:** PM — 2026-11-26
- **Which record:** `adr/0001-lock-the-tools-suite-with-uv.md` § Decision, the paragraph that begins
  "The instance root is a uv project"
- **What it blocks:** nothing is blocked; the record states as current a dependency count that is
  false, and the correction item 3.2 proposes would write another false one.
- **Where it shows:** § Decision, lines 28–29, reads "declares exactly two dependencies under
  `[project.dependencies]`, pytest and pytest-xdist". The instance root's `pyproject.toml` now pins
  four: `pytest==9.0.3`, `pytest-xdist==3.8.0`, `pytest-timeout==2.4.0` and `pyyaml==6.0.4`
  (`grep -ci yaml pyproject.toml` prints 1, and `uv run --locked python -c "import yaml"` prints
  `6.0.4`, 2026-11-26). PyYAML is not a test tool: `import yaml` in skill-creator's
  `quick_validate.py` is what it serves. Item 3.2's proposed text, "three dependencies … those three
  tools", was right for the tree it was raised against and is now short by one.
- **If a document has to be written:** none. The corrected count, four dependencies (three test
  tools and PyYAML), is the record owner's to write, as an amending note on ADR-0001 or as a
  superseding record, folded with item 3.2.
- **Answer:** <the owner fills this in>

### 3.4 NFDR RN-3 says `dependency-repair` runs when the chain repairs a red suite, and the chain no longer starts it that way
- **Raised by:** PM — 2026-11-28
- **Which record:** `nfdr.md` RN-3, lines 116–119
- **What it blocks:** nothing is blocked; the record states as current a trigger that is now false.
- **Where it shows:** RN-3 reads "`dependency-repair` when the chain repairs a red suite". No step
  but the close runs the whole suite now, and no closing commit carries a suite result for the chain
  to read (`skills/senior-engineer/.claude/skills/dependency-repair/SKILL.md:138`, "This skill makes
  no run of the card's `Test command:`"). The chain starts the repair only where QA's step finds
  `main` red (`core/doctrine/flow/development_flow.md:56`, "When the verdict answers that `main` is
  red, the chain launches `dependency-repair` in place of halting"; `core/tools/chain_development.py:739`).
- **If a document has to be written:** none. The corrected trigger — the chain launches
  `dependency-repair` when QA's step finds `main` red — is the record owner's to write into RN-3.
- **Answer:** <the owner fills this in>

### 3.5 No record says whether the test guardrails' import-time reads of the home and environment are their wiring point
- **Raised by:** PM — 2026-12-01
- **Which record:** `adr/` — no record covers it; the Python packet sets a module-level read aside only
  under an Accepted ADR, the NFDR or the FDR (`core/doctrine/engineering/languages/README.md` § *A fix
  that hands a collaborator in is not a topology decision*).
- **What it blocks:** nothing is blocked; the next change to `core/tools/testing/pytest_guardrails.py`
  cannot tell whether it owes the fix.
- **Where it shows:** `core/tools/testing/pytest_guardrails.py:240` reads `dict(secret_values(os.environ))`
  and `:289-290` read `Path.home()` and `dict(os.environ)` at import, against `python/conventions.md`
  § Constructs. The comment at `:288` gives the reason: the real home must be read before any fixture
  replaces it. A pytest plugin has no constructor a caller hands collaborators to.
- **If a document has to be written:** an ADR that either names a pytest plugin module's import as its
  wiring point, or states that these reads are owed the fix.
- **Answer:** <the owner fills this in>

### 3.6 NFDR RN-4 quotes the Tech Lead's planning body at a path that no longer exists
- **Raised by:** PM — 2026-12-02
- **Which record:** `nfdr.md` § NFDR Review Notes, RN-4 (lines 120–125)
- **What it blocks:** nothing is blocked; the note's reason cites a file a reader cannot open.
- **Where it shows:** line 122 cites `core/prompts/tech_lead_create_tl_instruction.md`, which no longer
  exists (`ls` reports no such file). The planning body, and the sentence RN-4 quotes ("the module set
  and the import graph (`nfdr.md § 1.2`) below are binding"), are now at
  `skills/tech-lead/.claude/skills/development-plan/prompts/plan.md`.
- **If a document has to be written:** none — RN-4 cites the new path.
- **Answer:** <the owner fills this in>

### 3.7 Item 3.5 asks only about the guardrails' import-time reads, and the same module reads the environment inside its fixtures and its report hook
- **Raised by:** PM — 2026-12-02
- **Which record:** `adr/` — no record covers it; the same packet line item 3.5 cites
  (`core/doctrine/engineering/languages/README.md` § *A fix that hands a collaborator in is not a
  topology decision*).
- **What it blocks:** nothing is blocked; an answer to item 3.5 alone would leave these reads with no
  record saying whether they are the plugin's wiring point or owed the fix.
- **Where it shows:** `core/tools/testing/pytest_guardrails.py:299` (`_no_ambient_telemetry`) and `:311`
  (`_no_ambient_git_config`) iterate `os.environ`, and `:1059` (`pytest_runtest_makereport`) reads
  `secret_values(os.environ)`. Item 3.5's own line citations have also drifted: the import-time reads it
  names are now at `:294` and `:343-344`, not `:240` and `:289-290`.
- **If a document has to be written:** the ADR item 3.5 asks for, covering every read of the home and the
  environment the module makes, not only those at import.
- **Answer:** <the owner fills this in>

### 3.8 ADR-0001 names the suite map at a path that holds no file
- **Raised by:** PM — 2026-12-03
- **Which record:** `adr/0001-lock-the-tools-suite-with-uv.md` § Consequences, line 73
- **What it blocks:** nothing is blocked; the record points a reader at a file they cannot open.
- **Where it shows:** line 73 reads "A pytest suite that `core/tools/suite_map.py` names". `ls
  core/tools/suite_map.py` reports no such file; the map is `core/tools/kensai/domain/suite_map.py`.
- **If a document has to be written:** none — ADR-0001 names the map at its current path.
- **Answer:** <the owner fills this in>

**How it closes.** `product-architecture` folds it on its next run like any other item here.
