---
version: "1.0.0"
---

# change-blind-review — Claude intelligence

The model and effort a run of this skill goes at on Claude — the file `<CORE>/launchers/skill/launcher.sh` reads.

**Model:** claude-opus-5-5
**Effort:** high

## Why

The review reads the spec `development-specs` writes, to the depth that skill wrote it, so it runs on the model and effort `development-specs/intelligence/claude.md` declares. Without this review, the first reader of the spec that did not write it is the audit, after the code (`SKILL.md` § *Purpose*). The same pair is the one the route's blind review, `stations-blind-review`, runs on.
