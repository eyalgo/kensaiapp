# PRD open issues — onboarding

> Companion to `PRD.md`. Answer inline, commit this file, then re-run `product-prd`.
> The producing run preserves answered companions in `trail/prd/` before folding them;
> absence of this companion is the done signal.
>
> No producing run wrote this companion. The Principal PM opened it on 2026-12-04 during
> `nemawashi-refine` for `onboarding · nemawashi · 2026-11-27_define-the-product`, because
> the release gate and script-absence claim conflict with the setup transcript cited in item 4.1.

## 1. Open issues — product-defining questions with no answer yet

None.

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

None.

## 3. Directives — an external action the owner confirms as a gate

None.

## 4. Raised from downstream — an item from a seat that did not write the PRD

### 4.1 Correct the script-absence claim and the public-release gate

- **Raised by:** Principal PM — 2026-12-04.
- **Tracked by:** `onboarding · nemawashi · 2026-11-27_define-the-product`.
- **What it blocks:** a docs cut grounded in current product facts. This is a correction, not a change to the fresh-clone success bar.
- **Where it shows:** `PRD.md:L30-L33`, § Purpose, says "the script does not exist"; § Gates & External Dependencies, `PRD.md:L400-L405`, says the public release carrying onboarding is "Not yet performed". The setup transcript `system/projects/onboarding/docs/fresh-clone-run/2026-12-04_v0.7.1/1_clone_and_setup.txt:L6-L7` names release commit `8e180302d10530af02425aa4b942090c2142a477` and runs the setup; its L356 says "This clone is set up." On this evidence, remove the absence claim and update the release gate to the performed release step. Keep the no-project proof separate: `system/projects/onboarding/docs/fresh-clone-run/2026-12-04_v0.7.1/record.md`, § 6, says that case was not shown because the release ships two projects. This item does not declare the whole finish line reached.
- **If a document has to be written:** none — `product-prd` folds the correction into the PRD; the finish line has its own companion item 2.1.
- **Answer:** Correct the absence claim and mark the release step performed on the recorded 0.7.1 release: the setup transcript names that release, runs the script and ends with "This clone is set up." and `SETUP_EXIT=0` (`system/projects/onboarding/docs/fresh-clone-run/2026-12-04_v0.7.1/1_clone_and_setup.txt:L6-L7,L356-L376`). Describe the script's purpose in the present tense, and carry the same correction through the Problem Statement, Why This and Risks wherever they repeat the premise that newcomers have no setup script or no release carrying it (`PRD.md:L32-L43,L68-L69,L382-L383`). Preserve the fresh-clone success bar and every finish-line condition. This evidence establishes the performed release step, not completion of the whole product: the transcript names two shipped projects under "Not asked about" (`system/projects/onboarding/docs/fresh-clone-run/2026-12-04_v0.7.1/1_clone_and_setup.txt:L370-L372`), so it does not prove the no-project case. The finish line's existing companion item 2.1 carries its corresponding correction (`system/projects/onboarding/finish_line_open_issues.md`, "Correct the performed release step without narrowing condition 3"); do not fold that document in this PRD run. Reasoning: `trail/prd/self_answer-6.md` (stand-in answer, not the owner's)

**How it closes.** `product-prd` folds the answer on its next run and clears this companion when nothing remains unresolved.
