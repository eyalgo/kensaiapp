---
version: "1.0.0"
---

# product-card — Codex intelligence

**Model:** gpt-5.6-terra
**Effort:** medium

## Why

The skill derives card fields and a README from existing product documents, following the
precedence rules in `../prompts/rich.md`. The worker model at medium effort is the starting
choice for applying those rules through a bounded tool loop. It must preserve fields it does
not own and leave unsupported values unchanged; it does not decide the product's architecture.
