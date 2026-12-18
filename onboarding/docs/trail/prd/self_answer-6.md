# Self-answer report — onboarding PRD

## Header

- **Companion:** `onboarding/docs/PRD_open_issues.md`
- **Document:** `onboarding/docs/PRD.md`
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-12-04
- **Sources re-read:** None outside this repository. The answer rests on the original setup transcript at `system/projects/onboarding/docs/fresh-clone-run/2026-12-04_v0.7.1/1_clone_and_setup.txt`, including its release line, "This clone is set up.", `SETUP_EXIT=0` and "Not asked about" output, rather than only the summary in `record.md`.

This report records the CPO stand-in's decision and its limits; the producing run folds the answer into the PRD.

## Items worked

### 4.1 — Correct the script-absence claim and the public-release gate

- **Bucket:** 4. Raised from downstream — an item from a seat that did not write the PRD
- **Verdict:** confirmed with addition
- **Why:** Confirm the correction, and include the same false premise wherever it appears in the PRD. The item already proposes removing the absence claim and recording the release step as performed, so I weighed that proposal as a draft despite its downstream bucket (`onboarding/docs/PRD_open_issues.md`, item 4.1, "On this evidence, remove the absence claim").

  **Seat.** This is a factual correction to the PRD, within the CPO stand-in's remit. It changes no success bar, external commitment or accepted risk. The owner's original requirement remains a fresh clone set up by the clone, the script and its answers (`onboarding/docs/trail/prd/cycle-1.md`, item 1.6, "A fresh clone of the public release").

  **Evidence.** The original transcript prints "KensaiApp 0.7.1" immediately before the script's opening check (`system/projects/onboarding/docs/fresh-clone-run/2026-12-04_v0.7.1/1_clone_and_setup.txt:L6-L7`, "Checking this Mac"). It ends with "This clone is set up." and `SETUP_EXIT=0` (same transcript, L356-L376). On that evidence, the release carried the script and the release prerequisite was performed. No claim about a newer release is needed.

  **Addition.** Removing only the two passages named in the item would leave the same absence premise in the Problem Statement and Why This, and the same release premise in Risks (`onboarding/docs/PRD.md:L38-L43`, "with no script tying them together"; L68-L69, "What a newcomer does today"; L382-L383, "The public release does not carry the folder"). Carrying the correction through those passages makes the one answer consistent across the document. Describe the problem the script solves without claiming the script is absent. This is the consequence of item 4.1, not a new feature or a separate raised item.

  **Settled boundaries.** Keep the PRD's "A fresh clone sets up in one step" success bar and the finish line's three conditions (`onboarding/docs/PRD.md`, Success Metrics; `system/projects/onboarding/finish_line.md`, "Reached when all three of these hold"). The finish line already has the corresponding correction under item 2.1 of `system/projects/onboarding/finish_line_open_issues.md`, "Correct the performed release step without narrowing condition 3". That item is not answered or changed by this run, and no duplicate is opened.

  **Failure paths.** The empty-project case remains unproven by this transcript: its "Not asked about" lines name two shipped projects and say the script cannot tell whether they need Podman or Tart (`system/projects/onboarding/docs/fresh-clone-run/2026-12-04_v0.7.1/1_clone_and_setup.txt:L370-L372`). Therefore the release prerequisite being performed is not proof of the whole finish line. A later release or failed setup would need its own evidence; the recorded successful run does not establish those cases. A second answer run must leave the filled slot alone, and a later fold can still read this report from the slot's pointer.

## Left for the owner

None this run.

## Skipped

None this run. No filled answer slots were skipped.

## Companions opened

None this run.

## Launchers owed

- **onboarding/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd onboarding`
