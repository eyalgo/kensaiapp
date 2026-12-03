# stations-from-seed — unattended launch

What `<CORE>/launchers/skill/launcher.sh` reads to start this skill as a detached run:
`<CORE>/launchers/skill/launcher.sh stations-from-seed <project> [<review-path>]`, from the instance root. The launcher
reads only the lines that begin with a field's label; the field names and what each accepts are
stated in its own header.

**Agent:** pm
**Arguments:** <project> [<review-path>]
**Prompt:** invoke the stations-from-seed skill for the {project} project[, folding the seed's blind review at {review-path}].

`pm` is the one seat the skill runs in (`SKILL.md` § *Posture*). The model and effort it runs on are `intelligence/<provider>.md`'s, beside this file. The prompt names the project, and names the seed's blind review when the launch is given one. The seed it splits
is the single picked item at that project's `journey/nemawashi/` root, which the skill resolves itself
at Step 1. The review is the file the walk read when it found the fold owed. The walk's `route-fix` step gives it. The walk's `route` step, which cuts the route and has no review to fold, gives the project alone.
