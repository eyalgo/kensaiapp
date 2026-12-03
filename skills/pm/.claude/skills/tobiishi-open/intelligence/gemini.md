---
version: "1.1.0"
---

# tobiishi-open — Gemini intelligence

This file owns this skill's Gemini model and effort selection.

**Model:** gemini-3.1-pro-low
**Effort:** low

## Why

Selection by Gemini, 2026-09-29, for the work defined in `skills/pm/.claude/skills/tobiishi-open/SKILL.md:L3-L6`
(frontmatter `description`).

Opening a change also decides its lane, small or full, a judgment that sets what the whole walk costs.
The owner's call, 2026-11-20, moved the Claude file to Opus at medium effort. On Gemini the model
names carry their own effort, and no pro model at medium exists: `gemini-3.1-pro-low` is the one
`core/tools/model_assignment.py` gives Opus's slot, and `gemini-3.1-pro-high` is the slot above it.
A `small` label is checked again after the build by `development-code-integrity`; a `full` one is not.

Selection guidance: [Gemini models](https://ai.google.dev/gemini-api/docs/models/gemini).
