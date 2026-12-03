# change-blind-review — unattended launch

What `<CORE>/launchers/skill/launcher.sh` reads to start this skill as a detached run:
`<CORE>/launchers/skill/launcher.sh change-blind-review <project> <key>`, from the instance root. The
launcher reads only the lines that begin with a field's label; the field names and what each accepts
are stated in its own header.

**Agent:** product-owner
**Arguments:** <project> <key>
**Prompt:** invoke the change-blind-review skill for the {project} project, change key {key}.

`product-owner` is the one seat the skill runs in (`SKILL.md` § *Posture*). A detached run is a fresh
process, which is what makes the review blind. The model and effort it runs on are
`intelligence/<provider>.md`'s, beside this file. The chain launches it as its `spec-review` step,
directly after `specs`, and the command above starts it by hand. The skill finds the change folder
under `.worktrees/<key>/` from the checkout it is launched from (`SKILL.md` § *Input*), so the prompt
names the project and the key and nothing else.
