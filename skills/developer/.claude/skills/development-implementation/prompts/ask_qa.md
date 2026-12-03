---
version: "1.1.0"
---

# Ask — QA's scenarios

`SKILL.md` § *Which prompt a run reads, and when* sends a run here. This prompt holds the ask of QA's step.

#### Asking QA to change its scenarios

**Ask QA to change its scenarios when the change cannot be built as its spec and plan state unless one of QA's scenarios, or a step definition it runs on, changes.** QA's scenarios are the change's behaviour scenarios, which QA's step committed as the change's red before the design was written. A change QA's step applied to can instead carry a **no-reach record**, whose `No reach:` line says why the recorded way in reaches none of the change's behaviours. Where the run finds a behaviour that way in does reach, ask too: the ask runs QA's step again, which writes the scenarios or revises the record.

**The ask is made only on a change QA's step applied to.** A change QA's step passed has no scenarios, and the chain turns that ask down. Before asking, confirm the step applied:

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/chain_development.py" --qa-applies <key> \
  --instance-root "<instance-repo>" --project <project>
```

Exit 0 means QA's step applied, and the run may ask. Exit 1 means it did not, so the change has no scenarios to change, and the run makes no ask. On any other exit the run makes no ask, records the command's message in `Developer Review Notes`, and goes on as a run that left no ask.

**The developer asks at most once on one change.** Once an ask from the developer has been accepted, the chain turns down a second ask from it.

**The ask says why.** Its whole text is its reason, in plain text. The reason names the scenario or step definition that must change, what must change in it, and why the run cannot go on without that change. On a no-reach record it names the `No reach:` line, the behaviour the recorded way in reaches, and how. The chain turns down an ask with no reason. An ask whose text is only spaces and blank lines has no reason.

**Write the ask at the path this command prints, and at no other:**

```bash
"<CORE>/tools/locked_python.sh" "<CORE>/tools/chain_development.py" --qa-ask-place <key> \
  --instance-root "<instance-repo>" --project <project>
```

`<instance-repo>` is the main checkout, as `SKILL.md` § *Ask the chain before the marker is committed* defines it, and never `$WORKTREE`. Given the change worktree, the command exits 2 and prints no path. The run composes no path for the ask of its own. Leave the ask uncommitted. The chain reads it when the run ends.

**When that command exits non-zero, the run leaves no ask.** It writes the reason at no other path. It records the command's message in `Developer Review Notes` and goes on as a run that left no ask.

**The ask is the run's last act.** Before writing it, commit what the run has, in the forms `SKILL.md` § *Commit forms*, `A task's commits`, states: a task's failing tests under `— red`, and any work after them under `— in-progress`. The commits made before the ask stand. After the ask the run makes no commit: no `implementation complete` closing commit, and no pause commit. An ask is not a halt, so the run writes no `halt_report.md` for it. Then end the run.

**The chain answers the ask when the run ends.** An accepted ask runs QA's step again. Once the chain accepts QA's new red, the walk comes back to the developer in a new run of this skill. A turned-down ask lets the run's end count as it would with no ask left.

## Critical Rules

- **An ask of QA's step is the developer's only way back to QA's files.** It is made only as § *Asking QA to change its scenarios* says: on a change QA's step applied to, at most once, with its reason, at the path `--qa-ask-place` prints, and left uncommitted. The run ends at the ask, makes no commit after it and writes no `halt_report.md` for it.
