---
version: "1.0.0"
---

# product-card — Claude intelligence

**Model:** claude-sonnet-5-5
**Effort:** medium

## Why

The skill derives card fields and a README from existing product documents, following the
precedence rules in `../prompts/rich.md`. Sonnet at medium effort is the starting choice for
this bounded synthesis and file-editing task. It applies upstream decisions rather than
making new architecture decisions; downstream skeleton creation consumes the fields directly.
