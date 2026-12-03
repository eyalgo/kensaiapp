# PRD open issues — onboarding

> **Round 0.** Written by `project-setup` from the owner's interview, before any draft existed. Every answer below is the owner's own, except any marked as the session's suggestion, which the owner accepted or edited.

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

### 1.1 In a sentence or two, what is it?
- **Why it matters:** PRD: Blurb, Purpose
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** The user-facing parts of KensaiApp: what a person runs on their own machine to set a clone up and to check it, as against the machinery KensaiApp's own parts call. It starts with one setup script, run from a fresh clone and again at any time, together with the doctor that reports which tools the machine has and the Brewfile that installs them. They live in a folder of their own at the repository root, onboarding/, moved there from core/tools/ and the root. The public repository is cut by the presence instance, which decides how this folder reaches it. *(the session's suggestion, accepted by the owner as shown)*

### 1.2 Who is it for?
- **Why it matters:** PRD: Target Users
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** A person who has just cloned KensaiApp, on a Mac with only git and Claude Code, and who knows none of KensaiApp's words yet; and the owner, who runs the same script again on an existing clone to check it; and CI and the release suite, which run it unattended. *(the session's suggestion, accepted by the owner as shown)*

### 1.3 What's painful for them today that this removes?
- **Why it matters:** PRD: Problem Statement, Why This
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** A newcomer sets a clone up by hand: brew installs, copying the providers file, the journey server's registration line and the telemetry setup, with no script tying them together. The doctor fails when any of six tools is missing, though only three are always needed, and it checks one tool nothing calls. And the tools a person runs sit in core/tools/ among the machinery KensaiApp's own parts call, so nothing on disk says which ones are for the user. *(the session's suggestion, accepted by the owner as shown)*

### 1.4 What are the 3-5 main things they'll do with it?
- **Why it matters:** PRD: Key Use Cases, Core Features
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** 1. Run one setup script on a fresh clone and get a working clone, asked before each change and told what each one does. 2. Run it again at any time, and have it keep what the clone already holds. 3. Run the doctor and see each tool in its group: required, needed by the product, optional, needed by nothing. 4. Run the script unattended in CI and the release suite, taking the defaults and asking nothing. 5. Be told the next step in plain words when the setup ends. *(the session's suggestion, accepted by the owner as shown)*

### 1.5 What is it deliberately not?
- **Why it matters:** PRD: Out of Scope
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** It is not machinery KensaiApp's own parts call; that stays in core/tools/. It starts no agent run, so it is not a launcher. It is not under core/, so it does not ship to the satellites with core. It does not write the README's Get started or the public repository; the presence instance cuts the public repository and rewrites Get started around the script. *(the session's suggestion, accepted by the owner as shown)*

### 1.6 How will you know it's working?
- **Why it matters:** PRD: Goals, Success Metrics
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** A fresh clone of the public release, on a Mac with only git and Claude Code, is set up by the clone, the script and its answers, and is asked for podman or tart only when its product needs one. The doctor exits 1 only for a missing required tool. The unattended run passes in CI. Its own suite, run by its own test command, is green. *(the session's suggestion, accepted by the owner as shown)*

### 1.7 Does it handle people's personal data?
- **Why it matters:** PRD: Data & Privacy
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** No *(the session's suggestion, accepted by the owner as shown)*

### 1.8 Does it rely on other services - a login, payments, an API?
- **Why it matters:** PRD: Dependencies / Integrations
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** Yes: Homebrew, to install the tools; Claude Code or Codex, git and uv, which it requires; Podman and Tart, when the product needs them; and the journey server and telemetry it sets up. *(the session's suggestion, accepted by the owner as shown)*

### 1.9 Where will people use it?
- **Why it matters:** PRD: UX Notes
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** Desktop / terminal: run from a shell at the clone's root, on a Mac today. *(the session's suggestion, accepted by the owner as shown)*

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

## 3. Directives — an external action the owner confirms as a gate

## 4. Raised from downstream — an item from a seat that did not write the PRD
