---
version: "1.0.0"
---

# change-blind-review — Ollama intelligence

The model a run of this skill goes at on `ollama` — Claude Code aimed at the Ollama server on the
owner's own machine.

**Model:** qwen3.8:27b

## Why

The owner's call, 2026-10-08: every skill with an `intelligence/` folder runs on a local model when
routed to `ollama`. The review reads the spec `development-specs` writes, to the depth that skill wrote
it, so it runs on the model `development-specs/intelligence/ollama.md` declares, which that file takes
from the opus tier of `core/tools/model_assignment.py`'s `ollama` table.

No effort is set, as that file sets none. Whether Ollama turns Claude Code's `--effort` into a thinking
budget is unmeasured.
