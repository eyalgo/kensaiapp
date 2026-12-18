---
name: development-code-integrity
description: |
  Senior Engineer-posture skill; halts outside a senior-engineer session or the senior-engineer subagent. Integrity check on freshly-written code — proves the code does what its intent says by making the tests match that intent. It adds the tests that are missing and fixes any test that is wrong (always derived from the spec or the owner's expectations, never read off the implementation), runs them, and — when a test goes red — fixes the code (or the test, where a recorded call finds the test wrong) and makes it green. It holds the code to the product's language guide, the architecture defaults and the testing doctrine. It does not pass code that builds its own collaborators or a unit test that touches a real resource, and it repairs both. Before any of that, it moves new logic the change wrote outside the part that owns it in the product's parts table (docs/SDD.md § 3), in a commit of its own, and it splits every touched file over its language's budget and no smaller than at the change's base, in a commit of its own, until each file is within its budget or smaller than at the base. It always writes a committed `code-integrity-report`, so even a clean pass leaves proof a review happened — for a product in its own repo the code commits land in the product's repo and the report in the change's own. Runs two ways with the same behaviour: as a step in the change pipeline on the code just implemented, and interactively when you point it at a file or a folder. Where the intent leaves a call open, the reviewer makes it — the reading most faithful to the intent — and records it in the report for its owner to confirm; it STOPs only when it cannot go on (no intent to read, interactively no way to tell how to run the tests, a fix or a placement move that would redesign the change, or a `Deferred:` line on the closing marker that is not real), and it never invents scope. In the pipeline it also accepts the developer's declared deferrals — one `Deferred:` line per blocked task — after checking each is real (not right), leaves everything inside a deferred task alone, and reports each line with its four check results.
  Use when: verifying that just-implemented code is correct against its intent, checking a file or a folder for integrity, "does this code actually do what it's meant to", or running the code-integrity step of the change pipeline.
  Do not use for: product-correctness sign-off (that is acceptance / QA), redesigning code, or authoring a change spec.
license: MIT
metadata:
  version: "3.6.0"
  category: execution
  risk: safe
---

# Development Code Integrity

## Purpose

Prove that a piece of code does what it is *meant* to do — not what it currently does.

The reference for "meant to" is the code's **intent**: the change's spec in the workflow, or the
owner's input→output expectations interactively. Every test this skill writes comes from that intent.
It never reads a test off the implementation — a test written from the code would lock the code's bug in
as green, which is the exact failure this skill exists to catch.

The shape of the work is fixed and small: put new logic in the part that owns it, make the tests match
the intent, run them and commit, and if a test is red fix the code until it is green. **Which repo takes which commit depends on where the
product lives:** code and tests go to the contract's `code_worktree`, the report to its
`pipeline_worktree` (§ *Commit*) — one repo for a product inside the instance, two for one in its own. **The reviewer is trusted with the calls the intent leaves
open.** Where the intent does not settle something — which of two readings it means, whether a red test
or the code is wrong, how far a fix should go — the reviewer decides, from the intent and never from what
the code happens to do, and writes the decision into the report so its owner can confirm or reverse it
later. It **STOPs** only when it cannot go on (§ *When to STOP*).

**The code is held to the doctrine, not to the surrounding file.** The bar is the resolved language guide's concern files, `<CORE>/doctrine/engineering/arch_defaults.md` and `<CORE>/doctrine/engineering/testing_doctrine.md` (Step 2, *Language packets*). Code that breaks them does not pass.

In workflow mode the developer may have **deferred** a task it could not land, and said so on the closing marker with a `Deferred:` line. This skill **accepts** a declared deferral after checking that it is *real* — never whether it is *right*, which is the owner's call — and it changes nothing inside a deferred task (§ *Deferrals*).

**Announce at start:** "I'm using the development-code-integrity skill to check this code against its intent."

## When to Use

- As the **code-integrity step of the change pipeline's workflow mode**, on the code a change just implemented.
- **Interactively**, when the owner points the skill at a file or a folder.

Both modes run the same behaviour below. Only the source of the intent and the commit target differ.

## Posture

**The seat is read first, not judged.** Before anything else, run
`"<CORE>/tools/locked_python.sh" "<CORE>/tools/seat.py" senior-engineer`. Exit 0 passes this gate and exit 1
halts it with this skill's own posture refusal below, whatever this run believes about itself. Only exit 2, no launcher stamp on the run, leaves
the posture to be judged by the words below (`<CORE>/doctrine/setup/authoring_layers.md` § *A skill
that acts unattended gates to its seat*).

**Senior Engineer only.** Run in a `senior-engineer:` session or as the `senior-engineer` subagent. Invoked from anywhere else,
halt at once, say the posture is wrong, and name the way in — open a session with the `senior-engineer:`
prefix, or run the `senior-engineer` subagent. The seat's contract is `<CORE>/roles/loaders/senior_engineer_global.md`.

The gate is here because the run fixes code and tests and commits its report with nobody answering, in the pipeline and interactively alike (`<CORE>/doctrine/setup/authoring_layers.md` § *A skill that acts
unattended gates to its seat*).

## Input

**Code — a single file or a folder.** In the workflow it is the code the change just implemented; in
interactive mode it is whatever the owner names.

## Where the intent comes from

The intent is the reference for every test. It is **never** the implementation.

**In the change pipeline's workflow mode** — read the change's own spec, in this order:

1. `tl_instruction.md` — the primary intent (what each task was meant to do).
2. `change_spec.md` — the behavioural spec behind it.
3. `docs/fdr.md` — extra context **only when it exists**. It is optional. A project with no FDR is the
   normal case, not an error — **never halt on a missing `fdr.md`** (same stance as `development-specs`).

These live with the change: the spec files under
`system/projects/<project>/journey/tobiishi/<key>/`, the project's `docs/` under the product path from
`project.md`.

**On a small change the request is the intent.** A change whose `change_request.md` reads
`**Lane:** small`, read as `<CORE>/doctrine/flow/development_flow.md` § *The small lane* says the
line is read, has no `tl_instruction.md` and no `change_spec.md`. Its `change_request.md`
**Request** is the intent every test is derived from: the places it names, and the result it
settles or the mechanical work it names, and, for a request whose every changed place is a test, a check,
CI or the build, the hows the developer settled and recorded in its review notes. The absence of the plan and the spec is not "no intent to
read", and the run does not STOP for it.

**On a change whose design needs no plan, the design is the primary intent.** A full-lane change
whose `change_design.md` reads `**Needs a plan:** no` has no `tl_instruction.md`, because the chain
passed the plan step. Its `change_design.md` takes item 1's place as the primary intent: what the
design says the change builds, and the cases its § 5 names. `change_spec.md` and `docs/fdr.md` follow
it as items 2 and 3. The absence of the plan is not "no intent to read", and the run does not STOP
for it.

**Interactively** — the intent is one of:

- the input→output expectations the owner gives ("for input A, expect B") — the owner is the spec; or
- an **ad-hoc plan** the owner supplies — an `ad_hoc_plan.md`. Its per-task
  stated intent and `#### Behaviours to verify` (plus any spec it embeds) are the reference, exactly as a
  `tl_instruction.md` would be. Read the plan for the intent — never the code it produced; or
- if the target maps to a known change, that change's `tl_instruction.md` / `change_spec.md`.

**If there is genuinely no intent to read** — no spec, no request on a small change, and (interactively) no owner expectations — **STOP**
(§ *When to STOP*). Do not fall back to the code. A missing `fdr.md` alone is not this case; it is only a missing
piece of optional context.

## The work, in order

Same steps in both modes: Step 0, Step 0b, then Steps 1 to 3. Workflow mode reads the marker's deferrals first (§ *Deferrals*, below).

### Deferrals — read them, check them, leave them alone (workflow mode)

Read the closing marker's `Deferred:` lines off the instance branch: the body of the newest
`developer: <key> — implementation complete` commit (`git -C "$WORKTREE" log -1 main..<key> --grep='<key> — implementation complete' --format=%B`, run against the instance worktree even for an external product),
because a re-closed branch carries more than one marker and the newest supersedes the rest
(`development-implementation` `prompts/close.md` § *A re-close makes a new marker*). One bare line per blocked task —
`Deferred: task <N> — <the blocked case> — <record>` or `Deferred: task <N> — depends on task <M> — <record>`.
A marker with none has nothing to check; go on to Step 0. Interactive mode has no marker and skips this section.

**On a small change the four checks are not run.** A deferral is checked against a plan's task, and a
small change has no plan. A `Deferred:` line on a small change's newest marker is reported in the lane
check instead (§ *Always write the `code-integrity-report`*), and the chain then walks the change on
the full lane, where the checks run.

**On a change whose design needs no plan, the four checks read `change_design.md` wherever they read
`tl_instruction.md`.** A design names no `### Task <N>`, so every `Deferred:` line on such a change
fails check 1. The verdict is then `Integrity: stopped`, as for a task a plan does not name.

**Accept a deferral after checking that it is real.** Each `Deferred:` line is accepted only when all four hold. This is a check that the deferral is real, never that it is right — whether the developer should have deferred is not this skill's call.

1. **The task exists.** Task `<N>` is a `### Task <N>` in `tl_instruction.md`.
2. **No delivered task is deferred.** Apply `development-implementation` `prompts/landing.md` § *A landing commit*, including its evidence check for a reopened task with an earlier landing subject. Read the per-task commits and current implementation in the contract's `code_worktree` (`<CORE>/tools/development_path.py resolve`) — the product worktree for an external product, the instance worktree otherwise; read the marker's correction evidence on the instance branch. A claimed correction without that evidence fails this check.
3. **The case is in the tree, or the dependency is itself deferred.** A blocked task's case is in the tree as `change_spec.md` and `tl_instruction.md` state it — its tests present, not deleted, weakened, skipped or marked expected to fail. A dependent task's `task <M>` is itself named by another `Deferred:` line.
4. **The record exists.** The `<record>` path (before any `§ <section>`) exists on the branch.

**Leave everything inside a deferred task alone.** Add no test, fix no test, fix no code and turn nothing green inside a deferred task. **Decide for yourself which task a failing case belongs to** — from the task's `#### Behaviours to verify` and the test's own location. The closing marker names no failing case. A failing case that belongs to a real deferral is **not a finding**. Any other failing case is today's red (Step 2, Step 3).

**An unreal deferral is a STOP.** If any of the four checks fails for any `Deferred:` line, the verdict is `Integrity: stopped`, and the report names that deferral and the check it failed (§ *When to STOP*). Otherwise every deferral is real and the verdict is reached as today, with the exclusions above applied.

### 0. Put new logic in the part that owns it

Code that does the right thing in the wrong part is not done. The rule, and what *owning part* and
*misplacement* mean, are `<CORE>/doctrine/flow/development_flow.md` § *Code goes where the parts table
puts it*. This step applies it before any test is written, so Steps 1 to 3 review the code where it
will stay.

**Workflow mode.** Read the parts table, `docs/SDD.md` § 3 under the same product path as
`docs/fdr.md`. Walk every piece of logic the change's code commits added, and find its owning part.
A deferred task landed no code (§ *Deferrals*), so it has nothing to walk. For each misplacement:

- **Run the tests first**, before any move: the tests that reach the logic you move, by their ids (§ *How the tests get run*, under Step 2). Keep which cases are red and which green (the
  command is found as § *How the tests get run* says, under Step 2).
- **Move it** into the owning part's code and import it where it was called. Behaviour does not
  change. A new file inside a unit the design lists is layout and is allowed.
- **Run the same tests again.** Every case is red or green exactly as in the first run. A test that imported the logic from its old place now
  imports it from the new one. Where any case changes, the move was not behaviour-preserving: undo
  it, and treat the case as a redesign.
- **Commit the moves** as one commit, `… — placement`, in the contract's `code_worktree`, before Step 1.
- **Record each one** in the report's **Placement** entry, and count it under **The finding**.

A misplacement is never left as a note or a later seed. A move that would need a unit the design does
not list, or an import `docs/nfdr.md` § 1.2 forbids and `change_design.md` § *Records this change makes false* does not allow, is a redesign: STOP (§ *When to STOP*). With no
parts table there is nothing to place against: skip the step and say so in the report.

**Interactive mode.** The step runs when the owner names the product's parts table. It walks the
target's own logic. Otherwise the report says the step did not run.

### 0b. Split every touched file over its budget

A production file or a test file over its language's budget is shrunk, and finding it and reporting it is not the rule. The
rule is `<CORE>/doctrine/engineering/languages/developer_standards.md` § *One job, within a budget*, and what a
unit, a split and a layout change are is the same file's § *One job, within a budget* and § *Topology and
layout*. How each stage carries the rule out is `<CORE>/doctrine/flow/development_flow.md` § *Every file a
change touches ends within its budget or smaller than at the change's base*. The numbers, and what one counted
line is, are the resolved guide's `conventions.md` § *File and function budget*. The step runs after Step 0
and before Step 1, so Steps 1 to 3 review the code where it will stay, which is Step 0's own reason.

This skill shrinks every production file and every test file the change touched that ends the developer's work
over its budget and no smaller than at the change's base. A production file's budget is its language's file
budget, and a test file's is its language's test file budget. A production file shrinks as pieces move out of
it, and moving one piece out counts as the split. A test file shrinks as a piece moves out of the production
file it tests, the piece's tests moving with it into that piece's own test file, or as it is split by topic into
test files of its own, every assertion unchanged. The skill shrinks the file until it is within its budget or
smaller than at the base, and every file a moved piece or a moved test goes to is within budget and has one job
stated in one sentence without "and". Where one function alone is longer than its language's file budget, that
function is split as part of the split: cut it into named helpers in the same part. Finding an over-budget file
and only reporting it does not meet this rule. A file of no registered language has no budget and is not split.

**Workflow mode.** The touched files are the files the change's diff alters, plus those the run's own commits
altered. It holds on the full lane and the small lane: a small change has no design and no plan, so this step is
the seat that acts. A deferred task landed no code (§ *Deferrals*), so it has nothing to split.
**Interactive mode.** The touched files are those the change the target maps to altered, where it maps to one,
plus those the run's own commits altered; the rest of a named folder is not swept.

For each such file:

- **Run the tests first**, before any move: the tests that reach the moved code, by their ids (§ *How the tests
  get run*, under Step 2). Keep which cases are red and which green.
- **Split it**, by moving at least one piece out. Put each moved piece where
  `<CORE>/doctrine/engineering/languages/developer_standards.md` § *Topology and layout* sends it. A split of a
  file not on the queue of unmoved modules meets the five conditions of that section: code moves only among
  files of one part, no import edge between two parts, no part and no package added or removed, and every name
  another part imports stays importable from where it is imported today. A split that breaks one of them is a
  topology change, not a split: STOP (§ *When to STOP*). A piece moved out of a queued module is not judged by
  them and is never a STOP, and every caller of the piece names its new path in the split's own commit. A
  touched file over its budget is never handed on as unsplittable because a new file may not sit beside a
  queued module, because a split would move a launcher out of its folder, or because getting the file within
  its budget would move a whole embedded program.
- **Run the same tests again.** Every case is red or green exactly as in the first run. Where no existing test
  reaches the moved code, the split is still made, and the run uses the card's whole `Test command:` before and
  after in their place, every case red or green exactly as before; it writes no new test for the split. A test
  changes only by moving: each moved piece's tests move into the test file that mirrors the piece's new file, in
  the split's commit, with every assertion unchanged (`<CORE>/doctrine/engineering/testing_doctrine.md`, "A
  moved piece's tests move with it"). Where any case changes, undo the split and treat it as a
  redesign (§ *When to STOP*). A test the split alters, or whose subject module it splits, moves to its layer's
  folder in the same commit, as the resolved guide's `layout.md` says.
- **Check the branch before the split's commit.** Run both commit checks over the change branch, from the
  contract's `code_worktree`: `"<CORE>/tools/locked_python.sh"
  "<CORE>/tools/kensai/entrypoints/check_size_guard.py" --branch <key> --repo "<code_worktree>"`, then the same
  command with `check_moved_tests.py`. Fix every line either one lists in the split's own commit. A line the
  split cannot fix without a change that is not a split is a STOP (§ *When to STOP*).
- Commit the split as one commit, `… — split`, holding the split and nothing else, in the contract's
  `code_worktree`, before Step 1.
- **Record each one** in the report's **Split** entry, and count it under **The finding**.

### Asking the architect, for a cycle between parts

**Workflow mode.** When the cycle check fails on an import cycle whose modules lie in two or more parts, the review does not break it. Such a cycle is topology, and a move that breaks it would redesign the change. The review leaves an ask of the architect instead, the way the developer's ask is left. A part is a row of the product's parts table, `docs/SDD.md` § 3, and where the product has none, a unit the design's blast radius lists.

- **The ask is made only on a full-lane change.** A small change, whose `change_request.md` reads `**Lane:** small`, runs no design step, and the chain turns its ask down. On a small change the review makes no ask and treats the cycle as a redesign (§ *When to STOP*).
- **The ask says why.** Its whole text is its reason, in plain text. The reason names the parts the cycle runs through and each import that closes it: the importing file, the line and the module it imports. The chain turns down an ask with no reason.
- **Write it at the path this command prints, and at no other**, and leave it uncommitted:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/chain_development.py" --architect-ask-place <key> \
  --instance-root "<the main checkout>" --project <project>
```

  Given the change worktree in place of the main checkout, the command exits 2 and prints no path. When the command exits non-zero, the review leaves no ask, and it treats the cycle as a redesign (§ *When to STOP*), naming the command's message in the report.
- **The ask is the run's last act.** Before writing it, commit what the review has: its tests and any placement or split moves, each in the commit its step states. After the ask the run makes no commit. It writes no `code-integrity-report` and no `halt_report.md` in that run. Then end the run.
- **Ask even after an ask of the architect was accepted on the change.** The chain accepts one ask of the architect on a change. A later ask, from either seat, is turned down and halts the walk, which is how a cycle still there after the architect's pass reaches the owner.

**On the return.** A run is on the return when the change's ask record, `system/logs/chain-architect-<project>-<key>.json` in the main checkout, holds an open ask whose phase is `return` and whose asker is `code-integrity`. That run makes the amended design's moves for the cycle as moves of its own, the way Step 0 makes a placement move. Run the tests that reach the code it moves, by their ids. Make the moves. Run the same tests again, with every case red or green exactly as in the first run. Commit the moves as one commit, `… — cycle`, in the contract's `code_worktree`, before Step 1. Record each move in the report's **Placement** entry, naming the ask's reason. Then the review goes on as usual.

### 1. Make the tests match the intent

From what the code is *meant* to do, every behaviour in the intent should have a test. On a product with no code there is no test to write; see *How the tests get run* in Step 2.

- **Add** the tests that are missing.
- **Fix** any test that is wrong — one that asserts the buggy behaviour instead of the intended behaviour.

Write every test from the intent, never from reading the implementation. If a test already exists and
already matches the intent, leave it.

### 2. Run the tests and commit them as they stand — before any code fix

Run the tests (§ *How the tests get run*, below), then commit the tests **in the state the run leaves them** — do not touch the code first.
This is the load-bearing rule of the whole skill:

- **A test is red** → this is a **red commit** (`… — red`). It captures the intent-derived test failing
  against the buggy code, which is the proof the test caught a *real* bug — not a test shaped to match
  whatever the code already did. Fixing the code before this commit destroys that proof and is exactly the
  failure this skill exists to prevent. Commit the red state on its own, then go to Step 3. (Where Step 3's
  call later finds the *test* wrong, this commit records the reading that was set aside instead.)
- **A red case that belongs to a real deferral** → not a red commit and not a finding: leave it as the developer committed it (§ *Deferrals*).
- **All green** (every case outside the real deferrals) → the code already matches its intent (a clean pass, no bug). Commit the tests; there is no
  red state to capture and no second commit after Step 0's. The `code-integrity-report` rides with this commit for an in-repo product; for a product in its own repo it is committed to the `pipeline_worktree` (§ *Commit*).

This mirrors the Prove-It (bug-fix) cycle in `test-driven-development` — *test fails → commit red → fix →
commit green* — and the per-task `red → green` cycle `development-implementation` runs. (Commit targeting
and message shape are in **Commit** below.)

**How the tests get run** — find the test command, don't guess it:

- **Workflow mode:** never run the card's whole `Test command:`; the one exception is a Step 0b split that no test reaches, which runs it before and after (CP-2298). The close runs the whole suite once, after this step and the security step (`<CORE>/doctrine/flow/development_flow.md` § *The stages*, the close paragraph), and a red there stops the walk. Run the tests this review adds, fixes or reaches by their ids, with the test runner the card's `Test command:` names — read from `project.md`, the same source `development-implementation` uses — from the product's change worktree root. Where the card names a unit-tier command, you may run that too, as the gate tool's `unit-tier` call prints it (`<CORE>/prompts/gate_suite.md` § *The unit-tier command — what a task runs*). A card reading `Test command: none` is a product with
  no code: there is no suite to run and no test file to write, so prove each claim of the intent by
  the command or reading it names and record each one in the report. On a preserving change those
  claims are the spec's invariants, each re-checked at its after-place by the plan's own checks, in
  their between-two-commits form (`change_classification.md` § *A product with no code*). Steps 2
  and 3 then have no test commit for the report to ride with: the report is committed on its own,
  in the same place an all-green run commits it, with a `code-integrity:` subject. An invariant
  that fails is the reclassification event the developer's run should have halted on
  (`change_classification.md` § *A product with no code*). It is not this skill's to correct: the
  report names it and reads `Integrity: stopped`. With every invariant holding, it reads
  `Integrity: pass`.
- **Interactive mode:** infer the project's test runner from the codebase (`pytest`, `npm test`, and the
  like). If you cannot determine how to run the tests, **STOP and ask the owner** — do not guess a command.

