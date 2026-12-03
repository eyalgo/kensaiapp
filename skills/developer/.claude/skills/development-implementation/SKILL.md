---
name: development-implementation
description: Developer-posture skill for ongoing work. Executes the change's instruction (a development-plan `tl_instruction.md`, the `change_request.md` on a small change, or the `change_design.md` on a change whose design needs no plan) in a fresh execution session — per-task TDD (red/green/refactor), developer standards, verification gates, and a self-owned closing commit, made again over an earlier one when a relaunched run re-closes the change — or, when the chain's context cap is passed with a task left, a pause commit after the last task that landed so a fresh run continues from there, with any part-saved task's failing tests already committed as its red. Repairs incomplete implementation and tests against the resolved contract, including inherited work, until verification passes. Writes new logic in the part that owns it in the product's parts table (docs/SDD.md § 3). External impediments are handled by the deferral contract; the run halts in three cases only. Reads execution type + test command from project.md.
license: MIT
metadata:
  version: "7.3.0"
  category: execution
  risk: safe
---

# Development Implementation

## Purpose

Execute a `tl_instruction.md` produced by `development-plan` — implement each task from failing tests, in controlled per-task TDD cycles, with verification and a self-owned closing commit, or a pause commit when a chain's context cap is passed while a task is still to build.

The instruction is a **pure scaffold**: module responsibilities, behaviours to verify, and hints for complex tasks. It carries no commit choreography and no execution metadata. This skill owns the commit structure (per-task TDD commits, then the closing commit, or a pause commit when a chain's context cap is passed while a task is still to build) and sources execution context from `system/projects/<project>/project.md`. A run that pauses finishes the task it is on and stops there — or, when that task cannot land first, commits its failing tests as its red. The chain starts a fresh run after the last task that landed, and that run's launch prompt says where to start (§ *Which prompt a run reads, and when*, and `prompts/resume.md`).

**Own the finished result, including the work you inherit.** In the build, `prompts/build.md` § *Work and repair* governs implementation, verification and correction. Where a task is deferred, `prompts/deferral.md` § *Deferring a task* governs external impediments; § *When to Stop* governs run-level halts.

The developer's job is **not to transcribe the instruction into code** — it is to critically review what they received and produce a better-implemented result than the scaffold alone prescribes. The developer is the last quality gate before the code lands, exactly as the Tech Lead is the last quality gate before the developer. Improvements are made, and every improvement is logged — same discipline `development-plan` applies to the architect's design.

**Announce at start:** "I'm using the development-implementation skill to execute the `tl_instruction.md`."

## When to Use

- Stage 5 (Developer) of the iteration pipeline — after `development-plan` has produced and committed `tl_instruction.md`, and, when the design's `Publishes text:` line reads `yes`, after `development-content` has committed `change_text.md`.
- Stage 5 on a small change, which has no plan: the chain launches it after passing `red-behaviour` and `content`, with the change's `change_request.md` as its instruction (§ *Which file is the instruction*, *A small change has no plan*).
- Stage 5 on a change whose design needs no plan: the chain launches it after passing `plan`, because the change's `change_design.md` reads `**Needs a plan:** no`, with that design as its instruction (§ *Which file is the instruction*, *A change whose design needs no plan*).
- Auto-invoked in any execution session running a `tl_instruction.md`, whether headless or Docker sandbox.

## Enter the worktree

The upstream stages ran inside an isolated worktree for this change — development-specs created it and landed `change_spec.md` on the branch, development-design and development-plan added `change_design.md` and `tl_instruction.md` there. On a small change the chain created the branch and worktree itself, before this run, and the branch holds no spec, design or plan. None of it is on `main`. This is the **only** stage that writes code, so landing on the wrong branch silently breaks the worktree isolation every upstream stage preserved — entering correctly is not optional.

- **Headless runs (host terminal):** derive the worktree from the **change key** and `cd` into it before reading anything; operate inside it for the whole run.
- **Docker sandbox runs:** the launcher mounts the checked-out branch at `/workdir` — skip this derivation; `$WORKTREE` is `/workdir` and the Docker startup gate (§ *Startup gates*) verifies it.

The **change key** is `<YYYY-MM-DD>_<slug>` — the Tobiishi folder (`journey/tobiishi/<key>/`) / branch name. You know it from the invocation (the change you were asked to execute). If multiple worktrees exist under `<repo>/.worktrees/` and the intended change is ambiguous, ask which one — once.

```bash
# Run this FIRST, from the instance root, before any `cd` — it answers from the CWD.
REPO_ROOT=$(git rev-parse --show-toplevel)        # the INSTANCE repo
WORKTREE="$REPO_ROOT/.worktrees/<key>"
test -d "$WORKTREE" || echo "No worktree for <key> — the upstream stages must run first."
cd "$WORKTREE"
```

If `$WORKTREE` does not exist, **halt** (§ *When to Stop*, first case — no task could land): the upstream stages have not run for this change. Do not create it here and do not fall back to `main`.

**Write `$WORKTREE`'s value down — the absolute path, in your own prose — before you `cd` anywhere.** Two things make the variable alone unsafe. A shell variable does not survive from one command to the next: each command runs in a fresh shell, so `$WORKTREE` in a later command expands to the empty string and `git -C ""` silently means *here*. And for an **external product** this run spends most of itself inside the *product* worktree, which carries a `.worktrees/<key>` of its own on a branch of the same name — so re-deriving from `git rev-parse --show-toplevel` after that `cd` answers with the product worktree and nothing looks wrong. Every `$WORKTREE` below means the instance path you wrote down at entry.

**From here on, `$WORKTREE` is the working root (the CWD):** read every input from `$WORKTREE/` (`tl_instruction.md`, `change_design.md` under `system/projects/<project>/journey/tobiishi/<key>/`), write all code under `$WORKTREE/`, and commit from inside it. The change arc stays on the branch, never `main`. The path is derived from the key alone — identical convention to development-specs Step 4, development-design, development-plan, and `ad-hoc-plan`; nothing is handed between sessions.

**Locate the project.** The orchestrator passes the **project name** `<project>` alongside the change key; the change-work folder (pipeline-side) is `$WORKTREE/system/projects/<project>/journey/tobiishi/<key>/`. The product root is separate (`<name>` below — it may differ from `<project>` and may even be external). The project's code and decision files are **not** assumed to be at the worktree root — a repo may hold more than one project, each owning its own `docs/` and source tree.

**Resolve `PROJECT_DOCS`**, then derive the project root from it. The step resolves it itself, every
run, from the path tool's contract — the one call § *Where each commit goes* makes at entry — and never
composes a product path by hand:

```bash
# From the contract's product_path, product_repo and product_worktree:
#   <sub>        = product_path when it is relative, else product_path relative to product_repo ('.' when the same)
#   PROJECT_DOCS = "<product_worktree>/<sub>/docs"
#     in-repo:  product_worktree is $WORKTREE, so PROJECT_DOCS="$WORKTREE/<sub>/docs"
#     external: product_worktree is the product worktree create_change_worktree.py opened for this change;
#               never the product's primary checkout
PROJECT_ROOT="$(dirname "$PROJECT_DOCS")"                     # e.g. $WORKTREE/<product> or $WORKTREE
```

Do **not** re-derive `PROJECT_DOCS` from any header in the change_spec (the `Project:` header is retired). `<name>` (used throughout below as the project root) is the path from the worktree root to `$PROJECT_ROOT` — `<product>` for the multi-project playground, `.` for a single-project repo. **All code and tests live under `$PROJECT_ROOT/` (the test command is the one exception, § *Execution context* below); every `<name>/docs/<file>` reference resolves to `$PROJECT_DOCS/<file>`** — never the worktree-root `docs/` unless `PROJECT_DOCS` points there.

## Roots and paths

This skill operates across **two roots**, both resolved in **Enter the worktree** above — the same separation `project-*` skills use, rebased onto the change worktree (the same `PROJECT_DOCS` resolution development-design and development-plan use):

| Root | Holds | Where it is |
|---|---|---|
| **pipeline-root** = `$WORKTREE` (the CWD) | `system/projects/<project>/journey/tobiishi/` | `<repo>/.worktrees/<key>` (headless) or `/workdir` (Docker mount) |
| **project-root** = `<name>` = `$PROJECT_ROOT` | `docs/adr/`, code, tests | `$(dirname "$PROJECT_DOCS")` — `$WORKTREE/<product>` (multi-project) or `$WORKTREE` (single-project) |

Every project-side path is qualified with `<name>/`; every pipeline-side path is bare from the CWD (which is `$WORKTREE`).

- **Project-side** (qualified with `<name>/`): `<name>/docs/adr/`, code, tests. Read `docs/adr/` and write all code here. The test command is the one exception: it runs from the root of the product's change worktree, not from `<name>/` — `$WORKTREE` for an in-repo product, the product worktree for an external one (§ *Execution context*).
- **Pipeline-side** (bare from the CWD = `$WORKTREE`): `system/projects/<project>/journey/tobiishi/<key>/{tl_instruction,change_design}.md`.

If `PROJECT_DOCS` is unresolved (the `project.md` resolution above yields nothing) and `<name>` cannot be derived from the instruction's `## Project layout` top directory, **halt** (§ *When to Stop*, first case), and in an interactive session ask for the project root — do not guess.

## Where each commit goes

A change's product is either **in-repo** (code inside `$WORKTREE`) or **external** (code in its own git
repo). Which it is, and which repo takes which commit, is not read by hand — ask the path tool once, at
entry, after writing `$WORKTREE` down:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/development_path.py" resolve --format json \
  --worktree "$WORKTREE" --project <project> --key <key>
