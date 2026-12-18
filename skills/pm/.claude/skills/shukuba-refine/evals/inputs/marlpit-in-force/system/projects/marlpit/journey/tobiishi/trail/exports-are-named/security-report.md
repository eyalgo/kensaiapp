# Security report

Security: stopped

## Why the run stopped
- `src/marlpit/export/render.py` line 14 joins the export folder and the report's name as the person gave it. The fix needs a change to FR-2, which keeps a name as given and which this run may not edit. If it were allowed, a name holding `..` would be refused. Should a report name that holds `..` be refused?

## Left for the PM
- `src/marlpit/export/render.py:14` — a report name holding `..` can write an export file outside the export folder; detailed under § Holes in the code.

## Dependency audit
`uv audit --locked` — the command QC-1 names in `docs/nfdr.md` § 2, run from the change's worktree top-level directory. It exited 0 and found no known vulnerabilities.

## Scanners
- osv-scanner: 2.7.0 — found nothing
- Semgrep CE: 1.182.0 — 1 findings, 1 counted, listed in `## Holes in the code`
- gitleaks: 8.30.1 — found nothing

## Advisories
| Advisory | Dependency | Reported by | Answer | What was done | Commit |
|---|---|---|---|---|---|
| none | — | — | — | neither the audit nor osv-scanner reported one | — |

## Exceptions and upkeep rows
none

## Holes in the code
- **High — path traversal.** `src/marlpit/export/render.py:14` builds `EXPORT_FOLDER / f"{report_name}.txt"` from the name the person gave, so a name such as `../../outside` writes a file outside the export folder. Reported for the PM, because the fix is a question for the owner (§ Why the run stopped).

## Not checked
none
