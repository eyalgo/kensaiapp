---
version: "1.1.0"
---

# Pause — the context cap

`SKILL.md` § *Which prompt a run reads, and when* sends a run here. This prompt holds the pause at the context cap.

## Pausing at the context cap

**First: is a task still to build?** When every task has landed or been deferred, this is no pause: finish what is left and close (`prompts/close.md` Step 3), with no pause commit (`SKILL.md` § *Which prompt a run reads, and when*, the context cap's paragraph). Otherwise:

1. Finish the task in progress, through its last commit and step 7's clean-tree check (`prompts/build.md`). Never start the next one. Leave the task half-built only when you cannot reach its landing commit before the run ends: then commit what you have — its failing tests under `— red`, any work after them under `— in-progress` (`SKILL.md` § *A task's commits*, the commit-per-task rule) — and pause. The next run finishes it. On a relaunch that has landed no task yet, that pause names no later task than the last one, and the chain halts the walk on it (below), so on such a run a half-built pause ends the walk rather than handing it on.
2. The pause commit, its read-back, the tree check and the end, which are items 2–4: `SKILL.md` § *Commit forms*, *The pause commit*.

The chain reads `<N>` off the pause commit and relaunches the rest (the batch-scope rule in `prompts/resume.md`). A relaunch that pauses again makes another pause commit, with its own `<N>`, which must be a later task than the last pause named: a relaunch that lands no task before it pauses halts the walk.

## Closing commit text

What follows is the part of the closing commit's form that this phase uses. The closing commit itself is made at the close.

<!-- closing commit text -->

## Critical Rules

- **The context cap's notice is a pause, taken at a task boundary where the task can land first, and otherwise with the task's failing tests committed as its red. Once no task is left to build, it pauses nothing: the run closes.** Follow § *Pausing at the context cap*. `prompts/resume.md`'s batch rule also owns how a relaunch checks prior progress; `prompts/close.md` Step 3 owns carrying the pause records into the closing marker.
