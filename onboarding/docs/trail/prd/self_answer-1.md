# Self-answer report — PRD.md

## Header

- **Companion:** onboarding/docs/PRD_open_issues.md
- **Document:** onboarding/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-11-27
- **Sources re-read:**
  - Homebrew's installer, `https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh`: on macOS
    it aborts unless the machine is arm64 ("Homebrew on macOS is only supported on Apple Silicon
    processors!"); it calls `have_sudo_access` when the prefix's parent folder is not writable; and its
    "Next steps" print the `eval "$(<prefix>/bin/brew shellenv)"` line for the person to add to their
    shell setup file. Homebrew's Installation page, `https://docs.brew.sh/Installation`, § Post-installation
    steps: "If you don't follow those directions, Homebrew will not work."
  - Claude Code's hooks reference, `https://code.claude.com/docs/en/hooks`, § Exit code output: a hook
    that exits with any code other than 0 or 2, or cannot start, is a "non-blocking error" and "the action
    goes ahead", unless the hook sets `onFailure: "block"`.
  - Tart's licence, `https://raw.githubusercontent.com/cirruslabs/tart/main/LICENSE`: the Functional
    Source License, Version 1.1, ALv2 Future License. Any purpose but a competing use is permitted,
    internal use included, with no core or seat limit.

## Items worked

### 2.1 — The browser goes in "needed by the product"

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** The group is right. The doctor checks Chromium today because KensaiApp's own suite opens it
  through Playwright (`core/tools/doctor.sh`, the browser block), and a product needs it only when its
  Behave scenarios open a browser. A newcomer whose product opens none does not need it, so "required"
  would be the false gap this product removes. What the draft missed is how the browser arrives. It is
  not a Homebrew tool and is not in the install list. It is installed by the product's own locked
  Playwright, `uv run --locked playwright install chromium`, inside the `.behave` folder
  (`core/tools/doctor.sh:89`; `core/templates/behave-starter/README.md:29`). The PRD's Core Features line
  "The install list installs the required tools and the ones needed by the product" would be false for
  it as written, so the addition excepts the browser and has the script offer that command, asking
  first. The doctor reports the browser present or missing only, as it does today, because there is no
  minimum version to be too old against. Check 4, the person who runs KensaiApp's own suite without it:
  the failing scenario names the install command (`core/templates/behave-starter/features/browser_way_in.py:20`),
  so dropping it from the verdict loses nothing.

### 2.2 — gh is shown as "needed by nothing", not dropped from the doctor

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** The owner's round-0 answer names four groups, the fourth being "needed by nothing"
  (`trail/prd/cycle-1.md` § 1.4), and gh is the only tool that fits it. The earlier note that said to
  drop gh is, by the project card's own Source material line, "read as a starting point and not as
  fact". So the draft's reason holds. Re-measured: nothing calls gh. `git grep` finds `gh api` only in
  prose, in the doctor's own note and in `core/tools/check_record_privacy.py`'s docstring and tests. The
  addition is check 4's stale case. The doctor today holds a minimum of 0.10.0 for gh, set only by an
  archived proposal's use (`core/tools/doctor.sh:68-71`). A "too old" verdict for a tool nothing calls
  would mislead in exactly the way this product exists to stop, so gh is reported present or missing
  only.

### 2.3 — When Homebrew is missing, the script offers to install it

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** The draft holds. A Mac with only git and Claude Code has no Homebrew. Of the required tools,
  only uv is missing on it, and the install list installs uv through Homebrew (`Brewfile`). The owner
  named Homebrew as a dependency (`trail/prd/cycle-1.md` § 1.8). Re-reading Homebrew's own installer
  (Header) turned up three things the draft does not cover. (1) A new shell does not find Homebrew until
  the `brew shellenv` line is in the person's shell setup file, and the installer only prints that step.
  Without it, the next shell finds no uv, and the doctor would report the tool the script just
  installed as missing. So the script asks before adding the line, which is a change outside the clone
  like the PRD's other on-a-yes changes (Data & Privacy). (2) The installer needs sudo access to create
  its folder. That is the existing Risks line, now grounded at the source. (3) The installer refuses an
  Intel Mac outright. On an Intel Mac with no Homebrew, the script cannot do what the draft says, so it
  says so, names uv, and changes nothing. The PRD's Assumption "Homebrew can install every tool the
  setup installs on a Mac" is therefore true only of an Apple Silicon Mac, and the answer asks for that
  to be said. I nearly confirmed this item plain. The installer's arm64 check is what tipped it.

### 2.4 — What the unattended form does by default

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** The defaults are sound. Keeping what is there and asking before each change are the owner's
  goals, and installing nothing fits CI, which provides its own tools. Check 4 found three paths the
  draft leaves silent. (1) A missing tool needed by the product, or a missing optional part: if it
  failed the run, the unattended form would be stricter than the doctor, which fails only for a
  required tool. So it is reported and the run passes. (2) A run with no one to answer that was not
  started in the unattended form, such as a CI step that forgot the flag. It must not hang waiting for
  input, so it stops with a failing result and names the unattended form. (3) A run from outside a
  clone's root: the interactive form already changes nothing there (2.9), and unattended it also fails
  the run, so CI sees it. Decided together with 2.7. Installing nothing is what lets the unattended form
  run on Linux with no Homebrew.

### 2.5 — The script does not run the experience skills

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed
- **Why:** The owner's answer says the script starts no agent run, which is why it is not a launcher
  (`trail/prd/cycle-1.md` § 1.5). Running an experience skill is an agent run. The note listing them
  among the parts the script sets up is the earlier input and is read as a starting point, not as fact.
  The draft keeps the owner's rule for the owner's reason, and naming the skills among the next steps
  still gives the newcomer the way to them.

### 2.6 — A satellite gets no doctor or setup script with core

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed
- **Why:** The owner decided the folder does not ship with core (`trail/prd/cycle-1.md` § 1.5), and the
  draft writes down the consequence rather than deciding anything new. Measured 2026-11-27, the copy of
  core a run resolves holds `core/`, `skills/`, `pyproject.toml` and `uv.lock`, and no other folder from
  the repository root, so `onboarding/` would not reach a satellite that way. Two places still name the
  doctor at its old path: `about/how-to.md:42` and `core/tools/unmoved_modules.md:121`. The PRD's risk
  "The old place is still followed" already covers them. The first is written by the presence instance,
  and the second is for the design downstream.

### 2.7 — Mac only, CI included

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** overridden
- **Why:** The draft assumed CI and the release suite run on a Mac. The record says otherwise on both
  counts. The owner ruled on 2026-11-04 that "CI is GitHub Actions on Linux and macOS runners"
  (`docs/seeds-from-idea/2026-11-04_code-is-handed-ports-and-tests-use-verified-fakes_brief.md:59`). The
  release suite runs in a Linux container: the presence instance's `products/public-repo/cut/run_release_suite.sh`
  builds a `bookworm-slim` uv image and runs the suite in it under Podman (read only, its lines 47-84),
  and `docs/findings/2026-11-05_about-has-no-section-on-running-the-tests.md` measured it there. The
  owner names both CI and the release suite as users who run the script unattended
  (`trail/prd/cycle-1.md` §§ 1.2, 1.4). A Mac-only unattended form fails users the owner named, so the
  draft cannot stand. The replacement keeps the owner's "on a Mac today" (§ 1.9, which is about where
  people use it) for the interactive form, and runs the unattended form on Linux too. That costs
  little, because the unattended form installs nothing (2.4) and so needs no Homebrew. The doctor
  already finds Playwright's folder off macOS (`core/tools/doctor.sh`, `_browsers_folder`). Check 4, the
  absent case: the release suite's image installs git, uv and Chromium but no coding-agent command, so
  an unattended run there fails on a required tool until the image carries one. That is the presence
  instance's change to its cut step. Nothing in this repository can make it, and the answer names it so
  that it is not discovered later. Native Windows stays out, by the owner's 2026-11-26 ruling
  (`docs/seeds-from-idea/2026-11-26_kensaiapp-on-windows_brief.md:64`). Decided together with 2.4, 2.8,
  2.9 and 2.10.

