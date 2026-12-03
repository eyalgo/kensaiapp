---
version: "1.1.0"
---

# Landing — the completion check and a task's suite runs

`SKILL.md` § *Which prompt a run reads, and when* sends a run here. This prompt holds the completion check and a task's suite runs, which the resume check, the build and the close use.

## A task's suite runs, on a card that names a unit-tier command

**Which section governs is decided by the run's unit-tier call, not by reading the card.** The call is made only in a change with planned tasks (`SKILL.md` § *Execution context*). Where it exited `0`, this section governs. Where it exited otherwise, or the run made no call because the change has no planned tasks (a small change, or one whose design needs no plan), the next section governs, whatever the card's line says. Read *the card names a unit-tier command* in these files as *the call printed one*.

**Where the call printed a unit-tier command, every suite run a task makes runs that command, exactly as the call printed it, and never the card's `Test command:`.** That holds for every suite run a task makes before its landing commit: its `#### Verification gate`, a preserving relocation's baseline-green and green-again runs, and a gate run again after a repair. It holds in every lane, whatever the task's gate text names, a narrowed or partial command included. Where the gate named some other command, record that in `Developer Review Notes` as `Task <N> gate replaced — the plan's gate was <what it named>; ran the unit-tier command instead`, as the next section records a narrowed gate. The whole suite runs only at the close, which the chain runs after the security step. A task's red-phase run of its own new tests is not a suite run, and keeps the invocation it has.

**A task's `Red at baseline:` tests may lie outside the unit tier**, a preserving task's and a red-at-baseline task's (lane f) alike. Run each such test by its id beside the baseline run, to see it red before the task's work and green after. That run is not a suite run.

## A task's suite runs, on a card that names none

**Where the run holds no unit-tier command, every suite run a task makes is narrower than the whole suite: the tests the gate names by their ids, or the narrowed command it names.** Run it as the gate writes it, before the landing commit, in every lane. No task runs the card's whole `Test command:`. A gate that names the card's whole `Test command:`, as a plan written before the close ran the whole suite could, is not run as written: run the task's own tests by their ids in its place, and record it in `Developer Review Notes` as `Task <N> gate narrowed — the plan's gate was the whole Test command:; ran <what was run> instead`. A task's red-phase run of its own new tests keeps the invocation it has.

## A landing commit

**A task earns a landing commit only when its whole resolved contract is delivered.** Before writing that commit, compare the implementation and proof with the task's responsibility and each required assertion or review criterion, then run its verification gate. Read the assertions themselves: an absent test cannot fail, and a correctly named test can still omit the required check. Record the requirement-to-proof mapping in the landing commit body, using tests or reviewed code as appropriate to the lane. Structural and preserving tasks keep their own gate; do not invent new tests for them.

**An incomplete task returns to `prompts/build.md` § *Work and repair*.** If an earlier commit claimed it landed, retain that history and record the correction with its evidence in the marker's `Developer Review Notes` (`prompts/resume.md`'s reopened-task note is this); apply the current completion check before declaring it delivered.

**A deferral must not hide delivered work.** Ordinarily a deferred task has no landing subject. If it has one, the closing marker's Developer Review Notes must identify that commit, the unmet contract requirement, and the code or proof that falsifies the claim. A reader checking the deferral verifies that evidence against the current tree; an assertion that the old commit was wrong is not enough. A task that now satisfies the completion check cannot remain deferred.