**Language packets — resolved every run, no exceptions.** Resolve per
`<CORE>/doctrine/engineering/languages/README.md`: workflow mode starts at `project.md` `Languages:`;
interactive mode takes the declaration from an ad-hoc plan the owner supplies when there is one
(§ Where the intent comes from, above), and falls through the same chain when there is not. Read every concern file the packet routes, `<CORE>/doctrine/engineering/arch_defaults.md` and `<CORE>/doctrine/engineering/testing_doctrine.md`. Together they are **the bar the code is reviewed against**, and a packet's answer **binds over the surrounding file's own style**: where they disagree the packet wins, the code changes, and the divergence from the file is recorded. No packet for the resolved language means proceed on the floor, with `arch_defaults.md` and `testing_doctrine.md` still the bar. **Either way the resolution is recorded in the `code-integrity-report`** —
a missing packet is **never a STOP**, and a run that never resolved is a defective run. Until 2026-08-21 this read `as review context`
and required a note only when a packet was absent, so a review that never resolved owed nothing.

**Code that builds its own collaborators, and a unit test that touches a real resource, do not pass.** The first breaks `arch_defaults.md` § *Dependency Graph Rules*: "Only the composition root imports concrete implementations". The second breaks `testing_doctrine.md` § *A unit test hands its unit fakes and touches nothing real*. Both are repaired in this run, never handed on and never a STOP (`<CORE>/doctrine/engineering/languages/README.md` § *A fix that hands a collaborator in is not a topology decision*). The test is a wrong test under Step 1, and it is rewritten to hand in fakes. The code is repaired as Step 3's code fix: the unit takes the collaborator as a parameter, every caller passes it, and the repair is committed as the green commit. The repair reaches the code this change wrote and every module it edited (`<CORE>/doctrine/governance/found_while_walking.md` § *A module the change edits is brought up to the standard in the same change*).

