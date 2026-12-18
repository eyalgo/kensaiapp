---
version: "1.1.0"
---

# Deferral — a task an external impediment blocks

`SKILL.md` § *Which prompt a run reads, and when* sends a run here. This prompt holds the deferral of a task, which the review, the build and the close use.

## Deferring a task

Defer only when the work on the task cannot proceed without a specific external decision, permission, capability or dependency. An unfinished test, a missing test seam, repeated failures or a partially working implementation remains developer work; do not convert it into a deferral or a proposal for someone else to finish. A refused write into another repository defers without that recovery. Otherwise, establish that boundary after diagnosis and attempted authorized recovery: name the command or conflicting sources, the corrective action or approval requested, its result, and what must be supplied from outside this run. For a permission failure, request the required operation through the runner's supported approval mechanism or use an already-authorized environment that preserves the gate; never bypass a denial. Resolve product or architectural uncertainty through `prompts/review.md` Step 1b before declaring an external decision necessary.

**A deferral must not hide delivered work.** Ordinarily a deferred task has no landing subject. If it has one, the closing marker's Developer Review Notes must identify that commit, the unmet contract requirement, and the code or proof that falsifies the claim. A reader checking the deferral verifies that evidence against the current tree; an assertion that the old commit was wrong is not enough. A task that now satisfies the completion check cannot remain deferred.

A qualified deferral carries its evidence in the closing marker. Continue independent tasks; apply the dependency rule below to the others. When every task is externally blocked, `SKILL.md` § *When to Stop* applies.

- **Dependents.** A task depends on a deferred task only when it uses something that task would have made — a file, a module, an interface it calls. Defer it too, and commit nothing for it. A `**Dependencies:**` line is the plan's claim about that, not the test. A task that uses nothing the deferred task would have made is built even when the line names that task, and its `Developer Review Notes` entry says why. The task's own text saying it is independent is evidence of that, not a second test.
- **The blocked case stays in the tree.** Tests that state it are committed as written, under `developer: task <N> <slug> — red`. Any partial code kept for the task is committed as `developer: task <N> <slug> — deferred`, never under `— green`, `— refactor` or a plain subject, because those say the task landed (`SKILL.md` § *A task's commits*). Nothing is deleted, weakened, skipped, deselected or marked expected to fail, and no guardrail, threshold or property is loosened to get past the block.
- **No document is edited.** Not the change's `change_spec.md`, `change_design.md` or `tl_instruction.md`, not any document under the product's docs, and not any `*_open_issues.md`. For each blocked task the marker body carries the evidence — the command run and what it returned — and may propose a fix, marked *not applied* (§ *The closing commit* of this prompt).
- **An instruction's own "stop" adds no halt or deferral.** The one exception is a `No allow rule:` line on a write into another repository, which defers the task. Resolve its reason through `prompts/review.md` Step 1b and this section; the word alone establishes no external impediment.
- **A blocked case stays failing.** A blocked case that fails is left failing, and it is never made to pass by excluding, skipping or deselecting it. The close's whole-suite run sees it, and a red there stops the walk at the close (`close-suite-red`), whatever the `Deferred:` lines say.

## Closing commit text

What follows is the part of the closing commit's form that this phase uses. The closing commit itself is made at the close.

<!-- closing commit text -->

## Error Handling

| Error | Likely Cause | Action |
|-------|-------------|--------|
| Task uses what a deferred task would have made | A task it uses the output of failed or was deferred (§ *Deferring a task*, Dependents) | Defer this task too: `Deferred: task <N> — depends on task <M> — <record>`; commit nothing for it |
