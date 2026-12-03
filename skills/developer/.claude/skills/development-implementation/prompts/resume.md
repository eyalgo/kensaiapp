---
version: "1.0.0"
---

# Resume check — the tasks a launch declares committed

`SKILL.md` § *Which prompt a run reads, and when* sends a run here. This prompt holds the resume check of landed tasks.

**`Tasks 1–<N> are committed; start at task <N>+1` locates progress; it does not certify completeness.** The chain derives that offset from a pause or landing commits. Step 1 and Step 1b (`prompts/review.md`) run in full: check the tasks declared committed against their current code and proof using **A landing commit** (`prompts/landing.md`) — every one of them, unless the prompt also says `An earlier resumed run already checked tasks 1–<M>; check tasks <M>+1 to <N> only.` Then check those and take tasks 1–`<M>` as checked. The chain gives `<M>` only where a task above it landed after the pause that named it, which proves the run resumed there finished its own check. The scope bounds the check, never the repair: a defect in an earlier task that this run's own work shows up is still repaired (`prompts/build.md` § *Work and repair*). Reopen any that fail that check, record the evidence in Developer Review Notes, and finish them before continuing at `<N>`+1. Keep valid prior work; do not repeat it merely because the session is fresh.

| Check | Action when gap found |
|---|---|
| A resumed task the launch prompt leaves to check (the batch scope above) is declared committed, but its code or proof does not satisfy the task | Apply **A landing commit** (`prompts/landing.md`) to the current implementation; reopen the task and record the missing requirement and the earlier commit. A commit subject does not override the contract |