### 3. Green or red

- **Green (clean pass)** — the code already does what its intent says. Cases of real deferrals are not part of this test. The Step 2 commit stands; write the
  `code-integrity-report` and commit it with those tests (in-repo product), or to the `pipeline_worktree` beside them (a product in its own repo, § *Commit*). Done — no red state.
- **Red** — a red test came from the intent, so the failure is presumed to be the *code's*. The red state
  is **already committed** (Step 2). Now fix the code, make it green, and commit that fix as a **separate
  green commit** (`… — green`), together with the `code-integrity-report` (in-repo product; for a product in its own repo the report is its own commit in the `pipeline_worktree`, § *Commit*). Two commits in the code repo after any Step 0 move: red, then
  green. **If the fix is not clear-cut** — the intent can be read more than one way, or it is not plain
  whether the *test* or the *code* is wrong — **make the call** (§ *Making a call*, below) and carry on:
  correct the test if the call says the test was wrong, fix the code if it says the code was. Only a fix
  that would redesign the change is a STOP (§ *When to STOP*), and a language-packet conflict is not one. A collaborator the code builds itself, or a unit test that touches a real resource, is repaired here (Step 2, *Code that builds its own collaborators*). Any other packet conflict whose only fix is a changed interface is handed on, as § *When to STOP* says. (The red commit stays either way; it is
  the record of what the test first asserted.) A Step 3 code fix that leaves a touched file over its budget and no smaller than at the change's base is split by the same rule, in a `… — split` commit after the green commit.

