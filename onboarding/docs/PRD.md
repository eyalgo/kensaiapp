# PRD — onboarding

**Status:** Settled
**Owner:** CPO
**Version:** 8 — four tool groups, exact-version analyzer checks and optional analyzer setup offers

> The PRD is the product source of truth: the product-facing **what and why**, read cold
> by the CTO, the CDO, Principal PM, and Principal Architect. It is updated in place with
> versioning (bump the line above on each material change). Keep the **how** — architecture,
> system requirements, delivery sequencing — out; that belongs to the roles downstream.
>
> A decision the CPO introduced, or departed from the input on, wears its relation inline,
> beside the decision itself. A decision with no marker is the input's.

---

## Blurb

The part of KensaiApp a person runs on their own machine: one script that sets a fresh clone up and
checks it again at any time, asking before every change, and a doctor that says which tools the
machine has and which of them this clone actually needs.

## Purpose

onboarding is what a person runs to set a KensaiApp clone up and to check it, as against the
machinery KensaiApp's own parts call. It is one setup script, run from a fresh clone and again at
any time, together with the doctor that reports which tools the machine has and the install list
that installs them. They live in a folder of their own, `onboarding/`, at the repository root,
moved there from `core/tools/` and the root (the owner's accepted answer: `trail/prd/cycle-1.md`
§ 1.1).

