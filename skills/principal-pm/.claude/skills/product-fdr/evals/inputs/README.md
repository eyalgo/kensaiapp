# product-fdr eval fixtures

Input material for `../evals.json`. Each folder is a product the skill is pointed at through its
`project.md`.

## `trimly-reentry-marks/` — case 4 (who gave each answer)

A Trimly product with a settled PRD, a finish line, an existing FDR at Version 1 with the decisions document its product decisions trace to, and an answered companion carrying three filled slots that differ only in how they end: 1.1 (link lifetime) ends `(owner's answer)`, 2.1 (reserved slugs) ends `(stand-in answer, not the owner's)`, and 2.2 (who may delete a link) carries neither mark. Re-running `product-fdr` should cite each answer by its giver. What the folded FDR must say lives in `../evals.json`, case 4, and nowhere in the fixture.