### Making a call

A call is yours when the intent leaves a question open and the answer does not redesign the change.
Take it the way the change's own authors would have:

- **Read it from the intent.** Choose the reading the spec's words, the plan and the product's context
  support best — never "whatever the code already does", which is the one reading this skill exists to
  refuse.
- **Prefer the answer that keeps other documents meaning what they say.** A call that would change what
  an upstream document means (a spec step, a UX rule, a requirement) is weaker than one that fits it as
  written.
- **Prefer the smaller, easier-to-reverse fix** when two readings are equally supported.

Then record it in the report (§ *Always write the `code-integrity-report`*, **Calls made**). A recorded
call is not a STOP: the verdict is `Integrity: pass` — written as § *Always write the
`code-integrity-report`* says to write it — and the work goes on.

## Always write the `code-integrity-report`

Whatever the outcome, write a committed file named `code-integrity-report.md`. It records:

- **The verdict — directly under the title, on every outcome (a STOP included)** — the very first
  line after the title declares `Integrity: pass` or `Integrity: stopped`, never left for a later
  paragraph to imply. In workflow mode this is what the chain reads (`<CORE>/tools/chain_development.py`
  `_INTEGRITY_PREFIX`, and the `code-integrity` step of its step table) to decide whether
  to launch the audits at all, so it is never omitted: a clean pass declares `Integrity: pass`, and
  a run that STOPs (§ *When to STOP*, below) still writes the report, declaring `Integrity: stopped`.
  **Write it bare.** A machine reads this line by literal prefix, and the value it takes is what
  follows the colon — so `pass` and `stopped` are the only two values it knows, lower-case, and the
  words above are the whole line. The chain undresses `**bold**`, `*italic*`, `_underscores_` and
  `` `backticks` `` before it looks, so dressing the line no longer loses it, but nothing undresses
  a `>` blockquote marker, a `#` heading, a table cell or a bullet — a verdict written as any of
  those is a verdict the chain cannot find, and a report it cannot read is never a pass.
