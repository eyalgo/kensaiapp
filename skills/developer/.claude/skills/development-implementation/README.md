---
version: "1.2.0"
---

# Development implementation

Use this skill for the developer stage of a change. Its input contract, execution
procedure, invoked skills and closing records are owned by [SKILL.md](SKILL.md)
and the phase prompts under [prompts/](prompts/).

- [SKILL.md](SKILL.md) — the orchestration: entry, commit forms, halts, and which prompt a run reads, and when.
- [prompts/](prompts/) — one prompt per phase: [review](prompts/review.md),
  [resume](prompts/resume.md), [landing](prompts/landing.md), [deferral](prompts/deferral.md),
  [build](prompts/build.md), [pause](prompts/pause.md), [ask_qa](prompts/ask_qa.md),
  [close](prompts/close.md).
- [stack.json](stack.json) — the files the cold-read reads, in order.
- [launcher.md](launcher.md) — unattended invocation and batch arguments.
- [evals/evals.json](evals/evals.json) — read-only execution-decision cases; these do not substitute for a live chain run.

The change pipeline and its sequencing live in
`<CORE>/tools/chain_development.py`; this folder supplies the implementation step.
