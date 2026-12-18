# development-implementation — unattended launch

What `<CORE>/launchers/skill/launcher.sh` reads to start this skill as a detached run:
`<CORE>/launchers/skill/launcher.sh development-implementation <project> <key> [<after>] [<checked>]`, from the instance root.
The launcher reads only the lines that begin with a field's label; the field names and what each accepts
are stated in its own header.

**Agent:** developer
**Arguments:** <project> <key> [<after>] [<checked>]
**Settings:** KENSAIAPP_RESUME_AFTER={after} KENSAIAPP_RESUME_CHECKED={checked}
**Prompt:** invoke the development-implementation skill for the {project} project, change key {key}.[ Tasks 1–{after} are committed; start at task {after}+1.][ An earlier resumed run already checked tasks 1–{checked}; check tasks {checked}+1 to {after} only.]

`<after>` is the number of the last task already committed. The chain fills it from one of two places
(`<CORE>/tools/chain_development.py`): after a pause, from that run's pause commit
(`developer: <key> — implementation paused after task <N>`), and at a start, from the change branch's
landing commits (`DiskReader.resume_after`). A first launch with no task landed gives none, and the
bracketed segment is dropped whole, so the prompt is the one it always was. The launcher substitutes text and does not compute, so the prompt says
`{after}+1` and the run reads the task number off it (`SKILL.md` § *Which prompt a run reads, and when*, and `prompts/resume.md`).
The same values reach the run as `KENSAIAPP_RESUME_AFTER` and `KENSAIAPP_RESUME_CHECKED`, which `phase_prompt.py resume` reads.

`<checked>` is the last landed task a resumed run has already checked, and only a launch with
`<after>` gives it. The chain reads it off the branch (`DiskReader.checked_through`): a pause of `N`
with a task above `N` landing after it is the proof the run resumed there checked tasks 1–`N`. None
is given when no resumed run has finished a check, and its segment is dropped whole, so the run
checks every landed task, as it always did (`prompts/resume.md`).

`developer` is the seat the chain runs this step in (`<CORE>/tools/chain_development.py`
`CHANGE_STEPS`). The model and effort it runs on are `intelligence/<provider>.md`'s, beside this file.
