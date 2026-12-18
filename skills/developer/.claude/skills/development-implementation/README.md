---
version: "1.3.1"
---

# Development implementation

Use this skill for the developer stage of a change. Its input contract, execution
procedure and invoked skills are owned by [SKILL.md](SKILL.md) and the phase prompts
under [prompts/](prompts/). Its closing commit's form and record come with the close.

- [SKILL.md](SKILL.md) — the orchestration: entry, the task and pause commit forms, halts, and which prompt a run reads, and when.
- [prompts/](prompts/) — one prompt per phase: [review](prompts/review.md),
  [resume](prompts/resume.md), [landing](prompts/landing.md), [deferral](prompts/deferral.md),
  [build](prompts/build.md), [pause](prompts/pause.md), [ask_qa](prompts/ask_qa.md),
  [ask_architect](prompts/ask_architect.md), [close](prompts/close.md).
- [prompts/closing_commit.md](prompts/closing_commit.md) — the closing commit's form and record, written once. It is
  no phase's prompt and a run never opens it: `phase_prompt.py` prints, in the slot of each prompt that has one,
  the part that phase uses, and the close prints all of it.
- [stack.json](stack.json) — the files the cold-read reads, in order.
- [launcher.md](launcher.md) — unattended invocation and batch arguments.
- [evals/evals.json](evals/evals.json) — read-only execution-decision cases; these do not substitute for a live chain run.

The change pipeline and its sequencing live in
`<CORE>/tools/chain_development.py`; this folder supplies the implementation step.
