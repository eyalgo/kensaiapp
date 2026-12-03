# PRD open issues — onboarding

> Companion to `PRD.md`. The CPO authored the PRD non-interactively; this file holds
> what it could not settle from the inputs. **Answer inline** — fill each **Answer** /
> **Confirm-or-override** slot — **commit this file**, then re-run `product-prd`. It folds
> your answers into the PRD and drops the resolved items. When nothing is left unresolved,
> `product-prd` clears this file: no file = the PRD is done.
>
> **Commit before re-running.** The run that finishes a round removes this file, and git
> refuses to remove a file with uncommitted edits in it — so an uncommitted answer stops
> that run before it can commit anything, and the round's work is left on the floor.
>
> Your answers are never thrown away. Each time the CPO folds them in, it first copies
> this file whole to `docs/trail/prd/` — so what you decided, and why, stays readable
> and citable for good.
>
> **§§ 1–3 are the CPO's own questions. § 4 is not.** It holds what a seat downstream of the PRD —
> one that never wrote a line of it — found missing while working from the documents the PRD
> grounds. Same file, same fold, different asker.

---

## 1. Open issues — product-defining questions with no answer yet

None. Your answers of round 0 settled every question this draft had no basis for.

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

### 2.1 The browser goes in "needed by the product"
- **Drafted into the PRD:** The browser a product's behaviour scenarios open is in the "needed by the
  product" group, beside Podman and Tart: asked about only when the product's scenarios open one.
