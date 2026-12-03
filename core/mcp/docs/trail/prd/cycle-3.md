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

### 2.1 A run launched under a seat is listed none of the server's tools
> Raised in the last round as § 2.4 by `companion-self-answer`, with its slot left open (`docs/trail/prd/cycle-2.md` § 2.4). The facts it named are corrected in the PRD; the product call below is what is left.
- **Drafted into the PRD:** Target Users says a run launched under a seat — a seat's agent, a step of the change chain — takes every role's skills from the server but is listed none of its tools: it does not read the journey, ask for a move or start a launcher through it. Core Features, **Tools by seat**, now says what each start lists: the owner's start every tool; the PM, Principal PM and Scrum Master the reading tools and their own moves; any other seat the reading tools; a launched run none. **Serving skills** and UX Notes, **Degraded**, now say a launched run is served no skill today, and that the product serves it its role's skills.
- **Rationale:** Your setup answer says the seats' agents and the chain's runs "take their tools and skills" from the server. The server says otherwise for tools, on purpose: "Under a stamp, the server lists no tool, whatever seat the stamp names and whatever role the start was given", and the agent runner sets that stamp "in the runs it launches, the steps of the change chain among them" (`core/tools/kensai/entrypoints/kensaiapp/server.py`, module header, the tools). That rule went in as a tool-access guard, so a launched run cannot start moves or launchers by itself. I kept the guard and changed your wording, because a run that could start the owner's walks from inside a walk is a different product from the one the rest of the PRD describes. Skills are the other way round: the PRD already says every role's run gets them from the server, so the launched run is served none today and that gap stays the product's to close. The first PRD said a seat's run "sees the moves and launchers that seat may use" and tagged it verified; that was a misreading of the same header, and it is corrected. Override if launched runs should read the journey through the server, or ask for their own seat's moves.
- **Confirm or override:** confirm (owner's answer)

### 2.2 OpenAI's skills page names plugins as a way skills reach Codex, which the PRD's risk leaves out
> Raised by `companion-self-answer` while it answered `system/projects/mcp/finish_line_open_issues.md` § 2.1 on 2026-11-27. No `product-prd` run wrote this item. The run re-read the page the PRD's risk cites, because its answer on the finish line rests on it, and found the page now says more than the PRD reports.
- **Proposed for the PRD:** Risks, **Skills in an interactive Codex session**, keeps its point: nothing on OpenAI's page says Codex takes skills from an MCP server. It drops "lists only local skill folders" and says instead what the page lists: six local skill folders, and plugins, which the page recommends for sharing skills and which may carry skills and an MCP server connection together. The risk's last sentence then names the question that is left: whether kensaiapp can hand an interactive Codex session its roles' skills from the server, through something a clone sets up once, without a skill folder of copies.
- **Rationale:** The page at https://learn.chatgpt.com/docs/build-skills, re-read 2026-11-27, lists six local skill folders. It also says plugins "can include one or more skills", can "optionally bundle registered MCP server connections", and are the route it recommends for sharing skills. It says nothing of skills served by an MCP server. So the PRD's "says nothing of a server" still holds, and "lists only local skill folders" no longer does. The gap matters to the reader the risk is for: it is the one place the PRD says what an interactive Codex session can take its skills from. The finish line's answer on Codex sessions (`system/projects/mcp/finish_line_open_issues.md` § 2.1) is built on the page as it reads today.
- **Confirm or override:** confirm, with two additions. The page, re-read again on 2026-11-27, says what the item says: six local skill folders, plugins that "can include one or more skills" and "can also optionally bundle registered MCP server connections", "For reusable distribution of your own skills, prefer plugins", and no sentence about skills served by an MCP server. First addition: the risk should not read as if a plugin answers it. The skills a plugin includes are skill files packed into the plugin, so a plugin carrying copies of the roles' skills is a skill folder by another name, which the finish line rules out ("A folder of skill copies added to the session does not count", `system/projects/mcp/finish_line_open_issues.md` § 2.1). What a plugin can bundle that matters here is the server connection. Second addition: drop the risk's closing branch "or does not get them only from the server". The finish line keeps an interactive Codex session inside done, reached by kensaiapp's own work, so the PRD may no longer offer that session a way out. The question left is the one the item names. Reasoning: core/mcp/docs/trail/prd/self_answer-3.md (stand-in answer, not the owner's)

## 3. Directives — an external action the owner confirms as a gate

## 4. Raised from downstream — an item from a seat that did not write the PRD
