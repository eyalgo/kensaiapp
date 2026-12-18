---
version: "1.3.0"
---

# Resume check — the tasks a launch declares committed

`SKILL.md` § *Which prompt a run reads, and when* sends a run here. This prompt holds the resume check of landed tasks.

**`Tasks 1–<N> are committed; start at task <N>+1` locates progress; it does not certify completeness.** The chain derives that offset from a pause or landing commits. Read the range against the list `task_slice.py tasks` gives: `1–<N>` are the listed tasks at or below `<N>`, and `<N>`+1 is the first task listed above `<N>`. Step 1 and Step 1b are made as `prompts/review.md` says, and a saved review result that counts is used as it says there: this run then makes neither the language resolution nor the `Design coverage:` line again. In either case, take each task to be checked from its slice, with `task_slice.py task <N>`, or `unit` on a change whose design needs no plan (`prompts/review.md` § *How a run takes the three documents*), and check the tasks declared committed against their current code and proof using **A landing commit** (`prompts/landing.md`) — every one of them, unless the prompt also says `An earlier resumed run already checked tasks 1–<M>; check tasks <M>+1 to <N> only.` Then check those and take tasks 1–`<M>` as checked. The chain gives `<M>` only where a task above it landed after the pause that named it, which proves the run resumed there finished its own check. The scope bounds the check, never the repair: a defect in an earlier task that this run's own work shows up is still repaired (`prompts/build.md` § *Work and repair*). Reopen any that fail that check, record the evidence in Developer Review Notes, and finish them before continuing at `<N>`+1. Keep valid prior work; do not repeat it merely because the session is fresh.

| Check | Action when gap found |
|---|---|
| A resumed task the launch prompt leaves to check (the batch scope above) is declared committed, but its code or proof does not satisfy the task | Apply **A landing commit** (`prompts/landing.md`) to the current implementation; reopen the task and record the missing requirement and the earlier commit. A commit subject does not override the contract |
