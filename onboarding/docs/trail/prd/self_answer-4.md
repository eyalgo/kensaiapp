# Self-answer report — PRD.md

## Header

- **Companion:** onboarding/docs/PRD_open_issues.md
- **Document:** onboarding/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-12-02
- **Sources re-read:** None. Both answers rest on files in this repository (the owner's recorded
  rulings and the doctor as built), not on an outside source.

## Items worked

### 4.1 — The PRD states four groups and a *Needed by nothing — gh* group; the owner ruled gh is not in the doctor at all

- **Bucket:** 4. Raised from downstream — an item from a seat that did not write the PRD
- **Verdict:** answered
- **Why:** Fold the ruling. The PRD goes to three groups everywhere, and *Needed by nothing* is
  removed along with gh.
  - *Whose it is.* The edit lands in the PRD itself, and the owner has already made the call, so this
    run is only writing that call into the document. The owner's words are recorded in the seed's
    § *Where this seed and onboarding's settled documents disagree — the owner's rulings*: "follow
    the findings. i forgot what is correct. i think the seed." (2026-11-27). In the same section,
    "Where the seed wins, the walk raises it upstream" is why this item exists. This is a
    correction, not a widening: the PRD states a group and a tool that the owner ruled out. So the
    "not until it occurs" rule does not apply. The item had no draft, so the verdict is answered.
  - *The facts hold on disk.* `onboarding/doctor.sh`'s header and inventory list three groups,
    `required`, `product` and `optional`, with no gh entry. `onboarding/Brewfile` holds uv, git,
    podman, tart and claude-code, and no gh. The station's refine report found
    `git grep -w -i gh` on both returns nothing.
  - *The question hidden inside.* The item names the doctor. The PRD's Key Use Case 1 and the seed's
    third bar also have the setup script report "four groups … needed by nothing". The refine report
    left it to this fold to decide whether the script still names that group. It does not. With gh
    gone, the group has no member. A labelled group that is always empty is the kind of false gap
    the PRD's own Problem Statement exists to remove. And the PRD's one-list rule ("the doctor and
    the script read the same list") means the script cannot keep a group the doctor dropped. Both
    halves have the same owner, the PRD, so the item stays whole and is answered on both.
  - *What stays.* The Problem Statement's gh sentence is about the doctor before onboarding changed
    it, so it stays true. The install list's "not gh" and "without gh" stay true. The Risk *The
    groups go stale* keeps gh as its example, now pointing the other way: gh gaining a use while the
    doctor does not check it.
  - *Checked against the record.* This agrees with the finish line, which names no groups, gh or
    browser, and with the doctor as sealed.
  - *Failure paths.* Stale is the only one that applies. If a tool later loses every use, it leaves
    the inventory rather than going back to a "needed by nothing" group. That follows from the
    ruling, and the reverse-pointing Risk names it. There is no empty, absent, concurrent or refused
    case, because this is a statement correction.
  - *Considered and not raised.* The PRD's Optional group names the journey server, the telemetry
    package and the notifier, which the doctor does not check. Strictly, that makes "the doctor and
    the script read the same list" a stretch. I did not raise it. The refine report placed those
    parts on the setup script's station, and the PRD says the doctor reports *tools*, which those
    parts are not. If the script's build shows the two lists cannot be one, the next fold is where
    that would show.

### 4.2 — The PRD reports the browser with no condition, though the owner ruled it is reported only for a product that needs one

- **Bucket:** 4. Raised from downstream — an item from a seat that did not write the PRD
- **Verdict:** answered
- **Why:** Add the condition to § Core Features, *The doctor*. The browser line appears only when
  the clone holds a product whose behaviour scenarios open a browser. Otherwise there is no browser
  line at all.
  - *Whose it is.* The owner's ruling is recorded in the same seed section: "if a product needs it,
    it should be. otherwise the seed wins." (2026-11-27). The edit lands in the PRD, so this is mine
    to write. It is a correction: two PRD sections disagree, and the ruling says which one is right.
    The item had no draft, so the verdict is answered.
  - *The facts hold on disk.* `onboarding/doctor.sh` lists `product chromium none` with the comment
    "listed only for a clone with a project whose behaviour scenarios open a browser". Its
    `_needs_browser` check reads each `system/projects/*/project.md` and needs a card whose
    `**Behave:**` value is exactly `behave`. Podman and Tart are inventory entries with no such
    condition. So the answer limits the condition to the browser. The ruling says the same:
    "otherwise its product group is Podman and Tart".
  - *Checked against the record.* The groups' *Needed by the product* bullet already conditions the
    browser, so it stays. The setup script's bullet ("when the product's behaviour scenarios open a
    browser, offers to install it") already agrees. The Success Metric "fails only for a required
    tool" agrees too: a missing browser never fails the doctor. This answer agrees with 4.1's
    three-group answer.
  - *Failure paths.* Empty: a clone with no project gets no browser line, and the answer says so.
    Stale: the check runs again on every doctor run, so a product added later is picked up, and the
    answer says so. Absent: a card that cannot be read counts as no card in the built doctor, so no
    browser line appears. I left that out of the PRD because it is how the check works, not what it
    is for. Concurrent and refused do not apply to a read-only report.
  - *Close call.* I nearly also had the fold drop the doctor bullet's "present or missing only"
    wording. I kept it: the browser still has no minimum version, so that half of the sentence stays
    true.

## Left for the owner

None this run.

## Skipped

None this run.

## Companions opened

None this run.

## Launchers owed

- **onboarding/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd onboarding`
