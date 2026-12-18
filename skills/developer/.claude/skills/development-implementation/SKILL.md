---
name: development-implementation
description: Developer-posture skill for ongoing work. Executes the change's instruction (a development-plan `tl_instruction.md`, the `change_request.md` on a small change, or the `change_design.md` on a change whose design needs no plan) in a fresh execution session — per-task TDD (red/green/refactor), developer standards, verification gates, and a self-owned closing commit, made again over an earlier one when a relaunched run re-closes the change — or, when the chain's context cap is passed with a task left, a pause commit after the last task that landed so a fresh run continues from there, with any part-saved task's failing tests already committed as its red. Repairs incomplete implementation and tests against the resolved contract, including inherited work, until verification passes. Writes new logic in the part that owns it in the product's parts table (docs/SDD.md § 3). External impediments are handled by the deferral contract; the run halts in three cases only. Reads execution type + test command from project.md.
license: MIT
metadata:
  version: "8.2.0"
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

**From here on, `$WORKTREE` is the working root (the CWD):** every input sits under it, the change folder being `system/projects/<project>/journey/tobiishi/<key>/`. The run takes `tl_instruction.md`, `change_design.md` and `change_spec.md` only through the slice command (`prompts/review.md` § *How a run takes the three documents*), and never opens one. Write all code under `$WORKTREE/`, and commit from inside it. The change arc stays on the branch, never `main`. The path is derived from the key alone — identical convention to development-specs Step 4, development-design, development-plan, and `ad-hoc-plan`; nothing is handed between sessions.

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
- **Pipeline-side** (bare from the CWD = `$WORKTREE`): `system/projects/<project>/journey/tobiishi/<key>/{tl_instruction,change_design}.md`, taken only through the slice command.

If `PROJECT_DOCS` is unresolved (the `project.md` resolution above yields nothing) and `<name>` cannot be derived from the top directory of the `## Project layout` that `change-level` hands, **halt** (§ *When to Stop*, first case), and in an interactive session ask for the project root — do not guess.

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

