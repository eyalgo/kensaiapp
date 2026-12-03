# Self-answer report — core/mcp/docs/PRD.md

## Header

- **Companion:** core/mcp/docs/PRD_open_issues.md
- **Document:** core/mcp/docs/PRD.md
- **Decided by:** `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` v1.5.0
- **Date:** 2026-11-27
- **Sources re-read:** None. The one answer this run reached rests on files in this repository: the
  server's module header, the owner's rulings in the server seed, and the PRD's first round. No
  outside source bears on it.

## Items worked

None this run.

## Left for the owner

### 2.1 — A run launched under a seat is listed none of the server's tools

- **Bucket:** 2. Choices to confirm — the CPO drafted a best-effort answer; confirm or override
- **Verdict:** left for the owner
- **Why:** You have already been asked this, and you have answered it two ways. Nobody has picked
  between them since, so the pick is yours. A stand-in confirming either way would be choosing
  between your own words.
  - *What you said.* On 2026-11-21 you agreed that "a chain-launched run gets an empty set, or only
    its seat's" (`tools · nemawashi · 2026-11-21_a-session-starts-stops-and-previews-a-walk-through-the-server`,
    owner ruling 3). That is two options, not one. The blind review of that seed's route then left
    "what a chain-launched run gets (none, or its seat's)" open for you, as reading A. It was closed
    on 2026-11-22 by the PM's refine, as "settled by what landed", which means the code made the
    choice and you did not. Then the PRD's first round took a setup answer you accepted, in which
    the seats' agents and the chain's runs "take their tools and skills from it"
    (`core/mcp/docs/trail/prd/cycle-1.md` line 35). The draft keeps the code's choice and changes
    your setup wording to match it.
  - *Why it is not mine to settle.* It is a question about what the product does for one of its
    users, and the answer is a safety trade-off you carry: whether a run nobody is watching may
    start other runs. Your own ruling kept both options open. I can name what I cannot see, which is
    whether "only its seat's" was something you wanted to come back to. That is a named gap, not a
    general worry.
  - *The facts are right.* The draft says what the server does today, and the server says the
    same: "Under a stamp, the server lists no tool, whatever seat the stamp names and whatever role
    the start was given", and the agent runner sets that stamp "in the runs it launches, the steps
    of the change chain among them" (`core/tools/kensai/entrypoints/kensaiapp/server.py`, module
    header, lines 56–62). So the only open question is the product call, and the item heading says
    so.
- **The answer I would have given:** confirm, with the reason changed and one addition. A run
  launched under a seat gets none of the server's tools, in this version of the product.
  - *The real reason.* The draft's reason is that a run starting your walks from inside a walk would
    be "a different product". That is true, but it is not why. The reason is a rule kensaiapp
    already has: "Programs under `core/tools/`, not a model, decide what runs next" (`kensaiapp.md`
    § *What this is about*). The PRD says the same under Out of Scope, *Deciding what runs next*.
    A launched run that could ask for its own seat's moves would be a model deciding what runs next,
    from inside a run a program started. So the seat's-moves option goes against a rule that is
    already settled, not just against this PRD.
  - *Reading tools, too.* Reading cannot start anything, so the guard is not the reason a launched
    run gets no reading tools. The reason is that no run has needed them. A delivery run works from
    its change folder, and a definition run may read the journey but not cite it (`<CORE>/roles/CROSS_ROLE.md`
    § 5). No item and no input names a launched run that needed to read the journey through the
    server. So: not until one does, and the PRD should not promise it.
  - *The addition.* Your setup answer should be narrowed in the PRD in your name and not only in the
    CPO's: launched runs take their skills from the server, and none of its tools. Your ruling 2
    pointed the other way, "any skill/launcher that is part of a chain will eventually be a tool in
    the mcp server". That is about what the server offers the owner's session and the three journey
    seats, not about what a launched run may call. So it does not conflict with this answer.
  - *Failure paths.* Concurrent: a launched PM run that could ask for a move could start the same
    move the walk program is about to start, and the move would run twice. Under this answer that
    cannot happen. Absent: the stamp also takes away skills today ("A start under a seat stamp serves
    no skill", same header). The product promises launched runs their skills, so whatever fetches
    them must get them without carrying the stamp that turns them off. The plan seed says the agent
    runner fetches them as the server's client. How it does that is for the steps after the PRD, but
    if it is missed, the chain's runs get no skills at all.
  - *What would have changed my answer.* If you had picked "only its seat's" after 2026-11-21, or if
    a launched run had been recorded as needing to read the journey, I would have overridden the
    draft. If your setup answer and ruling 3 agreed, I would have confirmed it myself.

## Skipped

None this run. Sections 1, 3 and 4 hold no item.

## Companions opened

None this run.

## Launchers owed

None this run.
