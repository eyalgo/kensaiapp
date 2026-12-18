---
name: development-design
description: Architect-posture skill for ongoing work on an existing project. Takes change_spec.md (output of development-specs) as primary input, with docs/adr/, docs/fdr.md, docs/nfdr.md and the parts table of docs/SDD.md § 3 as architectural references, and the language packet the product resolves to, whose practice binds every interface, placement and hint the design fixes. Names the part that owns each new piece of logic, names the files inside each part it touches, each with one job and its language's budget, determines blast radius, decomposes into isolated sub-jobs when multiple modules are affected, and produces change_design.md — a targeted change blueprint with sub-job boundaries, interface contracts, build sequence, and code strategy, whose header carries a Publishes text line (yes with the places, or no) that the chain reads to decide whether the content-editor step runs, and a Needs a plan line (yes or no, each with a reason) that it reads to decide whether the tech-lead plan step runs. No interview. The records are optional context — used when present, never required. Run when a change_spec.md is ready.
license: MIT
metadata:
  version: "2.29.0"
  category: architecture
  risk: safe
---

# Development Design

## Purpose

For ongoing work on an existing project: analyze a change request against the existing architecture, name the part that owns each new piece of logic, determine which modules are affected, decompose the work into isolated sub-jobs when needed, and produce a targeted change blueprint.

**Produces:** `change_design.md` — a delta document describing the change, not the full system.

**Decides two header lines, `Publishes text:` and `Needs a plan:`.** Does this change put text in front of a person to read? `**Publishes text:** yes — <the places the words live>` when it does, `no` when it does not. The chain reads that line to run or pass the `content` step, where the Content Editor writes the words before the Developer places them (`<CORE>/doctrine/flow/development_flow.md` § The stages). A `Behaviour: preserving` change is always `no`, because it adds no words. Does the build need a plan? `**Needs a plan:** yes — <why>` when the build has to be ordered across several parts or layers, and `**Needs a plan:** no — <why>` when the design already says plainly what to build — the owner's call, 2026-11-21. The chain reads that line to run or pass the `plan` step, where the Tech Lead writes `tl_instruction.md`. On `no` the plan step is passed, and the Developer builds from the design itself. A `Behaviour: preserving` change on a project whose card reads `Test command: none` always reads `yes`, because on such a card `tobiishi-seal` re-runs the plan's `#### Invariant gate` checks in place of a suite.

**The prompt.** `prompts/design.md` holds how a design is thought through: Pre-flight and Steps 1 to 7. Read it in full once § *Enter the worktree* has `$WORKTREE`, before Pre-flight, and follow it from there. This file holds the run itself, and each rule is stated in one of the two files.

## When to Use

- The project already has `docs/adr/`
- The change is scoped — not a full rewrite or new app
- Examples: add a new status value, add a field to an entity, add a new operation, fix an architectural coupling issue, split an oversized module
- **The seat is read first, not judged.** Before anything else, run
  `"<CORE>/tools/locked_python.sh" "<CORE>/tools/seat.py" architect`. Exit 0 passes this gate and exit 1
  halts it with this skill's own posture refusal below, whatever this run believes about itself. Only exit 2, no launcher stamp on the run, leaves
  the posture to be judged by the words below (`<CORE>/doctrine/setup/authoring_layers.md` § *A skill
  that acts unattended gates to its seat*).
- **Architect role only.** If invoked outside an architect session, stop immediately and say: "development-design is architect work. Switch to architect? (Open a new session with the `architect:` prefix.)" Stop — no one is there to confirm a switch, and with no change folder resolved there is nowhere to write a report; the chain halts on the missing `change_design.md`.

**Do not use for:**
- New apps or first-time project setup → the foundation step (`product-fdr`, then `product-architecture`)
- Changes that touch every module or require a full architectural rethink → the foundation step, which supersedes a record rather than editing one

## Enter the worktree

development-specs created an isolated worktree for this change and landed `change_spec.md` on the branch — it is **not** on `main`. Before reading anything, derive the worktree from the **change key** and operate inside it for the whole run.