- **The deferrals** (workflow mode) — each marker `Deferred:` line quoted verbatim, with the result of each of the four checks (task exists · no landing commit · case in the tree or dependency deferred · record exists). **None** when the marker carries none — written on every workflow run, so "no deferrals" reads differently from "never looked". An unreal deferral is named here with the check it failed.
- **The lane check — a small change only** (workflow mode). For clause 6, read the product's definition documents under its `docs/` (FDR, NFDR, SDD, ADR
  records, `DESIGN.md`, `CONTENT.md`, whichever it has) for the entries that govern the places the
  diff touches. For clause 2, read the Developer Review Notes for each how a test, check, CI or build request
  left open and the developer settled, and judge each against the request. The allowance for a how
  holds only while every place the diff changes is a test, a check, CI or the build. Where the request
  handed on a how under that allowance, a diff that also changes any other file, a fallback the station
  allowed included, fails clause 2. Clause 2 does not fail for the form of the record that a change of a
  record only or a proving run writes (its file, its headings, its layout), because that form is the
  developer's choice. A line, a mark or a file format that the product's own code writes or reads is not
  such a record, and a request that left the form of one open still fails clause 2. Clause 2 does not
  fail either for a choice that the code on `main`, at the places the request names, allows only one way
  to make. Read the code at those places on `main` to judge whether only one way is open. Judge whether all six clauses of
  `<CORE>/doctrine/flow/development_flow.md` § *The small lane* hold of the request and the branch's
  diff, and write exactly one bare line beginning `Lane check:`. Write `Lane check: small` when all
  six hold. Write `Lane check: full — <reason>` when any fails, where the reason names each failing
  clause by number and says why, as `Lane check: full — clause 4: the diff adds the module <path>`, with `; `
  between two clauses. A small change whose newest closing marker carries a `Deferred:` line is
  `Lane check: full — <reason>` with the reason naming that line, quoted whole. A full-lane change's
  report carries no `Lane check:` line. The chain reads the line: anything but exactly one
  `Lane check: small` relabels the change full, and the full lane then runs from its first stage.
