# FDR — Trimly

**Status:** Draft
**Owner:** Principal PM
**Version:** 1 — the first authoring of Trimly's behavioural contract.
**Inputs read:** PRD Settled · Finish line Settled

> The FDR is the product's behavioural contract. Every entry carries a stable typed ID and every rule
> and product decision an inline trace tag.

---

## Description

Trimly is a team link-shortener with click analytics for small marketing teams. Teams turn a long
campaign URL into a branded short link, share it, and read per-link analytics. The behaviour below
serves the PRD's goals G1 to G4.

---

## Rules

### Links

- **R-1:** A workspace member creates a short link from a destination URL; the link belongs to the workspace, not to the member. *(traces to: PRD § 4 F1, F3)*
- **R-2:** A custom slug, where the member gives one, is unique within the branded domain; a duplicate is refused and no link is created. *(traces to: PRD § 4 F1)*
- **R-3:** A request for a short link's address redirects the visitor to the link's destination. *(traces to: PRD § 4 F1)*
- **R-4:** A link that has received no clicks for 12 months is purged along with its click history. *(traces to: PRD § 5)*
- **R-5:** A link a member deletes stops redirecting. *(traces to: PRD § 4 F1)*

---

## Product decisions

- **PD-1:** A slug that names a Trimly page, such as `login` or `billing`, is reserved and cannot be chosen as a custom slug. *(traces to: fdr_decisions.md D-1)*
- **PD-2:** Any member of a workspace may delete any of the workspace's links, whoever created them. *(traces to: fdr_decisions.md D-2)*

---

## Out of scope

- **OOS-1:** A public or developer API. *(traces to: PRD § 6)*
- **OOS-2:** Per-workspace custom domains. *(traces to: PRD § 6)*

---

## FDR Review Notes

- **RN-1:** PRD § 4 F5 says a link never expires and PRD § 5 says an inactive link is purged. R-4 follows § 5 and the conflict is raised in the companion, item 1.1.