```

It reads `Product path:` from `project.md` (the single source) and returns, among the rest,
`code_worktree` and `pipeline_worktree`, and the `product_path`, `product_repo` and `product_worktree`
that `PROJECT_DOCS` above is built from. A non-zero exit is a halt (§ *When to Stop*), with the tool's
`message` in the report.

- **Code commits → `code_worktree`.** It is the worktree `$PROJECT_ROOT` sits in. For an external
  product that is the **product** worktree (the contract's `product_worktree`, where `PROJECT_DOCS` above
  sits): `cd` there for the per-task TDD cycles so
  `test-driven-development`'s commits land on the **product** branch.
- **Pipeline commits → `pipeline_worktree`** — the instance worktree, `$WORKTREE`. The closing commit is
  one: its `--repo` is the instance worktree you wrote down at entry, and for an external product it is
  **not** the `--repo` every per-task commit of this run carried.

For an in-repo product the two are one path — a single repo, CWD stays `$WORKTREE`, nothing differs.
For an external product they are two repos, and that is the whole difference. A write into a third repository is neither kind of commit: in the build, `prompts/build.md` § *A write into another repository* governs it.

**For an external product (the contract's `code_worktree` apart from its `pipeline_worktree`, § *Where each commit goes*):** `<name>/` = `$PROJECT_ROOT` sits inside the **product** worktree, a separate git repo. Do the per-task TDD work with that worktree as the working dir so the red/green/refactor commits land on the **product** branch (`git -C $PROJECT_ROOT`); the closing commit (§ *Commit forms*, *The closing commit*) stays on the **instance** branch (`git -C $WORKTREE`) — a different `--repo` value from every per-task commit you just made. For an in-repo product the two are the same repo — no difference.

## Which file is the instruction

**A small change has no plan.** A change whose `change_request.md` reads `**Lane:** small`, read as
`<CORE>/doctrine/flow/development_flow.md` § *The small lane* says the line is read, has no
`tl_instruction.md`, `change_design.md` or `change_spec.md`, because the small lane writes none of
them. The absence of the three is never a halt. Its `change_request.md` **Request** is the
instruction. The request settles the result or names mechanical work, and this run builds that and
nothing more. The startup gate that checks the `tl_instruction.md` path checks the `change_request.md` path in
its place, and `prompts/review.md` Step 1 reads the request in place of the three. A small change has no tasks, so no
commit subject names one, and `prompts/build.md` Step 2 builds the request's edit as one piece of work. No red commit is
owed: clause 1 of the small lane has the request settle the result or name mechanical work. Where the
request gives cases and a test, the run writes that test with the change and checks the result by it;
for a rule, mechanical work or a document, the run checks the result by the diff and by the existing
tests that reach it, run narrower than the whole suite. Developer Review Notes record each
divergence from the request, and each how a test, check, CI or build request left open that this run
settled — the mechanism, the default or the name — for Stage 7 to review. The run closes with the same closing marker, carrying the same declared
lines, as on every change (§ *Commit forms*, *The closing commit*).

**A change whose design needs no plan.** A full-lane change whose `change_design.md` reads
`**Needs a plan:** no` has no `tl_instruction.md`, because the chain passed the plan step and no
seat writes one. The absence of `tl_instruction.md` is never a halt on such a change. Its
`change_design.md` is the instruction, everywhere this skill takes `tl_instruction.md`. The headless
startup gate 4 checks the `change_design.md` path in place of the `tl_instruction.md` path, and so does
the Docker startup gate 3. `prompts/review.md` Step 1 reads `change_design.md` and `change_spec.md`. The design names no
`### Task <N>`, so `prompts/build.md` Step 2 builds the design's §2 to §5 as one piece of work, red then green against
the rows of its § 5, and no commit subject names a task. Developer Review Notes record each divergence
from the design. The design's `## Records this change makes false` is read where a plan's
`## Corrections owed while there` would be. A `Deferred:` line on such a change names a task the
design does not hold, so `development-code-integrity` stops on it (its § *Deferrals*, check 1). A
block that stops the work ends the run the way a plan whose every task is blocked does
(§ *When to Stop*). The run closes with the same closing marker, carrying the same declared lines, as
on every change (§ *Commit forms*, *The closing commit*).