The **change key** is `<YYYY-MM-DD>_<slug>` — the Tobiishi folder (`journey/tobiishi/<key>/`) / branch name. You know it from the invocation (the change you were asked to design). If multiple worktrees exist under `<repo>/.worktrees/` and the intended change is ambiguous, stop, naming the candidates in your closing message — there is no one to ask and no change folder to write into; the chain halts on the missing `change_design.md`.

```bash
REPO_ROOT=$(git rev-parse --show-toplevel)
WORKTREE="$REPO_ROOT/.worktrees/<key>"
test -d "$WORKTREE" || echo "No worktree for <key> — development-specs must run first."
```

If `$WORKTREE` does not exist, **STOP**: the spec stage has not run for this change (development-specs creates the worktree and the spec together). Do not create it here and do not fall back to `main`. With no worktree there is no change folder to write a report into: stop, and the chain halts on the missing `change_design.md`.

**From here on, the worktree is the working root:** read every input from `$WORKTREE/` (`change_spec.md` and the decision files), write `change_design.md` under `$WORKTREE/`, and commit with `git -C "$WORKTREE"`. The change arc stays on the branch, never `main`. The path is derived from the key alone — identical convention to development-specs Step 4 and `ad-hoc-plan`; nothing is handed between sessions.

**Locate the project.** The orchestrator passes the **project name** `<project>` alongside the change key; the change-work folder is `$WORKTREE/system/projects/<project>/journey/tobiishi/<key>/`. The project's decision files are **not** assumed to be at the worktree root — a repo may hold more than one project, each owning its own `docs/`.

**Resolve `PROJECT_DOCS`.** The step resolves the path itself, from the path tool's contract — never from any header in the change_spec (the `Project:` header is retired), and never by composing a product path by hand:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/development_path.py" resolve --format json \
  --worktree "$WORKTREE" --project <project> --key <key>
