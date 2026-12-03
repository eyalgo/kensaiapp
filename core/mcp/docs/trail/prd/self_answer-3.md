# Self-answer report — core/mcp/docs/PRD.md

## Header

- **Companion:** core/mcp/docs/PRD_open_issues.md
- **Document:** core/mcp/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-11-27
- **Sources re-read:** https://learn.chatgpt.com/docs/build-skills, re-read 2026-11-27. It lists six
  local skill folders: three repository ones (`$CWD/.agents/skills`, `$CWD/../.agents/skills`,
  `$REPO_ROOT/.agents/skills`), the user's `$HOME/.agents/skills`, the admin's `/etc/codex/skills`,
  and the system skills bundled with Codex. It says "Plugins can include one or more skills", "They
  can also optionally bundle registered MCP server connections", "For reusable distribution of your
  own skills, prefer plugins". No sentence on the page says an MCP server provides or serves skills.
  It does not say how a plugin is installed.

## Items worked

### 2.2 — OpenAI's skills page names plugins as a way skills reach Codex, which the PRD's risk leaves out

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** confirmed with addition
- **Why:** The proposal is right, and the page says what it says it does. I add two things it does
  not follow through.
  - *Whose it is.* The change lands in this PRD's Risks section and corrects a claim the PRD makes
    about an outside source. It commits nobody to anything. So it is mine to answer in the owner's
    seat.
  - *The facts hold.* I re-read the page instead of trusting the item (see Sources re-read). Six
    local folders, plugins that can carry skills and MCP server connections, plugins recommended for
    sharing skills, nothing about a server serving skills. So "says nothing of a server" still holds
    and "lists only local skill folders" no longer does. That is a fact in the PRD that is now
    false, which is enough on its own to change it.
  - *First addition: a plugin is not the answer by itself.* As written, the proposal could be read
    as "plugins are the way in". But the skills a plugin includes are skill files packed into the
    plugin. A plugin carrying copies of the roles' skills is a skill folder by another name. The
    finish line's answer on this same question rules that out: "A folder of skill copies added to
    the session does not count" (`system/projects/mcp/finish_line_open_issues.md` § 2.1). What a
    plugin can carry that bears on the risk is the server connection. Whether Codex then takes
    skills from that server is still not documented. The risk should say that, so no later reader
    takes "ship a plugin" as having closed it. This rests on my reading that a plugin's skills are
    files inside it. The page does not say otherwise, but it does not describe a plugin's layout
    either.
  - *Second addition: the closing branch goes.* The risk ends "or does not get them only from the
    server". The finish line now keeps an interactive Codex session inside done, reached by
    kensaiapp's own work and not by waiting on OpenAI (same file, § 2.1). The PRD's Goals and
    Success Metrics already say "on Claude Code and on Codex alike". So the PRD can no longer offer
    that session a way out. The proposal's new last sentence already names the question that is
    left, and it replaces that branch.
  - *Failure paths.* Stale: the page changed once since the PRD's first round and can change again.
    The risk's source tag should carry the re-read date, so the next reader knows how old the
    reading is. Absent: if the page cannot be reached on a later round, the risk stands as last read
    and says so. Refused: if Codex never takes skills from a server, the risk's question is still
    the right one. kensaiapp then has to build the route itself, and that is the work the finish
    line already counts.
  - *What would have changed my answer.* If the page described skills served by an MCP server, or a
    plugin that loads skills from a server instead of packing them, I would have overridden the
    proposal and closed the risk.

## Left for the owner

None this run.

## Skipped

- **2.1 — A run launched under a seat is listed none of the server's tools** — its slot was filled
  while this run was working, and this run did not write it. When the run read the companion, the
  slot was at its placeholder. When the run committed, it read "confirm (owner's answer)". That is
  not the stand-in's mark, so this run treats it as the owner's answer and leaves it as it stands.
  The commit that carried this run's answer to 2.2 (`32ae5a646`) staged the whole companion, so it
  carried that answer too, and its body wrongly says 2.1 was left for the owner. This report was
  corrected in the commit after it. Before the slot was filled, this run would have confirmed the
  draft with the reason changed: a launched run that could ask for its own seat's moves would be a
  model deciding what runs next, against kensaiapp's rule that programs decide it
  (`kensaiapp.md` § *What this is about*). The owner's confirm agrees with that.

Sections 1, 3 and 4 hold no item.

## Companions opened

None this run.

## Launchers owed

- **core/mcp/docs/PRD.md** — `<CORE>/launchers/skill/launcher.sh product-prd mcp`