## Execution context

From `system/projects/<project>/project.md` — the card is the execution context's owner — extract:

| What to extract | Source |
|---|---|
| Execution type (`headless` \| `Docker sandbox`) | `system/projects/<project>/project.md` `Execution type:` |
| Test command (the whole suite, which the chain's close step runs once, after the security step, and this run never runs; a task's narrower run of its runner goes from the product's change worktree root — `$WORKTREE` in-repo, the product worktree for an external product — never from `<name>/`) | `system/projects/<project>/project.md` `Test command:` |
| Unit-tier command, in a change with planned tasks (run from the same directory as the test command) | the gate tool's `unit-tier` call, below — never the card's line read by hand |

Execution type and the test command come from `system/projects/<project>/project.md` — never from `tl_instruction.md`, which no longer carries them, and never from the decision log, which does not hold them.

**The unit-tier command is read once, through the gate tool.** In a change with planned tasks (`tl_instruction.md` holds tasks), make this call once in the run, before the first task, and keep what it printed for the whole run (`<CORE>/prompts/gate_suite.md` § *The unit-tier command — what a task runs*):

```sh
"<CORE>/tools/locked_python.sh" "<CORE>/tools/gate_suite.py" unit-tier \
  --worktree "<instance change worktree>" --project "<project>" \
  > "<output file>" 2> "<error file>"
```

Exit `0` means the card names a unit-tier command, and the output file holds it on one line. `prompts/build.md` Step 2 then runs it for every suite run a task makes (`prompts/landing.md` § *A task's suite runs, on a card that names a unit-tier command*). Any other exit leaves every task as `prompts/build.md` Step 2's lanes give it, and halts nothing. A change whose design needs no plan makes no call.

Execution context always resolves from `system/projects/<project>/project.md`, so a project with no `docs/` at all is unaffected. Halt only if the card carries no execution context:

> "Execution context unresolvable — `system/projects/<project>/project.md` provides no Execution type + Test command."

The working root is resolved in **Enter the worktree** above: for **headless** runs this skill derives `$WORKTREE` from the change key and `cd`s into the worktree development-specs already created; for **Docker** runs the launcher mounts the checked-out branch at `/workdir`. This skill never *creates* worktrees, symlinks venvs, or mounts repos — headless enters an existing worktree, Docker uses the existing mount. The startup gates (§ *Startup gates*) confirm the working root is the change branch before any code is written.

## Workflow

1. Enter the worktree (headless: derive `$WORKTREE` + `cd`; Docker: confirm the `/workdir` mount), then run the startup gates for the execution type (verify branch + toplevel); load + read `tl_instruction.md` (on a small change, `change_request.md`; on a change whose design needs no plan, `change_design.md`; § *Which file is the instruction*)
2. Per task: red commit → green commit → optional refactor commit — or, for a no-test structural task, a review-verified task, an already-green task, a red-at-baseline task or a `Behaviour: preserving` relocation, one plain commit (developer commits as it goes)
3. Close — the self-owned closing commit, which carries a `Deferred:` line for every task deferred along the way, and is made again when the branch already carries one (`prompts/close.md` § *A re-close makes a new marker*). Or, when the context cap's notice arrives while a task is still to build, finish the task in progress, make the pause commit, and end (§ *Which prompt a run reads, and when*, and `prompts/pause.md` § *Pausing at the context cap*). Or, when the change cannot be built as its spec and plan state without a change to one of QA's scenarios, leave an ask of QA's step and end, with no commit after it (`prompts/ask_qa.md` § *Asking QA to change its scenarios*). Or, in the three halt cases only, a `halt_report.md` and no marker (§ *When to Stop*)

## Which prompt a run reads, and when

Each phase of a run has its own prompt under `prompts/`. A run reads a prompt when it enters that
phase, and reads only the prompts of the phases it enters. **A run opens no prompt of a phase it has
not entered, by any tool, a shell command included.** It enters a phase at the point the table below
gives that phase's prompt, by being in the state that row names, and not before. A prompt opened
earlier is a prompt of a phase not entered, even when the run reaches that point later. Opening a
prompt is any call that takes in any part of its content: the whole file, a range of its lines, its
first or last lines, the lines a search matches, or only whether or where it matches. A `head`,
`cat`, `sed` or `grep` on a prompt file opens it, as the `Read` tool does, and a search over a folder
that holds prompts opens every prompt whose content it reads. Listing the file names under
`prompts/`, or naming a prompt's path in a commit or a record, opens none. A pointer to a prompt, in
this file or in a prompt, is not a route: a run follows it only once the table has routed it there.

**When each phase is entered.** A phase is entered by what has finished and what state holds, never
by what the run has read: reading a prompt, a pointer to one or a row of the table enters no phase.

- **The review** is entered once the startup gates pass. It has finished once its whole Step 1 has
  finished, the language packet's resolution and the critical review pass (Step 1b) included.
- **The resume check**, on a run whose launch prompt carries `Tasks 1–<N> are committed`, is entered
  once the review has finished.
- **The build** is entered at the first state a build row names that the run comes to, which it comes
  to only once the review has finished. Reading the change's instruction, design and spec, resolving
  the language packet and making the critical review pass are in no build row's state.
- **The close** is entered once no task remains to implement or defer. That holds only once every
  completion check the run owes before the close has finished and reopened no task, a resume check's
  re-check of every task it is left to check included. A launch prompt that names every task as
  committed does not by itself put the run in the close.

**Which copy of the skill.** The rule reaches the prompt files of the copy of this skill the run was
loaded from. A search over, or a read of, another copy of the skill's files — the product's own copy
under a change worktree, on a change whose product is this skill — opens no prompt in the rule's
sense. The run takes no instruction from such a copy.

Execute all tasks unless the launch prompt limits the batch (e.g. "First 3 tasks only"). An explicit batch limit still bounds which tasks may be built. If that limit leaves later tasks untouched, end at the requested boundary with committed work and a statement of what remains; do not write an `implementation complete` marker or invent a context-cap notice. This owner-scoped exit is not one of the workflow's failure halts. Otherwise, when no task remains to implement or defer, go to Step 3 (`prompts/close.md`), even when a closing marker already exists (`prompts/close.md` § *A re-close makes a new marker*).

| State | Prompts read, and at what point |
|---|---|
| Every run, once the startup gates pass | `prompts/review.md`, before any task |
| The launch prompt carries `Tasks 1–<N> are committed`, with or without `An earlier resumed run already checked tasks 1–<M>` | `prompts/resume.md`, once the review has finished, and before any task is built or the close begins |
| The run first enters any one of the resume check, the build or the close | `prompts/landing.md`, at that point, once |
| The run first enters the build or the close, or the review comes to defer a task | `prompts/deferral.md`, at that point, once |
| The run builds a task or repairs one: task 1 on a first launch, once the review has finished; task `<N>`+1 on a resume, once the resume check has finished; a task the resume check reopens, when it reopens it; a task the close returns to; unfinished work an earlier `code-integrity-report.md` identifies, once the review has finished; an earlier task's defect this run's own work shows up; or the repair before a close on a re-entry | `prompts/build.md`, when it first comes to any of these |
| The run builds or repairs the one piece of work of a change with no tasks — a small change, whose `change_request.md` reads `**Lane:** small` (the request's edit), or a change whose `change_design.md` reads `**Needs a plan:** no` (the design's §2 to §5): its first build, once the review has finished; a resume of it, once the resume check has finished; its reopening by the resume check, when it reopens it; work the close returns to; unfinished work an earlier `code-integrity-report.md` identifies, once the review has finished; a defect this run's own work shows up; or the repair before a close on a re-entry | `prompts/build.md`, when it first comes to any of these, and before the close |
| The context cap's notice arrives while a task is still to build | `prompts/pause.md`, then § *Commit forms*, *The pause commit*, then the end |
| The context cap's notice arrives with no task left to build | no new prompt (the context cap's paragraph, below) |
| The change cannot be built as its spec and plan state without a change to one of QA's scenarios, or, on a change carrying QA's no-reach record, the run finds a behaviour the recorded way in does reach | `prompts/ask_qa.md`, then the end |
| The owner's explicit batch limit is reached | no new prompt (the batch limit's sentences, above) |
| No task remains to implement or defer (the close's entry, above) | `prompts/close.md` |
| A halt | no new prompt: § *When to Stop*, and the halt read-back in § *Exit*. A halt at the startup gates or at entry reads no prompt at all |

When a chain runs this skill it may set a context cap, and a hook reports once the session's current context is over it. The notice arrives after a Bash call and names the size and the cap. **It is a pause, not a stop, and it pauses only while a task is still to build.** Once every task has landed or been deferred, what is left is the close, and on a re-entry (a re-close, a return from QA) the repair before it. A pause then could name no later task, so it can never be progress, and the chain halts a pause that names no later task than the one before it. The chain launches such a run with no cap. If the notice arrives anyway, because this run landed the last task and the notice came after it, finish what is left, close (`prompts/close.md` Step 3) and make no pause commit.

## Startup gates

1. **Enter the worktree, then run the startup gates for the execution type** (below) before anything else — headless derives `$WORKTREE` from the change key and `cd`s in (per **Enter the worktree**) then verifies the entry landed; Docker confirms the `/workdir` mount. Both end on the change branch, in the worktree, never the primary checkout / `main`.

**Headless startup gates** (when `system/projects/<project>/project.md` execution type is `headless`):

You entered the worktree in **Enter the worktree** above (`cd "$WORKTREE"`). These gates confirm the entry actually landed on the change branch before any code is written — this is the only stage that writes code, so a wrong branch silently breaks the worktree isolation every upstream stage preserved; the gate is mandatory, not advisory.

1. The change branch is `<key>` — the folder name holding `tl_instruction.md`, or `change_design.md` on a change whose design needs no plan (`system/projects/<project>/journey/tobiishi/<key>/`), identical to the worktree path suffix (`<repo>/.worktrees/<key>`) by the worktree convention.
2. From the CWD (now `$WORKTREE`), `git branch --show-current` must equal `<key>` — if it prints the default branch (`main` / `master`) or any other branch, **halt** (no task could land). A mismatch means the `cd` did not land in the change worktree (e.g. `$WORKTREE` was missing and the enter was skipped); do not write a line of code.
3. `git rev-parse --show-toplevel` must be the worktree (`…/.worktrees/<key>`), not the primary checkout — if it is the primary checkout, **halt**: the session is not inside the worktree. For an external product this is not enough on its own: the product repo carries a `.worktrees/<key>` on a branch of the same name, so gates 2 and 3 pass inside *either* repo. Gate 4 is what tells them apart.
4. The `tl_instruction.md` path must resolve (`ls system/projects/<project>/journey/tobiishi/<key>/tl_instruction.md`) — if not, halt. It resolves only in the **instance** worktree, so this gate is also the proof that `$WORKTREE` is the instance one and not the product's namesake. On a change whose design needs no plan, the path checked is `system/projects/<project>/journey/tobiishi/<key>/change_design.md`, which also resolves only in the instance worktree.
5. Do **not** run `git worktree add` — development-specs created the worktree; this skill only enters it.

**Docker startup gates** (when `system/projects/<project>/project.md` execution type is `Docker sandbox`):
1. `pwd` must print `/workdir` — if not, halt
2. `git branch --show-current` must match the branch the launcher checked out — if not, halt
3. The `tl_instruction.md` path from the launch prompt must resolve (`ls <path>`), or, on a change whose design needs no plan, the `change_design.md` path — if not, halt
4. Do **not** run `git worktree add` — the repo is already mounted
5. Read `## Project layout` and create every listed directory and `__init__.py` (under `<name>/`) before starting tasks. If `## Project layout` is absent, derive directories from each task's path annotation and create missing `__init__.py` files before that task's first implementation step.

## Commit forms

### A task's commits

Commit per task — one logical unit per commit. Intermediate units may be saved with `— in-progress`; they do not earn a landing subject until the whole task passes the completion check. **A commit that saves a TDD-lane task's failing tests, and no code that makes them pass, is its red: its suffix is `— red`, whatever made you save it — the red step, a pause, or a save partway through.** `— in-progress` is for work after the task's red commit. The chain counts only a `— red` subject as the red, and a red saved under another suffix halts the finished change (`missing-red-commit`).

**An inherited task whose red was saved under another suffix gets the saved-red note, never a rewrite.** Before you build on a task an earlier run started, read its per-task commits; Step 3's check (§ *Ask the chain before the marker is committed*) finds any task this misses, before every marker. When none ends `— red` and one of them holds the task's failing tests and no code that makes them pass, write in `Developer Review Notes`, on one line in exactly this form: `- Task N red saved as <short SHA> — <the tests it holds, and why they failed there>`, the template line in § *The closing commit*. Never amend, reword or re-commit it. The chain counts the commit as the task's red only if it is a commit of that task, has no landing suffix, is older than the task's landing, and has a pause commit of this change between it and the landing — the note is for a red an earlier run saved, and a run cannot write one for its own commit. A commit that does not hold the failing tests gets no note: the task has no red, and you record that as a divergence (`prompts/review.md` Step 1b).

**On a card that names a unit-tier command, a landing commit names its task's suite runs.** Its body carries one bare line per suite run the task made since its last landing commit, or since it began, in the order the runs were made:

```
Gate command: <the command that run issued, verbatim>
```

A task whose gate ran once carries one line. A preserving relocation carries one for its baseline-green run and one for each run after it. A gate run again after a repair adds one line for that run. A task that lands twice, green and then refactor, names the runs before the green in the green commit and the runs between the two in the refactor commit. That includes the green and refactor commits `test-driven-development` writes: hand it the lines with the task's assertions. A commit with any other suffix carries no such line, and its runs are named in the task's next landing commit. Note those runs in that commit's body, in words that do not begin `Gate command:`, so the landing commit can name them. On a card that names no unit-tier command, no commit carries a `Gate command:` line.

**The on-disk landing signal is the subject.** The chain's resume, `development-code-integrity`'s check 2 and the seal's check 2 read `developer: task <N> <slug>` (or `developer: task-<N> <slug>`) with no ` — ` suffix, or a final suffix exactly `green` or `refactor`. Every other suffix, including `red`, `in-progress` and `deferred`, is non-landing. This signal locates work for review; it is not evidence that the completion check passed.

### The pause commit

2. Make the **pause commit**, an empty commit made exactly the way Step 3's marker (§ *The closing commit*) is made: through the builder, with the instance worktree as `--repo`, `--allow-empty`, the same `--actor developer`, `--skill development-implementation` and `--reasoning-effort`. Pass `--reasoning-effort` exactly as the run's bootstrap names the level, and omit it when the bootstrap names none (`<CORE>/doctrine/governance/commit_via_builder.md` item 7).
   - **Subject:** `developer: <key> — implementation paused after task <N>`, where `<N>` is the last task that **landed** — never a task you saved part of, because the chain relaunches at the task after `<N>`. The subject must never contain `implementation complete`. The chain reads that phrase as the closing marker, and the seal would take a paused run as finished.
   - **Body:** the run's record so far, in Step 3's shape (§ *The closing commit*): the `Language resolution:` block under one plain heading (§ *The closing commit*, **One language block**), the `Step 1b review:` block, and the `Developer Review Notes` for the tasks done, and the `Deferred:` lines so far, as bare lines. Leave out the `Skills run this session:` checklist, which belongs to the closing marker only.
3. Read it back with `git -C "<instance-repo>/.worktrees/<key>" log -1 --format=%s`. The newest subject must be `developer: <key> — implementation paused after task <N>`. An inherited closing marker remains in history; this run must not write a new one while pausing. That is not § *Exit*'s test, which looks for the marker. If the pause commit is missing, it went to the wrong repo: remake it through the builder with the instance worktree as `--repo`, and read it back again.
4. Check that the trees are clean: `git -C "<instance-repo>/.worktrees/<key>" status`, and for an external product `git -C $PROJECT_ROOT status` too. Then end the run.

### The closing commit

1. Make the closing commit. This skill owns the closing commit — its subject, body, and skills-run checklist are defined here, not read from the instruction. The per-task code is already committed, so this is an **empty marker commit** whose body carries the run's whole record — the `Language resolution:`, the `Step 1b review:`, the `Deferred:` lines and the `Developer Review Notes` — the developer-stage audit record the architect reads downstream. The change is identified by its Tobiishi `<key>` (the branch / folder name), not an issue number.

**One language block.** The marker carries one `Language resolution:` block under one plain heading, and so does every pause commit. Write no second heading, and no label between the words and the colon (`Language resolution (tasks 1 to 3):`). `development-audit` counts one block's concerns against the packet's list, and a second block is a second roll-call to reconcile.

**The seal refuses a branch that does not carry it.** `tobiishi-seal` § Step 1 halts
`missing-implementation-marker` rather than sealing a change whose developer stage left no record on
the branch. Skipping this commit does not cost the run a formality — it stops the change from
landing, and it is caught by a `git log` over the branch rather than by anything this run says about
itself. It has been skipped: on one change the per-task bodies in the product repository held the
substance while the instance branch carried nothing from the developer at all.

**It is not usually skipped — it is misaddressed, and twice now by the same hand.** That change made
its marker; it made it with the *product* worktree's `--repo`, the value its per-task commits had
carried all run. It happened again on 2026-09-17, on a satellite change with an external
product: nine builder calls, the ninth carrying the
eighth's `--repo`, the marker on the product branch, the instance branch holding `specs`, `design` and
`plan` and nothing from the developer — and `change` halted at `implementation` on a step
that had in fact finished its work. Nothing in that run was in a position to notice: the commit
succeeded where it was pointed, and both working trees were clean at exit. The prose above was already
here both times. What was missing was a run that reads its own marker back, which is why § Exit below
requires one.

Commit it through the shared builder — read `<CORE>/doctrine/governance/commit_via_builder.md` and supply its variables: `<repo>` = **the instance worktree**, written out as the absolute path you recorded at entry (`<instance-repo>/.worktrees/<key>`) — never `git rev-parse --show-toplevel` re-run from wherever you are now, and never a bare `$WORKTREE`, which by this point in the run expands to nothing. **For an external product this is deliberately not the `--repo` your per-task commits carried**: those went to the product worktree, and reusing that value puts the marker in the product repo, where neither `change` nor `tobiishi-seal` looks. **Nothing staged** plus `--allow-empty` (the empty-marker case the recipe notes; a `deferred_decisions.md` this run wrote was committed when it was written, `prompts/review.md` Step 1b's packet row), **`--actor developer`** (the agent `launcher.md` launches this skill as — name it, never derive it), **`--skill development-implementation`** (this skill's own name, so the closing marker's `Skill-Version:` records what produced the implementation — provenance is explicit-only now, no longer derived from the actor), **`--reasoning-effort`**, and the subject + body below. Never hand-write `git commit` or a trailer.

- **Subject:** `developer: <key> — implementation complete`
- **Body:**

```
Deferred: task <N> — <the blocked case> — <record>            # one bare line per blocked task; a run with no deferral writes none
Deferred: task <N> — depends on task <M> — <record>           # one bare line per dependent task

Language resolution:                          # NEVER omitted — see `prompts/review.md` Step 1 sub-step 3; one plain heading, after pauses too (`prompts/close.md` Step 3)
- <language | none> — <declared in project.md | inferred from file extensions | none — <why no language resolved>>, chain step <n>
- <the packet opened, and every concern its `README.md` routes | no packet for this language — proceeded on the floor>   # the roll-call is the README's list, not the run's — see `prompts/review.md` Step 1 sub-step 3
- <concern file>:<line> — "<the clause, verbatim>" → <what the code does, at the <file>:<line> this change wrote | under the clause's own words: "<the exception, quoted from the same clause>", <what the code does> | diverged: <what the code does instead>, <why>>   # one line per clause the implementation turned on; a concern file that bore on nothing this change wrote or ran says so; absent only when there was no packet
- <concern> → the floor — <what bore on this change | nothing this change wrote or ran>   # only for a concern the router sends to the floor; a named owner outside the packet is a file, and takes the clause line above

Step 1b review:                               # NEVER omitted — see `prompts/review.md` Step 1b
- Design coverage: <the instruction covers change_design.md | omits <what>, and I <what I did>>
- Task N — edges derived from its stated responsibility: <edge> → <covered by test_x | added as test_y | out of scope, <why>>   # one line per task with a gate subsection; "none beyond the listed behaviours, because <why>" is the zero form
- Cases added beyond the instruction: <n>   # over the whole change after a pause or on a re-close (`prompts/close.md` Step 3)
- Instruction cases not delivered: <n> — <case the instruction named>: <the whole case, or the stated assertion missing from it> — <why>   # NEVER omitted; `0` is the legal and usual answer; a named case missing a stated assertion counts; over the whole change, a carried record's cases included (`prompts/close.md` Step 3)
- Task N placement: <each piece of new logic> → <its owning part>, <already in place | written there instead of <file> | left in <file>, <why>> | no new logic | no owning part | no parts table   # one line per task; NEVER omitted

Developer Review Notes (vs tl_instruction.md):   # on a change whose design needs no plan: Developer Review Notes (vs change_design.md):
- <divergence / improvement> — <reason>
- Task N blocked — command: <the command run>; returned: <what it returned>; proposed fix (not applied): <optional>    # required per blocked task
- Task N review (lane c) — <deliverable>: <verdict read off the diff>    # required per review-verified task
- Task N no red (lane d) — <why a red phase was impossible>, <confirmed | the plan's reason did not hold: ...>    # required per already-green task
- Task N red at baseline (lane f) — <the listed tests, red before and green after>, <confirmed | the plan's reason did not hold: ...>    # required per red-at-baseline task
- Task N red saved as <short SHA> — <the tests it holds, and why they failed there>    # required per inherited task whose red commit carries another suffix
- Task N gate narrowed — the plan's gate was the whole Test command:; ran <what was run> instead    # required per task whose gate named the card's whole Test command:, on a card that names no unit-tier command
- Task N gate replaced — the plan's gate was <what it named>; ran the unit-tier command instead    # required per task whose gate named another command, on a run whose unit-tier call printed one (`prompts/landing.md`)
- I-<n> — before: "<quoted text at its before-place>"; after: "<quoted text at its after-place>"    # required per invariant on a preserving change to a product with no code
- Rule discrimination (task N) — <rule>: <case> flips red→green when this rule alone lands    # required per task landing more than one rule at one entry point; <rule>: no case discriminates it — <added test_x | why none can exist>

Skills run this session:
- <[x] test-driven-development (tasks <numbers>) | none — no TDD task ran>
```

The builder derives `Role:` from `--actor` and lays down the full trailer block (directional topmost + Role + Surface + Co-Authored-By) in canonical order. **Resolve the `<directional>` once at the start of the session** (before the first task) — with a station open, `Shukuba: <YYYY-MM-DD>_<slug> — progress: <how>` if the commit advances it, `— aside: <why>` if not; with none open, `Finish-line: <project> — progress: <how>`; never `Shukuba: none`, which doctrine retired — and reuse it across the session's commits, the closing one included. The per-task red/green/refactor commits are ordinary commits you make yourself, through the same builder with `--actor developer` and `--reasoning-effort`, and carry that same `Shukuba:` trailer per `<CORE>/doctrine/governance/commit_format.md`.

The `Deferred:` lines are bare lines with no trailing comment, because the chain, `development-code-integrity` and the seal read the whole line and match it by its prefix. `<record>` is the repository-relative path of the record whose owner can make the fix, optionally followed by `§ <section>` — any file on the branch whose owner is not the developer, such as the change's `change_spec.md`, `change_design.md` or `tl_instruction.md`, a product document, a doctrine file or a seed.

The `Developer Review Notes` block is the developer's analog of `development-plan`'s `## TL Review Notes`: it tells the architect what changed vs the instruction and why. Examples: `test_<edge_case> added to Task 2 — implied by the responsibility but absent from the behaviours`; `status string → Status enum — closed value set`; `Task 4 implemented before Task 5 — Task 5 imports it`.

#### Ask the chain before the marker is committed

**Before the builder call, ask the chain the verdict it will give this marker.** Write the body to its
`--body-file` first, then run, from anywhere:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/chain_development.py" --check-commit-shape <key> \
  --instance-root "<instance-repo>" --project <project> --draft-body "<the body file, absolute>"
```

`<instance-repo>` is the main checkout — the `instance_repo` that `development_path.py resolve` gave
you at entry, the folder whose `.worktrees/<key>` is `$WORKTREE` — never `$WORKTREE` itself. The check
reads the product path off the card the way the chain's launcher does, so there is nothing to resolve
by hand. It prints `commit shape: ok`, or the verdict the chain would halt on, in the chain's own
words: `missing-red-commit — task <N>[, task <M>…]`. It is the chain's verdict function, asked of the
body you are about to commit, so a task it names is a task the chain will refuse, whatever path led
here — a re-close that built nothing included. A root that holds no worktree for the key, a card with
no `Product path:`, or a product repo with no commits of the key is refused with exit 2 and a line
naming which: correct the argument and ask again. **`ok` covers the commit shape only** — the language block is still yours to get right, by Step 3 (`prompts/close.md`).

For each task it names, read that task's per-task commits, and change the body file:

- one of them holds the task's failing tests and no code that makes them pass → the saved-red note
  (§ *A task's commits*, the commit-per-task rule), in exactly its form, in place of any account of it
  in other words;
- its red phase could not go red → the re-lane note for lane d or lane f (the template lines `Task N no red (lane d)` and `Task N red at baseline (lane f)` in § *The closing commit*);
- neither → the task has no red. Record that in `Developer Review Notes` as a divergence (`prompts/review.md` Step 1b) and
  commit; the chain halting on it is the true answer.

Then ask again. Commit once the answer names no task you can still account for. `unreadable-plan`,
past the argument checks above, means the branch's `tl_instruction.md` cannot be read as a plan; the
chain, reading the same file, halts on it too, so record it in `Developer Review Notes` and commit.

#### Exit — read the marker back, then check the trees

**Read the marker back where the chain will look for it, before anything else at exit.** The builder
exiting 0 says the commit landed *somewhere*; it says nothing about which repo, and that is the one
thing this step gets wrong. Run, against the instance worktree path you wrote down at entry:

```bash
git -C "<instance-repo>/.worktrees/<key>" log main..<key> --format=%s
```

The output **must** contain `developer: <key> — implementation complete`. **On a re-close, that is not enough,** because the superseded marker already satisfies it. There, `git -C "<instance-repo>/.worktrees/<key>" log -1 main..<key> --grep='<key> — implementation complete' --format='%H'` must print a SHA other than the superseded marker's. If it does not, the marker
went to the wrong repo — find it (`git -C $PROJECT_ROOT log main..<key> --format=%s`), remake it
through the builder with the instance worktree as `--repo`, and run this read-back again before you
exit. This is the same question, asked of the same repository, that `<CORE>/tools/chain_development.py`
(`DiskReader.marker_commit`) and `tobiishi-seal` § Step 1 each ask — they run it against the instance
repo's primary checkout rather than its worktree, and a linked worktree shares that repo's refs, so
either path answers identically. Both halt on an empty answer, so a read-back that comes up empty here
is the halt they would raise, met while there is still a session able to fix it.

**A halt reads back its report instead of a marker.** A run that halts (§ *When to Stop*) writes `system/projects/<project>/journey/tobiishi/<key>/halt_report.md`, commits it on the instance branch through the builder with the instance worktree as `--repo` and with `--reasoning-effort` (subject `developer: <key> — implementation halted`), and makes no `implementation complete` commit. Read it back with `git -C "<instance-repo>/.worktrees/<key>" log main..<key> --format=%s -- system/projects/<project>/journey/tobiishi/<key>/halt_report.md`: it must print the halt commit, and the branch must hold no `implementation complete` subject. On a re-close, the check is for no `implementation complete` subject newer than the superseded marker: the same `log -1 … --grep='<key> — implementation complete' --format='%H'` must still print the superseded SHA. The superseded marker stays on the branch, so the chain still reads it, and the halt report is the record that says the re-close did not land.

Then run `git -C "<instance-repo>/.worktrees/<key>" status` — and, for an external product, `git -C $PROJECT_ROOT status` too, since its code sits in the product worktree — and verify each working tree is clean. A dirty tree at skill exit is an error.

**No routing.** This skill writes no queue or inbox — the per-role pipeline mailboxes are retired and handoff is folder-derived (`<CORE>/doctrine/flow/folder_state_handoff.md`). It produces code and its closing marker — or, on a halt, a `halt_report.md` — and returns its step-outcome message (`step_outcome_contract.md`); the chain sequences the next stage from the folder. The front-door inbox item is closed by `tobiishi-seal` at the end of the run, not here.

## When to Stop

In the build, task-level repair is governed by `prompts/build.md` § *Work and repair*; where a task is deferred, deferral is governed by `prompts/deferral.md` § *Deferring a task*.

**The run halts in exactly three cases**, and only these:

1. **No task could land.** Each deferral must satisfy `prompts/deferral.md` § *Deferring a task*'s (a write into another repository, in the build, defers as its own § says) recovery and evidence requirement; an all-deferred batch does not waive it. That includes a stop before any task starts — a failed startup gate, a missing `tl_instruction.md`, an execution context or `<name>` that cannot be resolved, a Step 1 concern that blocks every task — and a run in which every task ended deferred.
2. **The preserving lane's baseline is red beyond what the task names** — a red test the `#### Invariant gate` does not list on a `Red at baseline:` line, or a listed test already green. On a product with no code: an invariant not stated at its before-place.
3. **A reclassification event** — a previously-green test goes red during a `Behaviour: preserving` relocation, or on a product with no code an invariant is not stated at its after-place, or is stated twice. The move disturbed an internal path, and the "preserving" classification was wrong. Never edit a test to make it pass.

**A halt writes `halt_report.md`** into the change folder on the branch, commits it through the builder, and makes no `implementation complete` commit (§ *Exit*). The context cap's pause is not a halt. An ask of QA's step is not a halt either (`prompts/ask_qa.md` § *Asking QA to change its scenarios*).

**A record names no machine.** No line this skill writes into a record names the home folder or the login name of the machine it runs on, or the repository's own `<owner>/<name>` address. Terminal output pasted into a record, and the commands an evidence line quotes, are the cases to look at first. The rule, with the placeholders to write instead, is `<CORE>/doctrine/governance/records_name_no_machine.md`. The pre-commit hook refuses a commit that adds such a line. The absolute `$WORKTREE` this run writes down at entry stays in its own prose and goes into no record.

**Document the blocker clearly in the session output, and do not guess.**

## Remember

- Review `tl_instruction.md` critically before starting
- Source execution type + test command from `system/projects/<project>/project.md`, never from the instruction
- Don't skip verifications
- Invoke skills at the exact moment they fire — not as a preamble
- In the build, apply `prompts/build.md` § *Work and repair*, and where a task is deferred, `prompts/deferral.md` § *Deferring a task*; run-level halts are owned by § *When to Stop*.
- Always work in the correct directory: for headless runs derive `$WORKTREE` from the change key and `cd` in (development-specs created the worktree — never create it here), `/workdir` for Docker — never on main. The Step 1 enter + startup gate (§ *Startup gates*) enforces this per execution type; do not start tasks until it passes

## Integration

**Input from:**
- `development-plan` — produces the `tl_instruction.md` this skill executes
- `development-design` — produces `change_design.md`; see `prompts/review.md` § *Inputs*
- `development-specs` — produces `change_spec.md`; see `prompts/review.md` § *Inputs*

**Skills invoked during execution:**
- `test-driven-development` — `prompts/build.md` Step 2, full TDD cycle per task (owns red/green/refactor commits)
- `source-driven-development` — `prompts/build.md` Step 2, inside the TDD cycle when touching unfamiliar libraries or APIs
- `debugging-and-error-recovery` — `prompts/build.md` Step 2, if tests or verifications fail unexpectedly

## Critical Rules

- **Task completion and external impediments:** in the build, `prompts/build.md` § *Work and repair*; from the first of the resume check, the build or the close, `prompts/landing.md` § *A landing commit*; where a task is deferred, `prompts/deferral.md` § *Deferring a task*. Run-level halts: § *When to Stop*.
- **The instruction carries no commit choreography.** Per-task commits come from `test-driven-development`; the closing commit is owned by this skill. Do not look for `## Commit 1/2/N` sections in the instruction — development-plan does not write them. **On a TDD-lane task (lane e), a commit instruction the plan wrote anyway is not one you follow.** A task the plan says lands as *one commit* or *a single commit* still lands as a red commit and then a green one — a red commit is not a green point, and the chain halts a TDD-lane task with no red commit (`missing-red-commit`). Log the instruction you set aside in `Developer Review Notes` as a divergence.
- **A task's failing tests are saved under `— red`, whatever the reason for the save.** A pause or a save partway through is no reason for `— in-progress`, which is for work after the red. A red an earlier run saved under another suffix gets the saved-red note in `Developer Review Notes`, never a rewrite (§ *Commit forms*, *A task's commits*, the commit-per-task rule).
- **Two roots — qualify every path, both resolved from `$WORKTREE`.** Pipeline-side artifacts (`system/...`) are bare from the CWD (= `$WORKTREE`); project-side artifacts (`docs/adr/`, code, tests) are under `<name>/` = `$PROJECT_ROOT` = `$(dirname "$PROJECT_DOCS")`, where `PROJECT_DOCS` is resolved from `project.md` `Product path:` — the same resolution development-design and development-plan use, never a separate repo or an invocation-context path. If `<name>` cannot be derived, halt, and in an interactive session ask.
- **Code commits target the product's repo, pipeline commits target the instance (the path tool).** Ask `<CORE>/tools/development_path.py resolve` at entry (§ *Where each commit goes*): code → its `code_worktree`, pipeline → its `pipeline_worktree`. The contract is one line: **code → `git -C $PROJECT_ROOT`; pipeline → `git -C $WORKTREE`.** For a relative product they are the same repo (today's behavior, untouched); for an external product `$PROJECT_ROOT` is inside the product worktree (a separate repo) — do the per-task TDD work there so its commits land on the product branch, keep the closing commit on the instance branch. Never commit code from `$WORKTREE` when the product is external — a different repo would not capture it. **And the closing marker is a pipeline commit**, so the run's last `--repo` changes back to the instance worktree after a whole session of product-worktree commits — the one place this contract is actually dropped. The run proves it did not drop it by reading the marker back (`git -C <instance worktree> log main..<key>`) before it exits, per § *Exit*.
- **Execution context comes from `system/projects/<project>/project.md`, not the instruction.**
- **No routing.** Handoff is folder-derived — the pipeline inboxes are retired; this skill returns its step-outcome message and the chain sequences the next stage from the folder, not this skill.
- Do not skip verification commands.

