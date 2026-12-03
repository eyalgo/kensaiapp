# PRD open issues — mcp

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
- **Answer:** The kensaiapp server: an MCP server a coding-agent session starts over stdio, which reads where a project's journey stands, asks for journey moves to be started under the seat that owns them, starts, stops and previews the owner's launchers, and serves each role its skills. It writes no file in any journey folder. It is moving out of core/tools/kensai/ into a folder of its own, core/mcp/, as the layered package kensai_mcp (domain, ports, adapters, entrypoints), still inside core and shipped with it to every satellite. *(the session's suggestion, accepted by the owner as shown)*

### 1.2 Who is it for?
- **Why it matters:** PRD: Target Users
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** The owner, asking from an interactive session where a project stands and what comes next; the seats' agents and the change chain's runs, which take their tools and skills from it; and every satellite, which gets it with core. *(the session's suggestion, accepted by the owner as shown)*

### 1.3 What's painful for them today that this removes?
- **Why it matters:** PRD: Problem Statement, Why This
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** Without it a session reads journey files and logs by hand, starts moves and launchers by hand, and each role's skills are reached through directories added to the session. Today the server itself has no project: its work sits on the tools journey beside everything else under core/tools/, its tests run only inside the tools suite, and every move of its code breaks every clone's registration. *(the session's suggestion, accepted by the owner as shown)*

### 1.4 What are the 3-5 main things they'll do with it?
- **Why it matters:** PRD: Key Use Cases, Core Features
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** 1. Read a project's journey, its change walk's steps and its walks' states as data. 2. Ask for a journey move, run as its own run under the seat that owns it. 3. Start, stop and preview the owner's launchers for a project. 4. Get each role's skills served from the server rather than from added directories. 5. Register it once, through one fixed start file, so a later move inside its folder breaks no registration. *(the session's suggestion, accepted by the owner as shown)*

### 1.5 What is it deliberately not?
- **Why it matters:** PRD: Out of Scope
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** It writes no file in any journey folder; what a started run or launcher writes is that run's own work. It does not wait for, read or follow a run or launcher it started. It is not a separate repository and does not leave core. It does not decide what runs next; the programs under core/tools/ and the seats do. *(the session's suggestion, accepted by the owner as shown)*

### 1.6 How will you know it's working?
- **Why it matters:** PRD: Goals, Success Metrics
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** Its own suite, run by its own test command, is green; the layer test holds the four layers of kensai_mcp as it holds kensai's; a session in this instance and in each satellite lists its tools and skills after a clone, with no path change; and a role's run gets its skills only from it. *(the session's suggestion, accepted by the owner as shown)*

### 1.7 Does it handle people's personal data?
- **Why it matters:** PRD: Data & Privacy
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** No *(the session's suggestion, accepted by the owner as shown)*

### 1.8 Does it rely on other services - a login, payments, an API?
- **Why it matters:** PRD: Dependencies / Integrations
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** Yes: the Model Context Protocol over stdio, with its skills extension, as Claude Code speaks it; the owner's launchers under core/launchers/ and the skill launcher that starts a move's run; and the journey files and walk state files it reads. *(the session's suggestion, accepted by the owner as shown)*

### 1.9 Where will people use it?
- **Why it matters:** PRD: UX Notes
- **Reasoning / what would settle it:** Asked of the owner in the project-setup interview; answered there.
- **Answer:** Desktop / terminal: inside a coding-agent session, Claude Code today, as a local MCP server. *(the session's suggestion, accepted by the owner as shown)*

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

## 3. Directives — an external action the owner confirms as a gate

## 4. Raised from downstream — an item from a seat that did not write the PRD
