# FDR open issues — Trimly

> Companion to `fdr.md`. The Principal PM authored the FDR non-interactively. This file holds what the
> run could not settle from its inputs.
> **Answer inline** — fill each **Answer** / **Confirm or override** slot — **commit this file**, then
> re-run `product-fdr`. It folds your answers into the FDR and drops the resolved items. When nothing is
> left open, `product-fdr` **deletes this file**: no file = the FDR is done.
>
> Your answers are never thrown away. Each time the Principal PM folds them in, it first copies this
> file whole to `docs/trail/fdr/`.

---

## 1. Open issues — behavioural questions with no answer yet

### 1.1 Do links ever expire?
- **Why it matters:** R-4 and R-5 depend on it. The PRD contradicts itself: F5 says a link never
  expires, and § 5 purges a link with no clicks for 12 months. Only one can hold.
- **Answer:** Links never expire, because a printed link must resolve forever. Drop the purge of
  inactive links entirely. (owner's answer)

## 2. Choices to confirm — the Principal PM drafted a best-effort answer; confirm or override

### 2.1 Reserved slugs
- **Drafted into the FDR:** PD-1 — a slug that names a Trimly page cannot be chosen as a custom slug.
- **Rationale:** the PRD says a slug is unique within the branded domain and names no reserved word;
  the draft keeps Trimly's own pages reachable.
- **If overridden:** PD-1 and the refusal in R-2 change.
- **Confirm or override:** confirm (stand-in answer, not the owner's)

### 2.2 Who may delete a link
- **Drafted into the FDR:** PD-2 — any member of the workspace may delete any of its links.
- **Rationale:** the PRD says links belong to the workspace, not to the member who made them.
- **If overridden:** PD-2 and R-5 change.
- **Confirm or override:** override: only the member who created a link, and an admin, may delete it.