- **What was reviewed** — the file or folder, and the code under it.
- **The intent it was checked against** — which spec files / owner expectations were the reference.
- **The tests added or fixed** — each one, and why.
- **The finding** — bugs found and fixed, misplacements moved and files split, or **no issues** (if nothing was
  moved, every behaviour already had a correct test and everything passed, say so explicitly).
- **Calls made** — every question the intent left open that you settled (§ *Making a call*): the
  question, the readings you weighed, the one you took and why, whose document it belongs to (the seat
  that can confirm or reverse it), and what would change if they rule the other way. Written on every
  run — **none** when there were none — so a reader can tell "no calls" from "never recorded".
- **Placement** (Step 0) — each piece of logic walked, its owning part, and whether it was already
  there or was moved, with the `… — placement` commit. Logic no part owns is listed as **no owning
  part**, and a move that stopped the run as **stopped**, with why. **No new logic**, **no parts table**
  and (interactively) **not run** are the entry's other answers. It is written on every run, so "nothing misplaced" reads
  differently from "never looked".
- **Split** (Step 0b) — for each file split: its language's budget, its size before the split, the files it became
  with each one's size and one-sentence job, the split commit, and the tests run before and after the split — the
  command, and the passed and failed counts of each run — or, where no existing test reaches the moved code, that
  no existing test reaches the moved code, and the whole-suite runs used in their place. **none** when no touched file needed a split,
  and (interactively) **not run** where the step did not run, so "nothing to split" reads differently from "never
  looked". It is written on every run that reviews code.
