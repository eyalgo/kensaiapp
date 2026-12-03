# development-specs — unattended launch

What `<CORE>/launchers/skill/launcher.sh` reads to start this skill as a detached run:
`<CORE>/launchers/skill/launcher.sh development-specs <project> [<key>]`, from the instance root. The launcher
reads only the lines that begin with a field's label; the field names and what each accepts are stated
in its own header.

**Agent:** product-owner
**Arguments:** <project> [<key>]
**Prompt:** invoke the development-specs skill for the {project} project[, change key {key}].

`product-owner` is the one seat the skill runs in (`SKILL.md` § *Input*). The model and effort it runs on are `intelligence/<provider>.md`'s, beside this file. The key is optional, and whether it is given decides which run this is (`SKILL.md` § *Input*, "Which run the invocation names"). Given the project alone, the skill finds the single active change itself and writes its spec, and the prompt names no key. The chain's `specs` step launches it that way. Given a key as well, the run is the fold run, which folds that change's `spec-review.md` into its `change_spec.md`, and the prompt names the key. The chain's `spec-fold` step launches it that way.