### 2.8 — When each success bar is read, and the four bars I added

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** The timings are right, and the three added bars measure goals the owner stated. The addition
  applies the draft's own principle, "a bar no date reads can never fail", to the one bar it left
  exposed. "The unattended run passes in CI" is read "on every CI run that runs it", and this repository
  has no CI today: there is no `.github/` folder (`ls`, 2026-11-27), and the CI the owner ruled for
  (2.7) is not built. So onboarding's own suite runs the unattended form as well, with no one to answer,
  on every run. The owner's CI bar stays as it is, and it gains a reader that exists now. Decided
  together with 2.7.

### 2.9 — The states a person can land in

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** The eight states are the plain reading of the owner's goals, and none is wrong. Five more
  follow from the answers above, and the design is drawn from this list, so they belong in it. From
  2.3: Homebrew installed but the shell not set up to find it, and an Intel Mac with no Homebrew. From
  2.4: no one to answer outside the unattended form, and unattended with a product's tool or an optional
  part missing. From 2.7: the interactive form on a system other than a Mac. Decided together with those
  three items, so the list and their answers cannot disagree.

### 2.10 — The framing lines I added

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** overridden
- **Why:** This is three lines with one verdict, and the verdict is set by (a), which is replaced. (a)
  names "Linux and Windows included" as the full ambition. The owner ruled on 2026-11-26 that native
  Windows is not a target now (`docs/seeds-from-idea/2026-11-26_kensaiapp-on-windows_brief.md:64`).
  Which systems KensaiApp supports is an open question that no file answers yet, and it belongs to
  doctrine, not to this PRD. An ambition line that names systems would settle that question from the
  wrong document, so the replacement says "every system KensaiApp supports" and names none. (b) stands.
  I checked the "free tools" claim at its sources: Homebrew, uv, git and Podman are free, and Tart is
  source-available under the Functional Source License, free for any use but a competing one (Header).
  (c) stands, but its stated reason does not hold. The PRD says a coding-agent session "cannot do the
  first part" because its hooks need uv. The hooks do need uv (`.claude/settings.json` starts each
  through `core/tools/locked_python.sh`, which exits 1 when uv is missing, `:86-102`), but Claude Code
  treats an exit of 1 as a non-blocking error and runs on (Header). So the session does run, without
  the guards and context the instance gives it. That reason, plus the model run it costs and the person
  it needs, is what makes the script the better route. If (a) had matched the owner's ruling, this would
  have been "confirmed with addition".

### 3.1 — The public release carries `onboarding/`

- **Bucket:** 3. Directives — an external action the owner confirms as a gate
- **Verdict:** confirmed
- **Why:** Per the companion template, confirming a directive is a sign-off that the gate is worth
  recording, not the act of performing it, so it binds only this document's own consistency. The gate
  is real. The fresh-clone bar runs on the public release (`trail/prd/cycle-1.md` § 1.6), and the
  presence instance decides how the folder reaches it (§ 1.1). Its "Performed?" field stays "not yet",
  and the action stays the owner's, through the presence instance.

## Left for the owner

None this run.

## Skipped

None this run.

## Companions opened

None this run.

## Launchers owed

- **onboarding/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd onboarding`
