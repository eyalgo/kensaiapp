# Self-answer report — PRD.md

## Header

- **Companion:** onboarding/docs/PRD_open_issues.md
- **Document:** onboarding/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-12-01
- **Sources re-read:** None. The one answer rests on files in this repository, not on an outside source.

## Items worked

### 4.1 — The Problem Statement places the doctor and the install list where they no longer are

- **Bucket:** 4. Raised from downstream — an item from a seat that did not write the PRD
- **Verdict:** answered
- **Why:** Correct both places, and keep the Problem Statement about the problem as it stood before
  onboarding. The item is this run's to answer: the edit lands in the PRD itself, it commits nothing
  to anyone outside the document, and it corrects a stated path that is now false rather than
  widening the document, so the "not until it occurs" rule does not apply. The item offered a fix
  rather than a confirm-or-override draft, so this is answered, with its proposal weighed as a lean.
  - *The facts hold.* `git ls-files` lists `onboarding/Brewfile`, `onboarding/doctor.sh` and
    `onboarding/test_doctor.py`. `core/tools/doctor.sh` and the root `Brewfile` are gone. The move
    landed in the developer's "task 3 the-move — green" commit and was sealed. The moved doctor's
    header still says it checks six tools and exits 1 when any is missing, and its gh note still
    names only a use in an archived proposal. So the statements at `:45-48` are still true, and only
    the path is wrong.
  - *`:45-48`.* The pointers name `onboarding/doctor.sh`, as the item asks. I added one thing to the
    item's proposal. The PRD's own Core Features and Success Metrics have onboarding rewrite this
    doctor into four groups that fail only for a required tool. Once that lands, "fails when any of
    six tools is missing" is false of `onboarding/doctor.sh`, and the corrected pointer goes stale
    again. So the paragraph should describe the doctor before onboarding changed it, which stays
    true after the rewrite.
  - *`:58-60`.* Of the item's two options, I chose "say it describes the state before they moved".
    Writing "they sit in `onboarding/`" would leave the paragraph stating a problem that no longer
    exists ("nothing on disk says which tools are for the person"), and the Problem Statement is the
    product's reason for existing. The Purpose (`:28-30`) and the Risks (`:366-367`) already record
    the move, so the past-tense reading agrees with them.
  - *Checked against the settled record.* The answer agrees with § Success Metrics, "It is all in one
    place", with § The folder, and with § Scope (In). The PRD's other `core/tools/` mentions were
    read and left as they are: `watch_agent.py` and `locked_python.sh` are machinery that stays in
    core, and the Purpose, Scope and Risks lines describe the move itself. None is a stale place.
  - *Failure paths.* The stale case is the doctor's rewrite, covered above. If the doctor moves again,
    that is a new false fact, and a later round catches it. There is no empty, concurrent or refused
    case: this is a sentence correction.
  - *Close call.* I nearly took the item's proposal as it stood, which is to repoint the paths and
    keep the present tense. What decided it is that the PRD itself schedules the rewrite that would
    make the present-tense wording false.

## Left for the owner

None this run.

## Skipped

None this run.

## Companions opened

None this run.

## Launchers owed

- **onboarding/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd onboarding`