```

A non-zero exit is a STOP, with the tool's `message`. From the contract's `product_path`, `product_repo` and `product_worktree`: `<sub>` is `product_path` when it is relative, else `product_path` relative to `product_repo` (`.` when the same), and `PROJECT_DOCS = <product_worktree>/<sub>/docs`. For an in-repo product `product_worktree` is `$WORKTREE`. For an external one it is the product worktree opened for this change — by `create_change_worktree.py`, on the chain path and under `ad-hoc-plan` alike — `<product_worktree>/docs` when `Product path:` *is* the repo root — and **never** the product's primary checkout.

**Every `docs/<file>` reference in the steps below resolves to `$PROJECT_DOCS/<file>`** (`adr/`, `fdr.md`, `nfdr.md`, `SDD.md`) — never the worktree-root `docs/` unless `Product path:` points there.

**Locate the product code — anchor, do not scan.** Blast-radius analysis reads the product's *source* (its `__init__.py` export surface, the affected modules). The source tree is **not** found by searching `$WORKTREE` for "a product folder" — derive it from `$PROJECT_DOCS`:

```bash
PROJECT_ROOT="$(dirname "$PROJECT_DOCS")"   # $WORKTREE/products/<product> (in-repo) or /abs/external-product (external)
```

`$PROJECT_ROOT` is the directory holding the product's `pyproject.toml` / package / tests. **Read all product code strictly under `$PROJECT_ROOT`.** A multi-project instance commits other projects' in-repo products as siblings inside the worktree; for an **external** product `$PROJECT_ROOT` lies *outside* the worktree, so any sibling found by scanning is the **wrong** product — the external-product split-brain. Anchor on `$PROJECT_ROOT`; never scan.

## Workflow

Run these in order. Pre-flight and Steps 1 to 7 are in `prompts/design.md`, each at the section named; Step 8 and what follows are below.

- **Pre-flight** — `prompts/design.md` § *Pre-flight*.
- **Step 1** — `prompts/design.md` § *Step 1 — Read and understand*.
- **Step 2** — `prompts/design.md` § *Step 2 — Blast-radius analysis*.
- **Step 3** — `prompts/design.md` § *Step 3 — Sub-job decomposition*.
- **Step 4** — `prompts/design.md` § *Step 4 — Code strategy*.
- **Step 5** — `prompts/design.md` § *Step 5 — Test additions*.
- **Step 6** — `prompts/design.md` § *Step 6 — Write change_design.md*.
- **Step 7** — `prompts/design.md` § *Step 7 — Cold-read pass*.
- **Step 8** — § *Step 8 — Commit outputs*, below.
- **On an accepted ask of the architect** — `prompts/design.md` § *An amendment on an ask of the architect*, which amends `change_design.md` rather than writing it afresh.

Signal: **"change_design: clean."** On a halt, signal **"change_design: halted — halt_report.md"** instead. On an ask of QA's step, signal **"change_design: asked QA to change its scenarios."** instead.

### Step 8 — Commit outputs

Commit `change_design.md` on the change branch through the shared builder — read `<CORE>/doctrine/governance/commit_via_builder.md` and supply its variables: `<repo>` = `$WORKTREE`, `<staged file(s)>` = `change_design.md` (+ `deferred_decisions.md` when this run wrote to it), plus subject / body / **`--actor architect`** (the agent `launcher.md` launches this skill as — name it, never derive it) / `--skill development-design` (this skill's own name, so `Skill-Version:` records what ran) / `--reasoning-effort` / directional. Pass `--reasoning-effort` exactly as the run's bootstrap names the level, and omit it when the bootstrap names none (`<CORE>/doctrine/governance/commit_via_builder.md` item 7). Never hand-write `git commit` or a trailer. This skill does not advance the pipeline inboxes — that baton-pass is handled separately.

The skill is done.

### Asking QA to change its scenarios

**Ask QA to change its scenarios when the behaviour the spec states cannot be made testable through the way in the product's NFDR records unless one of QA's scenarios, or a step definition it runs on, changes.** QA's scenarios are the change's behaviour scenarios, which QA's step committed as the change's red before this design.

**The ask is made only on a change QA's step applied to.** A change QA's step passed has no scenarios, and the chain turns that ask down. Before asking, confirm the step applied:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/chain_development.py" --qa-applies <key> \
  --instance-root "<instance-repo>" --project <project>
```

`<instance-repo>` is the main checkout: the `instance_repo` that `development_path.py resolve` printed in § *Enter the worktree*, the folder whose `.worktrees/<key>` is `$WORKTREE`. It is never `$WORKTREE` itself. Given the change worktree, the command exits 2.

Exit 0 means QA's step applied, and the run may ask. Exit 1 means it did not, so the change has no scenarios to change, and the run makes no ask. On any other exit the run makes no ask, records the command's message in `## Architect Review Notes`, and goes on as a run that left no ask.

**The architect asks at most once on one change.** Once an ask from the architect has been accepted, the chain turns down a second ask from it.

**The ask says why.** Its whole text is its reason, in plain text. The reason names the scenario or step definition that must change, what must change in it, and why the run cannot go on without that change. The chain turns down an ask with no reason. An ask whose text is only spaces and blank lines has no reason.

**Write the ask at the path this command prints, and at no other:**

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/chain_development.py" --qa-ask-place <key> \
  --instance-root "<instance-repo>" --project <project>
```

`<instance-repo>` is the same main checkout as above. The run composes no path for the ask of its own. Leave the ask uncommitted. The chain reads it when the run ends.

**When that command exits non-zero, the run leaves no ask.** It writes the reason at no other path. It records the command's message in `## Architect Review Notes` and goes on as a run that left no ask.

**The ask is the run's last act.** Before writing it, delete a draft `change_design.md` and revert any `deferred_decisions.md` entry this run wrote, as § *How this skill halts* does. Both describe a design built against scenarios that are about to change. Commits made before the ask stand. After the ask the run commits nothing, so no `change_design.md` is committed in that run. An ask is not a halt, so the run writes no `halt_report.md` for it. Then end the run with the ask's signal (the closing signals above).