## Error Handling

| Error | Likely Cause | Action |
|-------|-------------|--------|
| `tl_instruction.md` not found on a full-lane change whose design's `Needs a plan:` line is not `no` | Path incorrect or file not committed | Halt — document the expected path (no task could land) |
| Execution context unresolvable — `system/projects/<project>/project.md` carries no Execution type + Test command | The card is the only source | Halt — document the missing source (no task could land) |
| `<name>` (project root) not derivable | `PROJECT_DOCS` unresolved (the `project.md` resolution yields nothing) and no `## Project layout` top dir | Halt — in an interactive session ask for the project root; do not guess |
| Startup gate fails — wrong branch / not in the change worktree (headless: branch ≠ `<key>` or toplevel is the primary checkout; Docker: `pwd` ≠ `/workdir` or branch mismatch) | The worktree is absent (upstream stages did not run) or the enter (`cd "$WORKTREE"`) was skipped; for Docker, the launcher mounted the wrong branch | Halt — do not write code; surface that the session must run inside `.worktrees/<key>` on branch `<key>` |
| The context cap's notice arrives mid-run | The chain set a cap and the session's current context passed it | **Not a halt** — once no task is left to build, close (`prompts/close.md` Step 3) and make no pause commit; otherwise finish the task in progress, make the pause commit, read it back and end (`prompts/pause.md` § *Pausing at the context cap*, and § *The pause commit*). If the task cannot land first, its failing tests go in under `— red` and the pause names the last task that landed. The chain relaunches the rest |
| A task an earlier run started has no `— red` commit, and one of its commits holds the failing tests and no code that makes them pass | That run saved the red under another suffix, usually `— in-progress` before a pause | **Not a halt** — build on it, never rewrite it, and write the saved-red note naming that commit in `Developer Review Notes` (§ *A task's commits*, the commit-per-task rule) |
| Step 3's commit-shape check names a task (`missing-red-commit — task <N>`) | A TDD-lane task has no red commit the chain counts — its red saved under another suffix, a red that was impossible, or none | **Not a halt** — give each named task its saved-red or re-lane note, or record that it has no red, and ask again (§ *Ask the chain before the marker is committed*) |