- **Rationale:** The doctor checks this browser today and fails without it, but none of your answers
  places it in a group. It is needed only by a product whose scenarios open a browser (and by
  KensaiApp's own suite), so it fits "needed by the product" rather than "required".
- **Confirm or override:** confirm, with an addition. The browser is not installed through the install
  list or Homebrew. It is installed by the product's own locked Playwright, with
  `uv run --locked playwright install chromium` run inside the product's `.behave` folder. So the
  install list's line ("installs the required tools and the ones needed by the product") excepts it,
  and the script offers that command, asking first, when the product's scenarios open a browser. The
  doctor reports the browser present or missing only, since it has no minimum version. KensaiApp's own
  suite opens it too. A person who runs that suite without it is told how to install it by the
  scenario that fails, and the doctor's verdict no longer fails for it. Reasoning:
  `trail/prd/self_answer-1.md` (stand-in answer, not the owner's)

### 2.2 gh is shown as "needed by nothing", not dropped from the doctor
- **Drafted into the PRD:** gh is named in the doctor's fourth group, "needed by nothing". Whether it
  is present never changes the verdict, and the install list no longer installs it.
- **Rationale:** The two inputs disagree. Your answer lists four groups the doctor shows, the fourth
  being "needed by nothing" — gh is the only tool in it. The earlier note behind this project said to
  drop gh from the doctor altogether. I followed your answer, since it is the later one and yours.
  If gh is dropped instead, the fourth group is empty and goes with it.
- **Confirm or override:** confirm, with an addition. The doctor reports gh present or missing only,
  with no minimum version, because no use of gh sets one. A "too old" for a tool that nothing calls
  would be a false gap, the kind this product exists to remove. Reasoning:
  `trail/prd/self_answer-1.md` (stand-in answer, not the owner's)

### 2.3 When Homebrew is missing, the script offers to install it
- **Drafted into the PRD:** If Homebrew is not on the Mac, the script says that Homebrew installs the
  tools, asks, and on a yes installs it. On a no it stops and names what it would need.
- **Rationale:** Your proof is a Mac with only git and Claude Code, set up by "the clone, the script
  and its answers". Such a Mac has no Homebrew, so uv cannot be installed the way the install list
  installs it. Stopping and telling the person to install Homebrew themselves would add a step
  outside the script, which breaks the proof. The cost is that installing Homebrew asks for an
  administrator's password (in Risks).
- **Confirm or override:** confirm, with three additions, each from Homebrew's own installer, re-read
  2026-11-27. (1) A new shell does not find Homebrew until a line is added to the person's shell
  setup file, and the installer only prints that step. So once Homebrew is installed, the script asks
  before adding that line, which is a change outside the clone like the others it makes on a yes. On a
  no, it says the next shell will not find the tools and gives the line. (2) The installer needs
  administrator (sudo) access to create its folder, as the Risks line already says. (3) The installer
  now refuses an Intel Mac ("Homebrew on macOS is only supported on Apple Silicon processors!"). On an
  Intel Mac with no Homebrew, the script says Homebrew cannot be installed there, names uv as the
  required tool it was needed for, and changes nothing. So the Assumption "Homebrew can install every
  tool the setup installs on a Mac" holds only for an Apple Silicon Mac, and should say so. Reasoning:
  `trail/prd/self_answer-1.md` (stand-in answer, not the owner's)

### 2.4 What the unattended form does by default
- **Drafted into the PRD:** With no one to answer, the script keeps everything already there; writes
  the providers file from the example as it is when there is none; switches on the commit hooks;
  installs no tool and adds no optional part; and when a required tool is missing, stops at once with
  a failing result, naming it.
- **Rationale:** Your answers say the unattended form "takes the defaults", but no input says what
  the defaults are. I chose to install nothing because a CI machine is normally set up by the CI
  itself, and an unattended run that installs software is a surprise. The other defaults are what a
  fresh clone needs to run at all.
- **Confirm or override:** confirm, with three additions. (1) A missing tool needed by the product,
  or a missing optional part, is reported and does not fail the run, the same rule as the doctor's
  verdict. (2) A run with no one to answer that was not started in the unattended form never waits
  for an answer: it stops with a failing result and names the unattended form. (3) Run from outside a
  clone's root, the unattended form changes nothing and fails. Because it installs nothing, it needs no
  Homebrew, which is what lets it run on Linux (2.7, decided together with this one). Reasoning:
  `trail/prd/self_answer-1.md` (stand-in answer, not the owner's)

### 2.5 The script does not run the experience skills
- **Drafted into the PRD:** The script names the instance's experience skills (what every product in
  the instance looks and sounds like) among the next steps in its closing words, but does not run
  them.
- **Rationale:** The earlier note behind this project lists the experience skills among the parts the
  script sets up. But running one starts an agent run, and your answer says the script starts no
  agent run, which is why it is not a launcher. The two cannot both hold, so I kept your rule.
- **Confirm or override:** confirm. The owner's rule that the script starts no agent run is the later
  input and the owner's own, and the earlier note is read as a starting point, not as fact. Reasoning:
  `trail/prd/self_answer-1.md` (stand-in answer, not the owner's)

### 2.6 A satellite gets no doctor or setup script with core
- **Drafted into the PRD:** Since the folder is not under `core/`, a satellite gets no doctor or
  setup script from KensaiApp with core, and keeps whatever it already has.
- **Rationale:** Your answer says the folder does not ship to the satellites with core. That has a
  consequence you did not state: every satellite can reach the doctor through core today, and after
  the move it cannot. I wrote the consequence down so it is chosen, not discovered.
- **Confirm or override:** confirm. Measured 2026-11-27: the copy of core a run resolves carries
  `core/` and `skills/` beside it, and no other folder from the repository root, so `onboarding/` would
  not reach a satellite. The consequence is as drafted. Reasoning: `trail/prd/self_answer-1.md`
  (stand-in answer, not the owner's)

### 2.7 Mac only, CI included
- **Drafted into the PRD:** This version runs on a Mac only, and the unattended form runs where the
  interactive one does, so CI and the release suite are assumed to run on a Mac. Other systems, Linux
  CI included, are out of scope.
- **Rationale:** Your answer says "on a Mac today", and also that CI runs the script unattended. No
  input says what CI runs on. If CI is Linux, the unattended form must run there too, which widens
  this version.
- **Confirm or override:** override: the interactive form runs on a Mac only, and the unattended
  form runs on a Mac and on Linux. Both places that run it unattended use Linux. The owner ruled on
  2026-11-04 that CI is GitHub Actions on Linux and macOS runners. The release suite runs in a Debian
  Linux container, which the presence instance's `products/public-repo/cut/run_release_suite.sh`
  builds from the uv image. The unattended form installs nothing (2.4), so it needs no Homebrew there.
  The machine must already hold the required tools. The release suite's container holds git and uv
  but no coding-agent command today, so the unattended run there fails on a required tool until the
  container carries one. That is a change to the presence instance's cut step, not to this product.
  Native Windows stays out (the owner's ruling of 2026-11-26: Windows is not a target now), and so
  does the interactive form on Linux. Reasoning: `trail/prd/self_answer-1.md`
  (stand-in answer, not the owner's)

### 2.8 When each success bar is read, and the four bars I added
- **Drafted into the PRD:** The fresh-clone proof, and the bar that nothing is left under
  `core/tools/` or at the root, are read when the project's finish line is checked. The doctor's exit
  bar, and three bars I added — a second run changes nothing, nothing is changed without a yes, every
  ending names the next step — are read on every run of onboarding's own suite.
- **Rationale:** Your answers give the bars but not when they are read, and a bar no date reads can
  never fail. The three I added measure goals your answers state (keep what is there, ask before each
  change, end with the next step) that no bar measured.
- **Confirm or override:** confirm, with an addition. Onboarding's own suite also runs the unattended
  form, with no one to answer, on every run, so the bar "the unattended run passes" has a reader before
  any CI exists. No CI is configured in this repository today (it has no workflow folder), so "on every
  CI run that runs it" alone has no date that reads it, which is the draft's own test for a bar that
  can never fail. Reasoning: `trail/prd/self_answer-1.md` (stand-in answer, not the owner's)

### 2.9 The states a person can land in
- **Drafted into the PRD:** UX Notes lists eight states: already set up; declined a required tool;
  declined an optional part; a tool too old (treated as missing for its group); no Homebrew; an
  install fails (keeps what was done, a re-run resumes); run from outside a clone's root (says where
  to run it, changes nothing); unattended with a required tool missing (stops at once).
- **Rationale:** The design is drawn from these states, and none of the inputs names the failure
  ones. Each is the plain reading of "asks before each change" and "keeps what is there".
- **Confirm or override:** confirm, with five states added, which come from the answers to 2.3, 2.4
  and 2.7 (decided together). **Homebrew installed, the shell not set up to find it:** asks before
  adding the line, and on a no says the next shell will not find the tools and gives the line. **An
  Intel Mac with no Homebrew:** says Homebrew cannot be installed there, names uv, changes nothing.
  **No one to answer, not the unattended form:** never waits, stops with a failing result, names the
  unattended form. **Unattended, with a tool needed by the product or an optional part missing:**
  reports it and passes. **The interactive form on a system other than a Mac:** says this version sets
  up a Mac only, names the unattended form for CI, changes nothing. Reasoning:
  `trail/prd/self_answer-1.md` (stand-in answer, not the owner's)

### 2.10 The framing lines I added
- **Drafted into the PRD:** (a) The full ambition: setup in one step on any system, Linux and
  Windows included, with the public first steps reduced to clone, run, ask — this version being the
  Mac only. (b) Economics: no revenue story and no running cost of its own. (c) Why This names a
  coding-agent session as the nearest alternative, which cannot run before uv exists or in CI.
- **Rationale:** A PRD states its full ambition, its economics and its nearest alternative, so the
  cut reads as chosen. None of the inputs states them; check that they say what you mean.
- **Confirm or override:** override: (a) is replaced. The full ambition is setup in one step on every
  system KensaiApp supports, with the public release's first steps reduced to clone, run, ask. It
  names no system. The owner ruled on 2026-11-26 that native Windows is not a target now, and no file
  yet states which systems KensaiApp supports, so naming Linux and Windows here would decide that
  question in the wrong document. (b) stands as drafted. Checked: every tool it installs is free to
  use, and Tart is source-available under the Functional Source License, free for internal use. (c)
  stands, with its reason corrected. A session started before uv exists does run. But every one of
  the instance's session hooks fails, because each is started through a script that needs uv, and
  Claude Code lets a failing hook pass rather than stopping the session. So the session works without
  the guards and context the instance gives it. It also costs a model run and needs someone to
  answer. "Cannot do the first part" overstates it. Reasoning: `trail/prd/self_answer-1.md`
  (stand-in answer, not the owner's)

## 3. Directives — an external action the owner confirms as a gate

### 3.1 The public release carries `onboarding/`
- **Asked for:** Your answer of round 0 says the presence instance cuts the public repository and
  decides how this folder reaches it. The fresh-clone proof runs on the public release, so the
  release has to carry the folder before the proof can be run.
- **Who performs it:** the owner, through the presence instance.
- **What it gates:** the fresh-clone success bar, and with it the project's finish line. It does not
  gate building the script or the doctor.
- **Confirm or override:** confirm. Record it as a gate. The action itself stays the owner's,
  through the presence instance, and stays unperformed. Reasoning: `trail/prd/self_answer-1.md`
  (stand-in answer, not the owner's)
- **Performed?** not yet

## 4. Raised from downstream — an item from a seat that did not write the PRD