- **The language resolution** — the language, which step of the chain answered, and the packet read (with
  its concern files) or the floor fallen to, with `arch_defaults.md` and `testing_doctrine.md` read beside
  it. Recorded on every run, including one that found no packet:
  a review that resolved and found nothing has something to say, one that never looked has nothing to
  say, and the two must not look the same on disk.

This runs in **both** modes, so even a clean pass leaves committed proof that a review took place.

A run that leaves an ask of the architect is the one run that writes no report, because it makes no commit after the ask (§ *Asking the architect, for a cycle between parts*).

**Where it lands:**

- **Workflow:** with the change, at
  `system/projects/<project>/journey/tobiishi/<key>/code-integrity-report.md` — the same place the
  change's other per-change artifacts live (e.g. `flow_findings/`).
- **Interactive:** alongside the target, or at a path the owner names.

## When to STOP

STOP only when the review **cannot go on** — not when a question is open, because an open question is a
call (§ *Making a call*):

- there is **no intent to read** — no spec, and (interactively) no owner expectations;
- (interactively) you **cannot determine how to run the tests**;
- the only fix that satisfies the intent, or the only placement move (Step 0), would **redesign the change** — new modules, a changed
  interface, a different approach — which is outside this skill (it does not redesign code). **A
  language-packet conflict is not this case.** Code that builds its own collaborator, or a unit test that
  touches a real resource, is repaired (Step 2, *Code that builds its own collaborators*), and the review
  does not stop. Any other packet conflict whose only fix is a changed interface does not stop the review
  either. The review hands it on as a *packet departure* entry in the change folder's
  `deferred_decisions.md` — or finds one an earlier stage already wrote — commits that file with the
  report, names it in the report, and goes on with the rest of the review. An import cycle between parts is not this case in workflow mode on a full-lane change. The review asks the architect (§ *Asking the architect, for a cycle between parts*). Nor is a queued module's split (Step 0b) this case;