**The chain answers the ask when the run ends.** An accepted ask runs QA's step again. Once the chain accepts QA's new red, the walk comes back to the architect in a new run of this skill. A turned-down ask lets the run's end count as it would with no ask left.

### How this skill halts

**A record names no machine.** No line this skill writes into a record names the home folder or the login name of the machine it runs on, or the repository's own `<owner>/<name>` address. Terminal output pasted into a record, and the commands an evidence line quotes, are the cases to look at first. The rule, with the placeholders to write instead, is `<CORE>/doctrine/governance/records_name_no_machine.md`. The pre-commit hook refuses a commit that adds such a line.

Every halt and STOP in this skill that happens once `$WORKTREE` exists ends the same way (the stops before it — the posture gate, an unresolvable change key, a missing worktree — only stop, as each says). Write `halt_report.md` in the change folder (`$WORKTREE/system/projects/<project>/journey/tobiishi/<key>/`), in the sections of `<CORE>/../skills/product-owner/.claude/skills/development-specs/references/halt_report_template.md`, titled `Halt Report — development-design`, its **Request** field naming the change folder's `change_request.md`. Its Halt Reason is one of this skill's own: `invalid-behaviour-classification` (Step 1), `path-unresolved` (the path tool's STOP), `behaviour-delta-detected` (a preserving change that is not — preserving check 4, or the no-code preserving STOP), `spec-conflict` (Step 7, no reading works), or `records-owed` (a records defect met in any step, each defect raised on its owning document's companion under *Raised from downstream*, per Step 7's *A records defect is raised*). The report cites the lines that conflict and numbers each decision that would settle them. A `records-owed` report is the one exception: its `## Finding` is written from that template's `records-owed` block alone, one `Raised item:` line per raised item, as the block declares. **Leave no `change_design.md` in the change folder** — delete a draft Step 6 wrote — because the chain reads that file's presence as the step's success and would walk past the report to plan. Revert any `deferred_decisions.md` entry this run wrote, since it describes a design that will not land. Commit through the builder as Step 8 does, staging `halt_report.md` alone (and the draft's deletion, if it had been committed), and signal **"change_design: halted — halt_report.md"**.

The Step numbers in this section are those of `prompts/design.md`.

**A records defect is raised.** For each records defect, raise exactly one item on the owning document's companion (the `<stem>_open_issues.md` beside the document), under that companion's *Raised from downstream* section, and halt `records-owed` per § *How this skill halts*. One defect is one item, however many steps of this run meet it. The raise holds wherever the defect is met, in any step. For a records defect the design does none of these: take a reading that sets a record aside, design to one of the contradicting statements, or halt under any reason other than `records-owed`. Raising the item is the whole action, and the run edits no product document. The rest of the raise belongs to the `development-specs` skill file, and this skill restates none of it: the owning document (*The owning document*), the item's shape (*The item reads as the document's own*), how a missing companion is added (*Raising the item is the whole action*), and raising every defect before the halt (*Every defect is raised before the halt*), each a paragraph under Step 5's *A record the spec cannot fold is raised*. Which reason wins where a records defect and a blocking condition that stands on no records defect both remain is that file's Step 6 *Records owed*, and the halt is `records-owed`.

---

## Output

| File | Produced by |
|---|---|
| `change_design.md` | This skill, with its `Publishes text:` and `Needs a plan:` header lines. An amendment on an ask of the architect keeps the first word of each. |
| `deferred_decisions.md` | Written to (created when absent) when Step 7 takes one reading of a conflicting spec, or when a packet conflict this change cannot fix is handed on (Pre-flight, Step 7 check 10) |
| `halt_report.md` | On any halt (§ *How this skill halts*), with no `change_design.md` beside it — including when Step 7 finds no reading that keeps every existing contract and delivers the request, and when a records defect is raised (`records-owed`) |
| An ask of QA's step | This skill, only under § *Asking QA to change its scenarios*: left uncommitted at the path `--qa-ask-place` prints, with no `change_design.md` committed and no `halt_report.md` written in that run |

`docs/adr/`, `docs/fdr.md`, `docs/nfdr.md` and `docs/SDD.md` are **not updated** by this skill. They document the project's foundation. `change_design.md` documents the delta, and names in § *Records this change makes false* every sentence in them the delta makes false. The one write this skill makes outside the change folder is on a `records-owed` halt: one item per records defect, on its owning document's companion under *Raised from downstream* (Step 7, *A records defect is raised*). No product document is edited. When development-plan is invoked for this change, the tech lead reads both the records and `change_design.md`.

---

## Critical Rules

- **Worktree-first.** development-specs created the worktree `<repo>/.worktrees/<key>` and committed `change_spec.md` on the branch — it is **not** on `main`. Derive `$WORKTREE` from the change key before reading anything; read all inputs from `$WORKTREE/`, write `change_design.md` under `$WORKTREE/`, and commit with `git -C "$WORKTREE"`. If the worktree doesn't exist, STOP — development-specs must run first; never create it here and never fall back to `main`. The path is derived from the key alone — no handoff payload.
- **Project root from `project.md`, not a header.** A repo may hold multiple projects, each with its own `docs/`. Resolve `PROJECT_DOCS` (absolute) from `project.md` `Product path:`: relative → `$WORKTREE/<Product path>/docs`; absolute → the product worktree opened for this change, by `create_change_worktree.py`, on the chain path and under `ad-hoc-plan` alike (never the primary checkout). Assuming `$WORKTREE/docs/` halts on a multi-project repo where the project lives in a subfolder (e.g. `<product>/docs/`). **Product *code* roots the same way — `PROJECT_ROOT=$(dirname "$PROJECT_DOCS")`; read all product source strictly under it, never by scanning `$WORKTREE` for a product folder.** A sibling in-repo product would be the wrong one — the external-product split-brain.
- **No interview.** The architect reads the records and derives everything from them and the change request. A conflict in the spec is settled by `prompts/design.md` Step 7's reading rule — take the reading that keeps every existing contract and delivers the request, adding nothing, log it, hand the rest on in `deferred_decisions.md` — and halts `spec-conflict` only when no reading does, per § *How this skill halts*. A records defect is never settled by a reading. `prompts/design.md` Step 7's *A records defect is raised* raises it on its owning document's companion, and the run halts `records-owed`.
- **Decide and stamp `Publishes text:`.** Every `change_design.md` carries the line right after `Behaviour:`, `yes — <places>` or `no`, decided from the spec by whether the change puts text in front of a person to read. A `Behaviour: preserving` change is `no`. The chain reads its first word, which must be exactly `yes` or `no`, and a missing or other value halts the walk at `content`. `prompts/design.md` Step 7 checks it.
- **Decide and stamp `Needs a plan:`.** Every `change_design.md` carries the line after the `Publishes text:` line and its comment, `yes — <why>` or `no — <why>`: `yes` when the build has to be ordered across several parts or layers, `no` when the design already says plainly what to build. A `Behaviour: preserving` change on a project whose card reads `Test command: none` is `yes`. The chain reads its first word, which must be exactly `yes` or `no`, and a missing or other value halts the walk at `plan`. On `no`, the header also carries the unit's `**Cites:**` block (`prompts/design.md` Step 6). `prompts/design.md` Step 7 checks it.
- **Cold-read before signalling clean.** `prompts/design.md` Step 7 is not optional. Signal "change_design: clean" only after every Step 7 check this mode walks holds.
- **An ask of QA's step is made only as § *Asking QA to change its scenarios* says.** It is made on a change QA's step applied to, at most once, with its reason, at the path `--qa-ask-place` prints, and left uncommitted. The run then ends, commits nothing after the ask and writes no `halt_report.md` for it.
