# Self-answer report — PRD.md

## Header

- **Companion:** onboarding/docs/PRD_open_issues.md
- **Document:** onboarding/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-12-02
- **Sources re-read:** None. The answer rests on files in this repository (the providers example, the
  launchers' provider checks and the setup script as built), not on an outside source.

## Items worked

### 4.1 — The PRD offers a providers file with "Codex for every step", though seven launchers run only on Claude

- **Bucket:** 4. Raised from downstream — an item from a seat that did not write the PRD
- **Verdict:** answered
- **Why:** Correct the PRD's sentence. The Codex choice puts every step that can run on Codex on
  Codex and keeps the steps that run only on Claude Code on Claude Code. The question tells the
  person so, and the PRD states the behaviour without listing the steps.
  - *Whose it is.* The edit lands in the PRD, § Core Features, *The setup script*, so it is this
    document's and mine to answer in the owner's seat. It is not a question of taste or risk the
    owner reserved: as written, the choice leaves a clone that does not work, and the PRD's own
    first goal and success bar ("the clone ends working") already decide which way it must go. The
    item had no draft, so the verdict is answered.
  - *Not a widening.* The item corrects a statement that cannot hold. It does not ask the PRD to
    state a new case, so the "not until it occurs" rule does not apply.
  - *The facts hold on disk.* `.providers.toml.example` names the seven launchers that refuse any
    entry but `claude`: cold-read, launch-eval-fix, launch-skill-evals, product-card and the three
    kaizen scripts. A search for `--accept claude` across the launchers finds exactly those seven.
    `onboarding/setup.sh`'s providers step writes `codex` into every entry for its second choice,
    so all seven would refuse.
  - *Why no list in the PRD.* The set of Claude-only launchers is a fact about the rest of
    KensaiApp, and it moves. The PRD's own Assumptions already say the same of the tool groups.
    Naming seven in the PRD would make the PRD false the day one of them gains Codex. So the PRD
    states what the choice does, and the script reads the list from the example file when it
    writes.
  - *Checked against the record.* This agrees with the required group ("Claude Code or Codex"),
    with "Keeps what a clone already holds", and with the unattended form, which writes the example
    as it is (all `claude`) and is untouched. The other two choices stay as written: no launcher
    refuses `claude`.
  - *Failure paths.*
    - *Absent:* a machine with Codex and no Claude Code may still pick the Codex choice, since the
      required group accepts either. Those seven steps then cannot run until Claude Code is
      installed. The answer covers this by having the question say those steps need Claude Code.
      Whether a Codex-only machine counts as "working" for those seven steps is a wider question
      about the required group. No item raised it and no case of it is cited, so I did not decide
      it here.
    - *Stale:* the list is read from the example at the time of writing, so it follows the
      launchers as they change. A providers file written earlier stays as it is, because the script
      never overwrites one. A clone that took the old all-Codex choice keeps its broken file until a
      person edits it. The script has not reached a public release, so I judged this not worth
      covering in the PRD.
    - *Empty, concurrent, refused:* a decline writes nothing, as now. Nothing else applies to a
      one-time file write.
  - *Close call.* I considered keeping "Codex for every step" and having the script refuse the
    choice. I rejected it: it takes away a choice the PRD means to offer, when every step that
    accepts Codex can have it.

## Left for the owner

None this run.

## Skipped

None this run.

## Companions opened

None this run.

## Launchers owed

- **onboarding/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd onboarding`