- a `Deferred:` line on the closing marker is **not real** — it fails one of the four checks in
  § *Deferrals*. The report declares `Integrity: stopped` and names the deferral and the failed check.
  No new `Integrity:` value exists for it.
- on a product with no code, a preserving invariant **fails its after-check** (§ *How the tests get
  run*). The developer's run should have halted on it as a reclassification; the report declares
  `Integrity: stopped` and names the invariant.

Ambiguity, a fix that is not clear-cut, and a question another seat owns are **not** STOP conditions.
Neither is a missing `fdr.md` — it is optional context. Never invent scope, behaviour, or machinery the
intent does not ask for.

A run that STOPs still writes the `code-integrity-report`, declaring `Integrity: stopped` on its
own bare line — the STOP does not skip the report; it is what the report is for (§ *Always write
the `code-integrity-report`*, above, which owns how that line is written).

## Commit

Commit the report through the shared builder — read `<CORE>/doctrine/governance/commit_via_builder.md` and supply its variables: `<repo>` = per commit, the worktree it lands in (§ below: `code_worktree` for code and tests, `pipeline_worktree` = `$WORKTREE` for the report) in workflow mode / the current repo in interactive mode, `<staged file(s)>` = the files each commit carries (the table below; `deferred_decisions.md` rides with the report whenever this run wrote to it, § *When to STOP*), plus subject / body / **`--actor senior-engineer`** (the agent `launcher.md` launches this skill as — name it, never derive it) / `--skill development-code-integrity` (this skill's own name, so `Skill-Version:` records what ran) / `--reasoning-effort` / directional. Pass `--reasoning-effort` exactly as the run's bootstrap names the level, and omit it when the bootstrap names none (`<CORE>/doctrine/governance/commit_via_builder.md` item 7). Never hand-write `git commit` or a trailer.

- **Workflow mode** — commit on the change's branch (the change ran in an isolated worktree; commit with
  `git -C "$WORKTREE"`, never from the main checkout), so the terminal merge carries the report and fixes
  to `main`. Resolve the change's path contract once, as `development-implementation` does
  (`<CORE>/tools/development_path.py resolve --format json --worktree "$WORKTREE" --project <project> --key <key>`):
  **the tests and the code fix are committed in the contract's `code_worktree`, and
  `code-integrity-report.md` in its `pipeline_worktree`.** For a product inside the instance repo the two
  are the same worktree and the commits below are as tabled; for a product in its own repo they are two
  repos, so **the report is a separate commit in the `pipeline_worktree`** — never staged with code in the
  other repo — and a repo with nothing to stage takes no commit.
- **Interactive mode** — commit on the current branch.

**A Step 0 move adds one commit, `… — placement`, ahead of every row below**, and the rows are
otherwise unchanged. A Step 0b split adds one commit, `… — split`, after it and ahead of every row below too; a Step 3 code fix that leaves a touched file over its budget and no smaller than at the change's base adds one after the green commit.

**Two commits on the red path, one on a clean pass, each plus Step 0's placement commit when it moved
anything — never fold the failing tests and the code fix into a
single commit.** A bundled commit cannot tell "the test caught a real bug" apart from "the test was shaped
to match the code," which defeats the whole check.

| Outcome | Commits |
|---|---|
| **Red, code wrong** (bug found) | **1. red** — the intent-derived tests only, failing against the buggy code (`… — red`). **2. green** — the code fix + `code-integrity-report.md`, all tests passing except the cases of real deferrals (`… — green`). *Own-repo product: red and green go to `code_worktree`, and the report is a third commit to `pipeline_worktree`.* |
| **Red, test wrong** (a call finds the test misread the intent) | **1. red** — as above. **2. green** — the test correction + `code-integrity-report.md`, all tests passing except the cases of real deferrals (`… — green`); the commit body names the **Calls made** entry that justifies the change, since a test changed after going red is exactly the shape this check guards against. Where both kinds occur, commit 2 carries both. *Own-repo product: as above, the report a third commit to `pipeline_worktree`.* |
| **Clean pass** (no bug) | **1** — the tests (already green, except the cases of real deferrals) + `code-integrity-report.md`. *Own-repo product: the tests to `code_worktree` (when any were added or fixed), and the report its own commit to `pipeline_worktree`.* |

Keep each commit legible — the reader should be able to see what was reviewed and what was found from
the log alone.