**For an external product (the contract's `code_worktree` apart from its `pipeline_worktree`, § *Where each commit goes*):** `<name>/` = `$PROJECT_ROOT` sits inside the **product** worktree, a separate git repo. Do the per-task TDD work with that worktree as the working dir so the red/green/refactor commits land on the **product** branch (`git -C $PROJECT_ROOT`); the closing commit (its form comes with the close) stays on the **instance** branch (`git -C $WORKTREE`) — a different `--repo` value from every per-task commit you just made. For an in-repo product the two are the same repo — no difference.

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
lines, as on every change (its form comes with the close).

**How the run tells a planned change from one with no plan.** `ls` on
`system/projects/<project>/journey/tobiishi/<key>/tl_instruction.md` decides, and no document is
read for it. Where the file is there, the change is planned. Where it is absent on a full-lane
change, the run asks `unit`. Where `unit` answers, the design needs no plan. Where `unit` refuses
because the change has a plan, the plan is missing, and the run halts as for a missing plan
(§ *When to Stop*, first case).

**A change whose design needs no plan.** A full-lane change whose `change_design.md` reads
`**Needs a plan:** no` has no `tl_instruction.md`, because the chain passed the plan step and no
seat writes one. The absence of `tl_instruction.md` is never a halt on such a change. Its
`change_design.md` is the instruction, everywhere this skill takes `tl_instruction.md`, and the run
takes it through `unit`. The headless
startup gate 4 checks the `change_design.md` path in place of the `tl_instruction.md` path, and so does
the Docker startup gate 3. The `unit` slice holds the design's header and each part of the
design and the spec that the header cites. The design names no
`### Task <N>`, so `prompts/build.md` Step 2 builds that slice as one piece of work, red then green against
the test rows the slice holds, and no commit subject names a task. Developer Review Notes record each divergence
from the design. The design's `## Records this change makes false`, which the unit cites, stands
where a plan's `## Corrections owed while there` would. A `Deferred:` line on such a change names a task the
design does not hold, so `development-code-integrity` stops on it (its § *Deferrals*, check 1). A
block that stops the work ends the run the way a plan whose every task is blocked does
(§ *When to Stop*). The run closes with the same closing marker, carrying the same declared lines, as
on every change (its form comes with the close).

## Execution context

From `system/projects/<project>/project.md` — the card is the execution context's owner — extract:

| What to extract | Source |
|---|---|
| Execution type (`headless` \| `Docker sandbox`) | `system/projects/<project>/project.md` `Execution type:` |
| Test command (the whole suite, which the chain's close step runs once, after the security step, and this run never runs; a task's narrower run of its runner goes from the product's change worktree root — `$WORKTREE` in-repo, the product worktree for an external product — never from `<name>/`) | `system/projects/<project>/project.md` `Test command:` |
| Unit-tier command, in a change with planned tasks (run from the same directory as the test command) | the gate tool's `unit-tier` call, below — never the card's line read by hand |

Execution type and the test command come from `system/projects/<project>/project.md` — never from `tl_instruction.md`, which no longer carries them, and never from the decision log, which does not hold them.

**The unit-tier command is read once, through the gate tool.** In a change with planned tasks (`ls` finds `tl_instruction.md`), make this call once in the run, before the first task, and keep what it printed for the whole run (`<CORE>/prompts/gate_suite.md` § *The unit-tier command — what a task runs*):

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

1. Enter the worktree (headless: derive `$WORKTREE` + `cd`; Docker: confirm the `/workdir` mount), then run the startup gates for the execution type (verify branch + toplevel); take the instruction (`tl_instruction.md`, through the slice command; on a small change, `change_request.md`; on a change whose design needs no plan, `change_design.md`, through `unit`; § *Which file is the instruction*)
2. Per task: red commit → green commit → optional refactor commit — or, for a no-test structural task, a review-verified task, an already-green task, a red-at-baseline task or a `Behaviour: preserving` relocation, one plain commit (developer commits as it goes)
3. Close — the self-owned closing commit, which carries a `Deferred:` line for every task deferred along the way, and is made again when the branch already carries one (`prompts/close.md` § *A re-close makes a new marker*). Or, when the context cap's notice arrives while a task is still to build, finish the task in progress, make the pause commit, and end (§ *Which prompt a run reads, and when*, and `prompts/pause.md` § *Pausing at the context cap*). Or, when the change cannot be built as its spec and plan state without a change to one of QA's scenarios, leave an ask of QA's step and end, with no commit after it (`prompts/ask_qa.md` § *Asking QA to change its scenarios*). Or, when the cycle check fails on an import cycle whose modules lie in two or more parts, leave an ask of the architect and end, with no commit after it (`prompts/ask_architect.md` § *Asking the architect, for a cycle between parts*). Or, in the three halt cases only, a `halt_report.md` and no marker (§ *When to Stop*)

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
  finished, the language resolution and the critical review pass (Step 1b) included. On a
  saved result that counts (**A result that counts is reused**, below), Step 1 has no resolution and
  no design-coverage check to finish. The critical review pass the review finishes is Step 1b's
  change-wide pass. Each task's checks are made from its slice when the run comes to the task.
- **The resume check**, on a run whose launch prompt carries `Tasks 1–<N> are committed`, is entered
  once the review has finished. That launch also carries `KENSAIAPP_RESUME_AFTER` in its environment,
  and `phase_prompt.py resume` hands the prompt only to a run that does.
- **The build** is entered at the first state a build row names that the run comes to, which it comes
  to only once the review has finished. Taking the change-level part, resolving
  the language packet, and making the change-wide pass are in no build
  row's state.
- **The close** is entered once no task remains to implement or defer. That holds only once every
  completion check the run owes before the close has finished and reopened no task, a resume check's
  re-check of every task it is left to check included. A launch prompt that names every task as
  committed does not by itself put the run in the close.

**How a run gets a prompt.** A run never opens a file under `prompts/` itself.
`phase_prompt.py <phase>` hands it the prompt of the phase the table names:
`"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/phase_prompt.py" <phase> --instance-root "<instance-repo>" --project <project> --key <key>`.

<!-- closing text: instance-repo -->
`<instance-repo>` is the main checkout — the `instance_repo` that `development_path.py resolve` gave
you at entry, the folder whose `.worktrees/<key>` is `$WORKTREE` — never `$WORKTREE` itself.
<!-- end closing text: instance-repo -->

The phase is the prompt file's name with a dash for an underscore: `review`, `resume`, `landing`,
`deferral`, `build`, `pause`, `close`, `ask-qa` and `ask-architect`. The program prints the prompt on
its output, and the run reads it there. Above the `review` prompt the program may print, under a
heading of its own, the saved result's language lines or the languages the project card declares;
the prompt then follows under its own heading. The program is the only way to a prompt: when the run is not
in the phase it asked for, a refusal names why and prints no prompt, and on Claude a direct read is
denied of any file under `prompts/`. The program also prints, in the slot of each prompt that has one, the part of
the closing commit's form that phase uses. `prompts/closing_commit.md` holds that text. It is no phase's prompt, and a
run never opens it.

**The review saves its result.** A review made in full ends with a file in the change folder,
`review_result.md`: a `Run:` line (the run's name: the base name of `$KENSAIAPP_PHASE_LEDGER`, or
`none <YYYYMMDD-HHMMSS>` when the run has none, the UTC time taken once at the start of its review),
then the `Language resolution:` and `Step 1b review:` blocks in the closing marker's shape
(the `review` prompt's § *The closing commit*), then the record of what the result was made from. The record
is what this command prints, appended to the file as printed and starting on its own line, so its
`Made from:` line is a whole line:
`"<CORE>/tools/locked_python.sh" "<CORE>/tools/kensai/entrypoints/review_result.py" made-from --instance-root "<instance-repo>" --project <project> --key <key>`.
A run uses that one name in `review_result.md` and in its pause and closing commits alike, a run
made by hand too. The new file replaces any result already there. The run commits it through the builder
(`--actor developer`, subject `developer: <key> — review saved`) before it asks for `landing`,
`deferral` or `build`. The program hands those three on a result that counts, whichever run of the
change saved it: one with its record, while `tl_instruction.md`, `change_design.md` and
`change_spec.md` are as they were at the save.

**A result that counts is reused.** A run finds out with `review_result.py check`
(`prompts/review.md` Step 1). Where `check` says the result counts, the run saves nothing, makes no
`review saved` commit, and takes the result's `Language resolution:` block and `Design coverage:` line
as the change's. Which lines that run's pause commit and closing marker carry under
`Language resolution:` is **Which `Language resolution:` line stands**, in the `review`, `pause` and `close` prompts. The marker's `Design coverage:` line is the result's.
Such a run, a later run, opens no packet file, for no purpose and at no point of the run: neither a
packet's `README.md` nor any concern file. A pointer to one changes nothing, whether it is met in
this skill, another skill, a slice, a prompt or a doctrine file. Its language rules are the saved
lines the program handed it. The agnostic floor, `developer_standards.md`, is no packet file and is
read as today.

**Which copy of the skill.** The rule reaches the prompt files of the copy of this skill the run was
loaded from. A search over, or a read of, another copy of the skill's files — the product's own copy
under a change worktree, on a change whose product is this skill — opens no prompt in the rule's
sense. The run takes no instruction from such a copy.

Execute all tasks unless the launch prompt limits the batch (e.g. "First 3 tasks only"). An explicit batch limit still bounds which tasks may be built. If that limit leaves later tasks untouched, end at the requested boundary with committed work and a statement of what remains; do not write an `implementation complete` marker or invent a context-cap notice. This owner-scoped exit is not one of the workflow's failure halts. Otherwise, when no task remains to implement or defer, go to Step 3 (`prompts/close.md`), even when a closing marker already exists (`prompts/close.md` § *A re-close makes a new marker*).

| State | Prompts read, and at what point |
|---|---|
| Every run, once the startup gates pass | `phase_prompt.py review` for `prompts/review.md`, before any task |
| The launch prompt carries `Tasks 1–<N> are committed`, with or without `An earlier resumed run already checked tasks 1–<M>` | `phase_prompt.py resume` for `prompts/resume.md`, once the review has finished, and before any task is built or the close begins |
| The run first enters any one of the resume check, the build or the close | `phase_prompt.py landing` for `prompts/landing.md` § *A landing commit*, at that point, once |
| The run first enters the build or the close, or the review comes to defer a task | `phase_prompt.py deferral` for `prompts/deferral.md` § *Deferring a task*, at that point, once |
| The run builds a task or repairs one: task 1 on a first launch, once the review has finished; task `<N>`+1 on a resume, once the resume check has finished; a task the resume check reopens, when it reopens it; a task the close returns to; unfinished work an earlier `code-integrity-report.md` identifies, once the review has finished; an earlier task's defect this run's own work shows up; or the repair before a close on a re-entry | `phase_prompt.py build` for `prompts/build.md`, when it first comes to any of these |
| The run builds or repairs the one piece of work of a change with no tasks — a small change, whose `change_request.md` reads `**Lane:** small` (the request's edit), or a change whose `change_design.md` reads `**Needs a plan:** no` (the design's `unit` slice): its first build, once the review has finished; a resume of it, once the resume check has finished; its reopening by the resume check, when it reopens it; work the close returns to; unfinished work an earlier `code-integrity-report.md` identifies, once the review has finished; a defect this run's own work shows up; or the repair before a close on a re-entry | `phase_prompt.py build` for `prompts/build.md`, when it first comes to any of these, and before the close |
| The context cap's notice arrives while a task is still to build | `phase_prompt.py pause` for `prompts/pause.md`, then § *Commit forms*, *The pause commit*, then the end |
| The context cap's notice arrives with no task left to build | no new prompt (the context cap's paragraph, below) |
| The change cannot be built as its spec and plan state without a change to one of QA's scenarios, or, on a change carrying QA's no-reach record, the run finds a behaviour the recorded way in does reach | `phase_prompt.py ask-qa` for `prompts/ask_qa.md`, then the end |
| The cycle check fails on an import cycle whose modules lie in two or more parts | `phase_prompt.py ask-architect` for `prompts/ask_architect.md`, then the end |
| The owner's explicit batch limit is reached | no new prompt (the batch limit's sentences, above) |
| No task remains to implement or defer (the close's entry, above) | `phase_prompt.py close` for `prompts/close.md` |
| A halt | no new prompt: § *When to Stop*, and the halt read-back in § *A halt's read-back*. A halt at the startup gates or at entry reads no prompt at all |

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
5. Once the review has taken the plan's change-level part with `change-level`, take `## Project layout` from it and create every listed directory and `__init__.py` (under `<name>/`) before starting tasks. If `## Project layout` is absent, derive directories from each task's path annotation, as its slice hands it, and create missing `__init__.py` files before that task's first implementation step.

## Commit forms

### A task's commits

Commit per task — one logical unit per commit. Intermediate units may be saved with `— in-progress`; they do not earn a landing subject until the whole task passes the completion check. **A commit that saves a TDD-lane task's failing tests, and no code that makes them pass, is its red: its suffix is `— red`, whatever made you save it — the red step, a pause, or a save partway through.** `— in-progress` is for work after the task's red commit. The chain counts only a `— red` subject as the red, and a red saved under another suffix halts the finished change (`missing-red-commit`).

**An inherited task whose red was saved under another suffix gets the saved-red note, never a rewrite.** Before you build on a task an earlier run started, read its per-task commits; Step 3's check (the `build` prompt's § *Ask the chain before the marker is committed*) finds any task this misses, before every marker. When none ends `— red` and one of them holds the task's failing tests and no code that makes them pass, write in `Developer Review Notes`, on one line in exactly this form: `- Task N red saved as <short SHA> — <the tests it holds, and why they failed there>`, the template line in the `build` prompt's § *The closing commit*. Never amend, reword or re-commit it. The chain counts the commit as the task's red only if it is a commit of that task, has no landing suffix, is older than the task's landing, and has a pause commit of this change between it and the landing — the note is for a red an earlier run saved, and a run cannot write one for its own commit. A commit that does not hold the failing tests gets no note: the task has no red, and you record that as a divergence (`prompts/review.md` Step 1b).

**On a card that names a unit-tier command, a landing commit names its task's suite runs.** Its body carries one bare line per suite run the task made since its last landing commit, or since it began, in the order the runs were made:

```
Gate command: <the command that run issued, verbatim>
```

A task whose gate ran once carries one line. A preserving relocation carries one for its baseline-green run and one for each run after it. A gate run again after a repair adds one line for that run. A task that lands twice, green and then refactor, names the runs before the green in the green commit and the runs between the two in the refactor commit. That includes the green and refactor commits `test-driven-development` writes: hand it the lines with the task's assertions. A commit with any other suffix carries no such line, and its runs are named in the task's next landing commit. Note those runs in that commit's body, in words that do not begin `Gate command:`, so the landing commit can name them. On a card that names no unit-tier command, no commit carries a `Gate command:` line.

**The on-disk landing signal is the subject.** The chain's resume, `development-code-integrity`'s check 2 and the seal's check 2 read `developer: task <N> <slug>` (or `developer: task-<N> <slug>`) with no ` — ` suffix, or a final suffix exactly `green` or `refactor`. Every other suffix, including `red`, `in-progress` and `deferred`, is non-landing. This signal locates work for review; it is not evidence that the completion check passed.

### The pause commit

2. Make the **pause commit**, an empty commit made exactly the way Step 3's marker (the `pause` prompt's § *The closing commit*) is made: through the builder, with the instance worktree as `--repo`, `--allow-empty`, the same `--actor developer`, `--skill development-implementation` and `--reasoning-effort`. Pass `--reasoning-effort` exactly as the run's bootstrap names the level, and omit it when the bootstrap names none (`<CORE>/doctrine/governance/commit_via_builder.md` item 7).
   - **Subject:** `developer: <key> — implementation paused after task <N>`, where `<N>` is the last task that **landed** — never a task you saved part of, because the chain relaunches at the task after `<N>`. The subject must never contain `implementation complete`. The chain reads that phrase as the closing marker, and the seal would take a paused run as finished.
   - **Body:** the run's record so far, in Step 3's shape (the `pause` prompt's § *The closing commit*): the `Run:` line, this run's name as § *The review saves its result* gives it, on a run by hand too; the `Language resolution:` block under one plain heading (the `pause` prompt's § *The closing commit*, **One language block**; its lines are **Which `Language resolution:` line stands**), the `Step 1b review:` block, and the `Developer Review Notes` for the tasks done, and the `Deferred:` lines so far, as bare lines. Leave out the `Skills run this session:` checklist, which belongs to the closing marker only.
3. Read it back with `git -C "<instance-repo>/.worktrees/<key>" log -1 --format=%s`. The newest subject must be `developer: <key> — implementation paused after task <N>`. An inherited closing marker remains in history; this run must not write a new one while pausing. That is not the test in the close's § *Exit*, which looks for the marker. If the pause commit is missing, it went to the wrong repo: remake it through the builder with the instance worktree as `--repo`, and read it back again.
4. Check that the trees are clean: `git -C "<instance-repo>/.worktrees/<key>" status`, and for an external product `git -C $PROJECT_ROOT status` too. Then end the run.

### The directional trailer

<!-- closing text: directional -->
The builder derives `Role:` from `--actor` and lays down the full trailer block (directional topmost + Role + Surface + Co-Authored-By) in canonical order. **Resolve the `<directional>` once at the start of the session** (before the first task) — with a station open, `Shukuba: <YYYY-MM-DD>_<slug> — progress: <how>` if the commit advances it, `— aside: <why>` if not; with none open, `Finish-line: <project> — progress: <how>`; never `Shukuba: none`, which doctrine retired — and reuse it across the session's commits, the closing one included. The per-task red/green/refactor commits are ordinary commits you make yourself, through the same builder with `--actor developer` and `--reasoning-effort`, and carry that same `Shukuba:` trailer per `<CORE>/doctrine/governance/commit_format.md`.

<!-- end closing text: directional -->

The closing commit's form and record come with the close; § *Which prompt a run reads, and when* says where each phase gets the part it uses.

## When to Stop

In the build, task-level repair is governed by `prompts/build.md` § *Work and repair*; where a task is deferred, deferral is governed by `prompts/deferral.md` § *Deferring a task*.

**The run halts in exactly three cases**, and only these:

1. **No task could land.** Each deferral must satisfy `prompts/deferral.md` § *Deferring a task*'s (a write into another repository, in the build, defers as its own § says) recovery and evidence requirement; an all-deferred batch does not waive it. That includes a stop before any task starts — a failed startup gate, a missing `tl_instruction.md`, an execution context or `<name>` that cannot be resolved, a Step 1 concern that blocks every task — and a run in which every task ended deferred.
2. **The preserving lane's baseline is red beyond what the task names** — a red test the `#### Invariant gate` does not list on a `Red at baseline:` line, or a listed test already green. On a product with no code: an invariant not stated at its before-place.
3. **A reclassification event** — a previously-green test goes red during a `Behaviour: preserving` relocation, or on a product with no code an invariant is not stated at its after-place, or is stated twice. The move disturbed an internal path, and the "preserving" classification was wrong. Never edit a test to make it pass.

**A halt writes `halt_report.md`** into the change folder on the branch, commits it through the builder, and makes no `implementation complete` commit (§ *A halt's read-back*). The context cap's pause is not a halt. An ask of QA's step is not a halt either (`prompts/ask_qa.md` § *Asking QA to change its scenarios*). An ask of the architect is not a halt either (`prompts/ask_architect.md` § *Asking the architect, for a cycle between parts*).

**A record names no machine.** No line this skill writes into a record names the home folder or the login name of the machine it runs on, or the repository's own `<owner>/<name>` address. Terminal output pasted into a record, and the commands an evidence line quotes, are the cases to look at first. The rule, with the placeholders to write instead, is `<CORE>/doctrine/governance/records_name_no_machine.md`. The pre-commit hook refuses a commit that adds such a line. The absolute `$WORKTREE` this run writes down at entry stays in its own prose and goes into no record.

**Document the blocker clearly in the session output, and do not guess.**

### A halt's read-back

<!-- closing text: halt-read-back -->
**A halt reads back its report instead of a marker.** A run that halts (§ *When to Stop*) writes `system/projects/<project>/journey/tobiishi/<key>/halt_report.md`, commits it on the instance branch through the builder with the instance worktree as `--repo` and with `--reasoning-effort` (subject `developer: <key> — implementation halted`), and makes no `implementation complete` commit. Read it back with `git -C "<instance-repo>/.worktrees/<key>" log main..<key> --format=%s -- system/projects/<project>/journey/tobiishi/<key>/halt_report.md`: it must print the halt commit, and the branch must hold no `implementation complete` subject. On a re-close, the check is for no `implementation complete` subject newer than the superseded marker: `git -C "<instance-repo>/.worktrees/<key>" log -1 main..<key> --grep='<key> — implementation complete' --format='%H'` must still print the superseded SHA. The superseded marker stays on the branch, so the chain still reads it, and the halt report is the record that says the re-close did not land.

<!-- end closing text: halt-read-back -->
<!-- closing text: tree-check -->
Then run `git -C "<instance-repo>/.worktrees/<key>" status` — and, for an external product, `git -C $PROJECT_ROOT status` too, since its code sits in the product worktree — and verify each working tree is clean. A dirty tree at skill exit is an error.

<!-- end closing text: tree-check -->

<!-- closing text: no-routing -->
**No routing.** This skill writes no queue or inbox — the per-role pipeline mailboxes are retired and handoff is folder-derived (`<CORE>/doctrine/flow/folder_state_handoff.md`). It produces code and its closing marker — or, on a halt, a `halt_report.md` — and returns its step-outcome message (`step_outcome_contract.md`); the chain sequences the next stage from the folder. The front-door inbox item is closed by `tobiishi-seal` at the end of the run, not here.
<!-- end closing text: no-routing -->

## Remember

- Review each task's slice critically before building it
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
- **Code commits target the product's repo, pipeline commits target the instance (the path tool).** Ask `<CORE>/tools/development_path.py resolve` at entry (§ *Where each commit goes*): code → its `code_worktree`, pipeline → its `pipeline_worktree`. The contract is one line: **code → `git -C $PROJECT_ROOT`; pipeline → `git -C $WORKTREE`.** For a relative product they are the same repo (today's behavior, untouched); for an external product `$PROJECT_ROOT` is inside the product worktree (a separate repo) — do the per-task TDD work there so its commits land on the product branch, keep the closing commit on the instance branch. Never commit code from `$WORKTREE` when the product is external — a different repo would not capture it. **And the closing marker is a pipeline commit**, so the run's last `--repo` changes back to the instance worktree after a whole session of product-worktree commits — the one place this contract is actually dropped. The run proves it did not drop it by reading the marker back (`git -C <instance worktree> log main..<key>`) before it exits, per the close's § *Exit*.
- **Execution context comes from `system/projects/<project>/project.md`, not the instruction.**
- **No routing.** Handoff is folder-derived — the pipeline inboxes are retired; this skill returns its step-outcome message and the chain sequences the next stage from the folder, not this skill.
- Do not skip verification commands.

## Error Handling

| Error | Likely Cause | Action |
|-------|-------------|--------|
| `tl_instruction.md` not found on a full-lane change whose design's `Needs a plan:` line is not `no` | Path incorrect or file not committed; `unit` refuses, saying the change has a plan | Halt — document the expected path (no task could land) |
| Execution context unresolvable — `system/projects/<project>/project.md` carries no Execution type + Test command | The card is the only source | Halt — document the missing source (no task could land) |
| `<name>` (project root) not derivable | `PROJECT_DOCS` unresolved (the `project.md` resolution yields nothing) and no `## Project layout` top dir | Halt — in an interactive session ask for the project root; do not guess |
| Startup gate fails — wrong branch / not in the change worktree (headless: branch ≠ `<key>` or toplevel is the primary checkout; Docker: `pwd` ≠ `/workdir` or branch mismatch) | The worktree is absent (upstream stages did not run) or the enter (`cd "$WORKTREE"`) was skipped; for Docker, the launcher mounted the wrong branch | Halt — do not write code; surface that the session must run inside `.worktrees/<key>` on branch `<key>` |
| The context cap's notice arrives mid-run | The chain set a cap and the session's current context passed it | **Not a halt** — once no task is left to build, close (`prompts/close.md` Step 3) and make no pause commit; otherwise finish the task in progress, make the pause commit, read it back and end (`prompts/pause.md` § *Pausing at the context cap*, and § *The pause commit*). If the task cannot land first, its failing tests go in under `— red` and the pause names the last task that landed. The chain relaunches the rest |
| A task an earlier run started has no `— red` commit, and one of its commits holds the failing tests and no code that makes them pass | That run saved the red under another suffix, usually `— in-progress` before a pause | **Not a halt** — build on it, never rewrite it, and write the saved-red note naming that commit in `Developer Review Notes` (§ *A task's commits*, the commit-per-task rule) |
| Step 3's commit-shape check names a task (`missing-red-commit — task <N>`) | A TDD-lane task has no red commit the chain counts — its red saved under another suffix, a red that was impossible, or none | **Not a halt** — give each named task its saved-red or re-lane note, or record that it has no red, and ask again (the close's § *Ask the chain before the marker is committed*) |