The script makes the public release's first setup one guided run instead of a list of tasks for
the newcomer to assemble (the owner's accepted answers: `trail/prd/cycle-1.md` §§ 1.3–1.5).
The release prerequisite for that run is recorded under Gates & External Dependencies.

## Problem Statement

Before onboarding, a newcomer set a clone up by hand: installing tools with Homebrew, copying the
providers file, adding the journey server with its own registration line, and setting up telemetry,
with no script tying them together (the owner's accepted answer: `trail/prd/cycle-1.md` § 1.3).
The setup script brings those tasks into one guided run (verified: `onboarding/setup.sh`,
`setup_main`; correction confirmed by the stand-in, not the owner: `trail/prd/cycle-7.md` § 4.1).
Every newcomer meets setup once on their first clone, and it is their first impression of KensaiApp.

The check that existed misled them. Before onboarding changed it, the doctor failed when any of six
tools was missing (verified: `onboarding/doctor.sh` at commit `6df9837c3`, before onboarding changed
it, its inventory and its exit rule), though only three are always needed — a coding-agent command,
git and uv — and it checked one tool, gh, that nothing calls (verified: `onboarding/doctor.sh` at
commit `6df9837c3`, the note on gh, which names only a use in an archived proposal; a search of the
repository's code found no other call of it). A newcomer whose product
needed no container and no virtual machine was told that tools they did not need were missing, and
could not tell a real gap from a false one (worded as the doctor before onboarding changed it, the
stand-in's answer, not the owner's: `trail/prd/cycle-4.md` § 4.1).

Nothing sets up the notifier, the program that sends a person a message when a run finishes.
KensaiApp runs one when it is named and ships none, so a newcomer who wants the message writes the
notifier themselves (verified: `core/tools/watch_agent.py`, its `default_notifier`; verified:
`about/how-to.md`, the notifier section, "KensaiApp ships no Telegram script").

And nothing on disk said which tools are for the person. The doctor and the install list sat in
`core/tools/` and at the root, among the machinery KensaiApp's own parts call (the owner's accepted
answer: `trail/prd/cycle-1.md` § 1.3), until onboarding moved them into `onboarding/` (verified:
`onboarding/doctor.sh` and `onboarding/Brewfile`; stated as the state before the move, the stand-in's
answer, not the owner's: `trail/prd/cycle-4.md` § 4.1).

## Why This

- **Doing it by hand, from the README.** The alternative the script replaces (the owner's accepted
  answer: `trail/prd/cycle-1.md` § 1.3). It works for someone who already knows KensaiApp's words;
  it fails the person this product is for, who knows none of them.
- **Asking a coding-agent session to set the clone up** *(added — not in the input)*. A session
  started before uv exists does run, but without the guards and context the instance gives it: every
  one of the instance's session hooks is started through a script that needs uv (verified:
  `.claude/settings.json`, its hooks, each started through `core/tools/locked_python.sh`), and Claude
  Code lets a hook that fails pass rather than stopping the session (verified (external):
  `https://code.claude.com/docs/en/hooks`, § Exit code output). It also costs a model run, needs
  someone to answer, and cannot run in CI. The script runs before any of KensaiApp's tools exist,
  runs unattended, and costs no model run, because it starts no agent run (the owner's accepted
  answer: `trail/prd/cycle-1.md` § 1.5; the alternative and its reason, the stand-in's answer, not
  the owner's: `trail/prd/cycle-2.md` § 2.10).
- **Doing nothing about manual setup.** Leaves the newcomer to assemble the steps themselves
  (the owner's accepted answer: `trail/prd/cycle-1.md` § 1.3).

## Target Users

- **The newcomer.** A person who has just cloned KensaiApp, on a Mac with only git and Claude Code,
  and who knows none of KensaiApp's words yet.
- **The owner.** Runs the same script again on an existing clone, to check it.
- **CI and the release suite.** Run the script unattended, with no one to answer.

(The owner's accepted answer: `trail/prd/cycle-1.md` § 1.2.)

## Goals

- A newcomer gets from a fresh clone to a working clone by running one script and answering its
  questions, with nothing else to do by hand.
- The doctor's verdict means what it says: it fails only when a tool every clone needs is missing.
- Everything a person runs to set a clone up or check it is in one place that says it is theirs.
- Running the script again is always safe: it keeps what a clone already holds.
- The same setup runs unattended, for CI and the release suite.

**The full ambition, stated once** *(added — not in the input)*: setup in one step on every system
KensaiApp supports, with the public release's first steps reduced to clone, run, ask. This version
is the interactive script on a Mac, its unattended form on a Mac and on Linux, the doctor's four
groups and the folder (the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.10;
four groups, changed, verified: `onboarding/doctor.sh`, `DOCTOR_INVENTORY` and `_report`).

**What it costs and how it pays** *(added — not in the input)*: it has no revenue story, because it
is a part of KensaiApp and not sold on its own. It has no running cost of its own: it runs on the
person's machine, installs free tools, and starts no model run (the stand-in's answer, not the
owner's: `trail/prd/cycle-2.md` § 2.10).

## Success Metrics

- **A fresh clone sets up in one step.** Observable: a fresh clone of the public release, on a Mac
  with only git and Claude Code, is set up by the clone, the script and its answers, and is asked for
  Podman or Tart only when its product needs one. Bar: no step outside those three is needed, and
  the clone ends working. When: reckoned when the project's finish line is checked *(added — not in
  the input)*.
- **The doctor fails only for a required tool.** Observable: the doctor's exit status. Bar: it exits
  1 when a required tool is missing or too old, and 0 when every required tool is present, whatever
  else is missing. When: on every run of onboarding's own suite.
- **A second run changes nothing.** Observable: what the script does on a clone it already set up.
  Bar: it reports nothing to do and changes no file. When: on every run of onboarding's own suite
  *(added — not in the input)*.
- **Nothing is changed without a yes.** Observable: the changes an interactive run makes. Bar: none
  is made that the person did not say yes to. When: on every run of onboarding's own suite *(added —
  not in the input)*.
- **Every ending names the next step.** Observable: the script's last words. Bar: every ending — set
  up, declined, stopped — names the next step in plain words. When: on every run of onboarding's own
  suite *(added — not in the input)*.
- **The unattended run passes.** Observable: the unattended run's result. Bar: it asks nothing and
  passes. When: on every run of onboarding's own suite, which runs the unattended form with no one to
  answer *(added — not in the input)*, and on every CI run that runs it.
- **Its own suite is green.** Observable: onboarding's suite, run by its own test command. Bar:
  green. When: on every change to onboarding.
- **It is all in one place** *(added — not in the input)*. Observable: what a person runs to set a
  clone up or check it. Bar: none of it is left under `core/tools/` or loose at the repository root.
  When: reckoned when the project's finish line is checked.

(The owner's accepted answer for the first, second, sixth and seventh: `trail/prd/cycle-1.md` § 1.6.
When each bar is read, the three added bars, and the unattended run's reader in onboarding's own
suite, the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.8.)

## Key Use Cases

1. **First setup.** A newcomer runs the setup script on a fresh clone. It checks what the clone
   needs, says what it found in the four groups, asks before each change and says what each one
   does, and ends with a working clone (four groups, changed, verified: `onboarding/setup.sh`,
   `setup_survey`).
2. **A check, later.** The owner runs the script again on a clone that is already set up. It keeps
   what the clone holds, says so, and finds nothing to do.
3. **The doctor.** A person runs the doctor and sees each tool in its group — required, needed by
   the product, needed by the code-quality step, optional — and a verdict that fails only for a
   required tool *(changed; verified: `onboarding/doctor.sh`, `_report`)*.
4. **Unattended.** CI and the release suite run the script's unattended form, which takes the
   defaults and asks nothing.
5. **The way on.** When the setup ends, the person is told the next step in plain words — such as
   opening Claude Code at the clone and asking it to set up a project.

(The owner's accepted answer: `trail/prd/cycle-1.md` § 1.4.)

## Core Features

**The four groups.** Every tool and part the setup knows about is in exactly one group, and the
doctor and the script read the same list, so there is one statement of what KensaiApp needs.

- **Required** — a coding-agent command (Claude Code or Codex), git and uv. Every run is a
  coding-agent process, and KensaiApp's own hooks and launchers need uv.
- **Needed by the product** — Podman, when the product's checks run in a Linux container; Tart, when
  they run in a macOS virtual machine; and the browser a product's behaviour scenarios open, when
  they open one *(changed — the input does not place the browser; the stand-in's answer, not the
  owner's: `trail/prd/cycle-2.md` § 2.1)*.
- **Needed by the code-quality step** — the analyzers that step pins, each accepted only at its
  exact pinned version. A missing analyzer or one at another version does not fail the doctor's
  verdict, and declining its installation is a finished setup *(changed; verified:
  `onboarding/doctor.sh`, `DOCTOR_INVENTORY` and `_report`; `onboarding/setup_tool_offers.sh`,
  `setup_quality_tools`)*.
- **Optional** — the security step's three scanners, the journey server, the telemetry package
  the context cap uses, and the notifier, which sends the person a message when a run finishes (the
  owner's answer, recorded in its slot as their own words: `trail/prd/cycle-3.md` § 4.1). Saying no
  to each of them is a finished setup.

gh, which nothing in KensaiApp calls, is in no group: the doctor does not check it and the install
list does not install it *(changed — the input lists gh in a fourth group, needed by nothing; the
stand-in's answer, not the owner's: `trail/prd/cycle-5.md` § 4.1)*.

**The setup script.**

- Runs from a fresh clone, on a Mac that has nothing but git and Claude Code; it does not rely on any
  tool it is there to install.
- Checks first and says what it found, group by group: present, missing or too old for tools with
  minimum versions; present, missing or wrong version for code-quality analyzers with exact pins
  *(changed; verified: `onboarding/doctor.sh`, `_report`; `onboarding/setup.sh`, `setup_survey`)*.
- Stops until the required tools are there. When Homebrew, which installs them, is itself missing,
  it asks, and on a yes installs it. Once Homebrew is installed, it asks before adding the line to
  the person's shell setup that lets a new shell find Homebrew, and on a no says the next shell will
  not find the tools and gives that line. On an Intel Mac with no Homebrew, it says Homebrew cannot
  be installed there, names uv as the required tool it was needed for, and changes nothing *(added —
  not in the input; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.3)*.
- Asks about the tools needed by the product from what the product needs, once the clone has a
  project. A clone with no project yet is told they may be needed, and for what.
- When the product's behaviour scenarios open a browser, offers to install it through the product's
  own browser tooling, asking first; the browser does not come from the install list *(added — not
  in the input; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.1)*.
- Offers to install missing code-quality analyzers through Homebrew when the doctor's inventory
  gives that install route. For the other missing analyzers it names their install commands.
  For an analyzer at another version it names the version required and points to the product's
  code-quality instructions for installing that release. Declining an offer leaves setup complete
  *(changed; verified: `onboarding/setup_tool_offers.sh`, `setup_quality_tools`)*.
- If Homebrew installs a code-quality analyzer at another version, setup names the mismatch and
  the required version, points to the product's code-quality instructions, and continues. A
  finished setup does not mean the analyzer is ready for the code-quality step *(changed;
  verified: `onboarding/setup.sh`, `setup_brew_install`)*.
- Offers the optional parts.
- Asks before each change and says what the change does: installing a tool, writing the providers
  file (with Claude Code for every step, Codex wherever a step can run on it, or the example as it
  is), switching on the commit hooks, adding the journey server (for this clone or for every session,
  and for Claude Code, Codex or both), installing the telemetry package, and setting up the notifier.
- The Codex choice puts every step that can run on Codex on Codex and keeps every step that runs only
  on Claude Code on Claude Code, so the providers file it writes is one every step accepts. Its
  question says so in plain words, including that those steps need Claude Code installed to run.
  Which steps run only on Claude Code is read from KensaiApp's own example providers file when the
  file is written, so the choice follows KensaiApp as its steps gain or lose Codex *(changed; the
  stand-in's answer, not the owner's: `trail/prd/cycle-6.md` § 4.1)*.
- Keeps what a clone already holds — its providers file, its hooks, its journey-server entries —
  and says so instead of overwriting them.
- Ends with the next step in plain words.
- Has an unattended form that takes each question's default and asks nothing *(added — not in the
  input; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.4)*:
  - it keeps everything already present; writes the providers file from the example as it is when
    there is none; switches on the commit hooks; and installs no tool and adds no optional part;
  - when a required tool is missing, it stops at once, naming it, with a failing result;
  - a missing tool needed by the product, a missing or wrong-version code-quality analyzer, or a
    missing optional part, is reported and does not fail the run — the same rule as the doctor's
    verdict *(changed; verified: `onboarding/setup.sh`, `_setup_leave_out_tools`)*;
  - run from outside a clone's root, it changes nothing and fails.
- Never waits for an answer when no one is there: a run with no one to answer that was not started
  in the unattended form stops with a failing result and names the unattended form *(added — not in
  the input; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.4)*.
- Does not run the instance's experience skills, because running one starts an agent run; it names
  them among the next steps instead *(changed — the input lists them among the parts the script
  sets up; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.5)*.

**Where it runs.** The interactive script runs on a Mac. The unattended form runs on a Mac and on
Linux, where CI and the release suite run; because it installs nothing, it needs no Homebrew there,
and the machine must already hold the required tools *(changed — the input says "on a Mac today";
the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.7)*.

**The doctor.**

- Reports tools with minimum versions as present, missing or too old against those minimums
  *(changed; verified: `onboarding/doctor.sh`, `_report`)*. A tool with no minimum version — the
  browser — is reported present or missing only *(added — not in
  the input; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.1)*.
- Code-quality analyzers have exact pins instead of minimum versions. Each reads present, missing
  or wrong version: a newer version is not accepted merely for being newer *(changed; verified:
  `onboarding/doctor.sh`, `_report`)*.
- Reports the browser, under *Needed by the product*, only when the clone holds a product whose
  behaviour scenarios open one; for any other clone, a clone with no project yet included, it gives
  the browser no line at all. The condition is the browser's alone: Podman and Tart are reported on
  every clone. The doctor decides it afresh on each run, so a product that comes to need the browser
  is reported on the next run *(added — not in the input; the stand-in's answer, not the owner's:
  `trail/prd/cycle-5.md` § 4.2)*.
- Fails only when a required tool is missing or too old.
- Reports only: installs, upgrades and changes nothing.

**The install list** installs the required tools and the ones needed by the product, except the
browser, which comes from the product's own browser tooling *(added — not in the input; the
stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.1)*, and not gh.
It also installs the code-quality analyzers whose install route in the doctor's inventory is
Homebrew. Those installs do not guarantee the pinned version; the doctor reports a mismatch
*(changed; verified: `onboarding/Brewfile`, the `scc` and `shellcheck` entries;
`onboarding/doctor.sh`, `DOCTOR_QUALITY_INSTALL` and `_report`)*.

**The folder.** The script, the doctor, the install list and their tests live in `onboarding/` at
the repository root, with nothing of them left under `core/tools/` or at the root. onboarding has its
own suite, run by its own test command.

## UX Notes

The person runs everything from a shell at the clone's root, on a Mac (the owner's accepted answer:
`trail/prd/cycle-1.md` § 1.9). The words are for someone who knows none of KensaiApp's words yet:
each question says what the change does and why the clone wants it, in everyday words. What must feel
effortless is the first run on a fresh clone: one command, a few questions, and a clone that works.

The path, end to end:

1. The person runs the script. It says what it is about to check.
2. It reports what it found, group by group.
3. If a required tool is missing, it offers to install it; the setup goes no further until all the
   required tools are there.
4. It asks about the product's tools when the clone has a project, and otherwise says they may be
   needed and for what.
5. It offers the code-quality analyzers it can install, names how to install the others, and then
   offers the optional parts, one at a time *(changed; verified: `onboarding/setup.sh`,
   `setup_main`; `onboarding/setup_tool_offers.sh`, `setup_quality_tools`)*.
6. It asks before each change to the clone, and says what each one does.
7. It ends with a short account of what it changed and what it kept, and the next step.

The states the person can land in *(added — not in the input; the stand-in's answer, not the owner's:
`trail/prd/cycle-2.md` § 2.9)*:

- **Already set up.** A second run says the clone is set up, lists what it kept, and changes
  nothing.
- **Declined a required tool.** The script stops, says which required tool is missing and that
  running it again picks up where it stopped. Nothing it had not been told yes to was changed.
- **Declined an optional part.** A finished setup; the closing words say the part can be added by
  running the script again.
- **A tool too old.** Treated as missing for its group: a required one is offered an upgrade, and
  the others are reported. Code-quality analyzers are checked against exact pins instead
  *(changed; verified: `onboarding/doctor.sh`, `_report`)*.
- **An analyzer missing, declined or at the wrong version.** Setup offers the supported install
  or names how to obtain the required release. Declining an offer leaves setup complete. A
  Homebrew install at another version is reported and setup continues *(changed; verified:
  `onboarding/setup_tool_offers.sh`, `setup_quality_tools`; `onboarding/setup.sh`,
  `setup_brew_install`)*.
- **No Homebrew.** The script says Homebrew installs the tools, asks before installing it, and on a
  no stops, naming what it would need.
- **Homebrew installed, the shell not set up to find it.** The script asks before adding the line,
  and on a no says the next shell will not find the tools and gives the line.
- **An Intel Mac with no Homebrew.** The script says Homebrew cannot be installed there, names uv,
  and changes nothing.
- **An install fails** (no network, no permission). The script says which change failed and why in
  its own words, keeps every change already made, and says that running it again resumes.
- **Run from outside a clone's root.** The script says where to run it and changes nothing.
- **The interactive form on a system other than a Mac.** The script says this version sets up a Mac
  only, names the unattended form for CI, and changes nothing.
- **No one to answer, not the unattended form.** It never waits: it stops with a failing result and
  names the unattended form.
- **Unattended, with a required tool missing.** It stops at once with a failing result, naming the
  tool; it never waits for an answer.
- **Unattended, with a tool needed by the product or an optional part missing.** It reports it and
  passes.
- **Unattended, with an analyzer missing or at the wrong version.** It reports it and passes
  *(changed; verified: `onboarding/setup.sh`, `_setup_leave_out_tools` and
  `setup_unattended_walk`)*.

The doctor's output reads as four labelled groups and one verdict line, so a person sees at a glance
whether anything they need is missing *(changed; verified: `onboarding/doctor.sh`, `_report`)*.

## Scope (In)

- One setup script: the check, the questions, the changes, the closing words, and its unattended
  form.
- The doctor, sorted into the four groups, failing only for a required tool *(changed; verified:
  `onboarding/doctor.sh`, `_report`)*.
- The install list, without gh and without the browser.
- The folder `onboarding/` at the repository root holding all three and their tests, moved from
  `core/tools/` and the root.
- A Mac with only git and Claude Code as the starting machine for the interactive script, and a Mac
  or Linux machine that already holds the required tools for the unattended form.

## Out of Scope

- **Machinery KensaiApp's own parts call.** That stays in `core/tools/`.
- **Launching agent runs.** The script starts no agent run, so it is not a launcher (the owner's
  accepted answer: `trail/prd/cycle-1.md` § 1.5).
- **Shipping to the satellites with `core/`.** The folder is not under `core/`, so it does not
  travel with core (the owner's accepted answer: `trail/prd/cycle-1.md` § 1.5). A satellite gets no
  doctor or setup script from KensaiApp with core, and keeps whatever it already has *(added — not
  in the input; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.6)*.
- **The README's Get started and the public repository.** The presence instance cuts the public
  repository and rewrites Get started around the script (the owner's accepted answer:
  `trail/prd/cycle-1.md` § 1.5).
- **Setting up a project.** The script ends by saying how to ask for one; it does not do it.
- **Running the instance's experience skills** *(changed — see Core Features)*.
- **The interactive script on Linux, and native Windows in either form** *(added — not in the input;
  the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.7)*.
- **Installing tools in the unattended form.** It installs nothing; a machine that runs it holds the
  required tools already *(added — not in the input; the stand-in's answer, not the owner's:
  `trail/prd/cycle-2.md` § 2.4)*.

## Assumptions

- A newcomer's Mac already has git and Claude Code, and nothing else KensaiApp needs.
- Homebrew can install every tool the setup installs on an Apple Silicon Mac. It refuses an Intel Mac
  (verified (external): `https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh`, its
  processor check; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 2.3).
- A machine that runs the unattended form, in CI or the release suite, already holds the required
  tools *(added — not in the input; the stand-in's answer, not the owner's: `trail/prd/cycle-2.md`
  § 2.7)*.
- Each tool's group is right today: it is a fact about the rest of KensaiApp, which keeps moving,
  and a tool gaining or losing a use changes its group.

## Dependencies / Integrations (Conceptual)

- **Homebrew**, to install the tools on a Mac.
- **Claude Code or Codex, git and uv**, which the setup requires.
- **Podman and Tart**, when the product needs them.
- **The product's own browser tooling**, which installs the browser when the product's scenarios
  open one.
- **The journey server and the telemetry package**, which the setup offers to add.
- **The notifier and the messaging service it sends through**, which the setup offers to set up.
- **The public release**, cut by the presence instance, which decides how this folder reaches it. The
  fresh-clone proof is run on the public release, so it can be run only once the release carries
  the folder (recorded below as a gate).
- **The release suite's machine**, cut by the presence instance. It holds no coding-agent command
  today, so the unattended run there fails on a required tool until it carries one; that is a change
  to the presence instance's cut, not to this product (the stand-in's answer, not the owner's:
  `trail/prd/cycle-2.md` § 2.7).

(The owner's accepted answers: `trail/prd/cycle-1.md` §§ 1.1, 1.8.)

## Data & Privacy

- onboarding stores nothing about the people who use it, and receives no personal data (the owner's
  accepted answer: `trail/prd/cycle-1.md` § 1.7).
- It changes things outside the clone only on a yes: tools installed on the machine, the line in the
  person's shell setup that lets a new shell find Homebrew, the person's own coding-agent settings
  when the journey server is added for every session, and the telemetry package's place under their
  home folder. What the telemetry package records is that package's, and the script says what it is
  for before asking.
- Setting up the notifier, on a yes, keeps its credentials on the person's machine and never in a
  repository, so no clone or commit carries them (verified (external): the presence instance's
  finding on the notifier's installer, § What is asked, "stores the token outside every repository").

## Risks

- **A release omits the folder.** The fresh-clone proof needs a release carrying `onboarding/`;
  the performed release step is recorded under Gates & External Dependencies.
- **The groups go stale.** A tool gaining a use elsewhere in KensaiApp — gh, say — while the doctor
  does not check it at all, puts the doctor back to misleading.
- **The old place is still followed.** Anyone, or any document, that runs the doctor from
  `core/tools/` finds nothing there after the move.
- **Installing Homebrew needs an administrator's password** when its folder cannot be created
  without one (verified (external): `https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh`,
  its permission check). A newcomer without one stops at the first step.
- **An Intel Mac cannot be set up from nothing.** Homebrew refuses it, so a newcomer on one with no
  Homebrew cannot get uv through the script.
- **The release suite's unattended run fails until its machine carries a coding-agent command.**

## Open Questions

None.

## Gates & External Dependencies

- **The public release carries `onboarding/`** — gates the fresh-clone success bar, and with it the
  project's finish line; it does not gate building the script or the doctor. Owner: the owner,
  through the presence instance, which cuts the public repository (confirmed as a gate, the
  stand-in's answer, not the owner's: `trail/prd/cycle-2.md` § 3.1). **Performed for the recorded
  public release 0.7.1** (verified:
  `system/projects/onboarding/docs/fresh-clone-run/2026-12-04_v0.7.1/1_clone_and_setup.txt:L6-L7,L356-L376`,
  "KensaiApp 0.7.1" and "This clone is set up."). This establishes the release prerequisite,
  not the whole fresh-clone success bar: the recorded run contains projects and does not establish
  the no-project case (same transcript, L370-L372, "Not asked about"; correction confirmed by the
  stand-in, not the owner: `trail/prd/cycle-7.md` § 4.1).
