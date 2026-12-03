# PRD open issues — mcp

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

## 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override

### 2.1 The server is used from Claude Code and Codex, not Claude Code alone
- **Drafted into the PRD:** Dependencies names Claude Code and Codex as the sessions the server is used from. Risks says it is not established that Codex takes skills from a server, so "every role gets its skills only from the server" could leave a Codex run without its skills.
- **Rationale:** Your setup answers say "Claude Code today". But the server's changelog tells Codex users to remove and re-add it too, and kensaiapp runs each seat on Claude Code or Codex. OpenAI's documentation describes Codex skills as local files and says nothing about taking them from a server. The product question is yours: must skills reach a Codex run through the server too, or is serving skills a Claude Code promise for now?
- **Confirm or override:** confirm, with an addition. Skills must reach a Codex run through the server too; serving skills is not a Claude Code promise. The owner ruled on 2026-09-22 that Claude and Codex have the same features, with anything provider-specific kept in the code that talks to the provider. The addition fixes the Risk. "Only from the server" does not need Codex's own client to speak the skills extension: kensaiapp's own runner can be the server's client and hand the skills to a Codex run, and that is the plan already cut for the chain's runs, "for Claude and Codex alike". The risk that stays is narrower: an interactive Codex session, where no kensaiapp runner stands between Codex and the server. OpenAI's skills page, re-read 2026-11-27, lists only local skill folders. Reasoning: core/mcp/docs/trail/prd/self_answer-1.md (stand-in answer, not the owner's)

### 2.2 When the success bars are read, and one bar I added
- **Drafted into the PRD:** The bars are read when the project's finish line is reached, and each one holds at every change after that. I also added a fifth bar: nothing of the server is left under `core/tools/kensai/`.
- **Rationale:** A bar that no date ever reads can never fail. None of the inputs gives it a date, so I tied it to the finish line. The fifth bar holds the "moving out" in your first answer to a check.
- **Confirm or override:** confirm, with two additions. First, the fifth bar is not an addition of yours: the owner's own finish-line answer says "with nothing of it left under core/tools/kensai/" (system/projects/mcp/finish_line_open_issues.md § 1.1), so drop its "added — not in the input" tag and cite that answer. Second, the finish line the owner described is the same set of conditions as these bars, so reading them at the finish line alone cannot fail; what gives them weight is "holds at every change after". Say how each is seen at a later change: bars 1 and 2 run on every change, with the suite and the layer test, but bar 5 needs a check that runs on every change too, not a look at the folder once. Reasoning: core/mcp/docs/trail/prd/self_answer-1.md (stand-in answer, not the owner's)

### 2.3 The experience states in UX Notes are mine
- **Drafted into the PRD:** UX Notes covers first run, a started move ("started", not "done"), an empty journey that reads as an answer and not an error, refusals that name what is missing, skills left out with a line saying so, and the failure when a registration points at a path the server has left.
- **Rationale:** Your answer gives only where it is used (a terminal coding-agent session). I drafted the states from how the server runs today, so that whoever designs its experience has them to start from. The empty-journey line is a requirement I am adding, not something I checked in the code.
- **Confirm or override:** confirm, with three additions. First, the empty-journey state is already how the server works, so tag it as verified: a journey folder with nothing in it gives an empty reading and no error (core/tools/kensai/domain/journey/journey_reading.py, module header, and its test of an empty journey folder). Second, the Empty state should say where empty stops: a project with no journey folder at all is refused, not read as empty, and a seedbed holding two or more seeds also reads as "no seed picked", so "nothing picked" can hide two seeds. Third, "First run" should say that an interactive session started with no role gets every served role's skills, not one seat's. Reasoning: core/mcp/docs/trail/prd/self_answer-1.md (stand-in answer, not the owner's)

### 2.4 A run launched under a seat gets no tools and no skills from the server today
> Raised by `companion-self-answer` on 2026-11-27, while it answered §§ 2.1–2.3. No `product-prd` run wrote this item. It came from reading the PRD whole against the server's own header, which the PRD cites as its evidence. Its reasoning is in core/mcp/docs/trail/prd/self_answer-1.md.
- **Drafted into the PRD:** Core Features, **Tools by seat**, says "a seat's run sees the moves and launchers that seat may use", tagged *verified: `server.py` module header*. UX Notes, **Degraded**, says "A start under a seat that is served no skills lists no skills", tagged the same way. Target Users says the seats' agents and the change chain's runs "take their tools" from the server.
- **Rationale:** The header the tags cite says otherwise for a launched run. The agent runner sets the seat stamp, `KENSAIAPP_SEAT`, "in the runs it launches, the steps of the change chain among them", and "Under a stamp, the server lists no tool, whatever seat the stamp names" and "A start under a seat stamp serves no skill" (`core/tools/kensai/entrypoints/kensaiapp/server.py`, module header, the tools). The role filter the PRD describes applies only to a start given `--role` with no stamp, and even then no role ever gets a launcher tool; only a start with no role does. So two "verified" tags rest on a misreading. The proposed change: say what is true today, that a launched run is listed no tool and served no skill, and keep the seats' runs taking their tools and skills from the server as the product's target, not as current behaviour. That target is the same path § 2.1's answer names for Codex, kensaiapp's runner being the server's client. Correct the two tags to what the header verifies.
- **Confirm or override:**

## 3. Directives — an external action the owner confirms as a gate

## 4. Raised from downstream — an item from a seat that did not write the PRD
