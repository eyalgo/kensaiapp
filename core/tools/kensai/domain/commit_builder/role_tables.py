"""role_tables.py — which identities may author a commit or authorize a merge.

`AGENT_ROLE` is this module's sole home for the actor -> Role mapping (the
`enforce_commit_role.py` PreToolUse hook that used to keep a mirror of it was
retired 2026-07-07; this module is the only copy now). `MERGE_AUTHORIZER` and
`INTERACTIVE_MERGE_AUTHORIZERS` are the closed sets of who may authorize a merge. The
formats that read these tables are `message_format.py`'s.
"""

from __future__ import annotations

# Actor identity (the caller's own `agent_type` — a workflow subagent's
# identity, e.g. "developer", "tech-lead") -> doctrine Role value. This is the
# sole home of the mapping (the `enforce_commit_role.py` hook that once
# mirrored it was retired 2026-07-07). Add a row here (and to
# `commit_format.md`'s Role list) to admit a new actor.
AGENT_ROLE = {
    "cpo": "CPO",
    "cto": "CTO",
    "cdo": "CDO",
    "product-owner": "Product Owner",
    "architect": "Architect",
    "tech-lead": "Tech Lead",
    "developer": "Developer",
    "senior-engineer": "Senior Engineer",
    "content-manager": "Content Manager",
    "content-editor": "Content Editor",
    "qa": "QA",
    "pm": "PM",
    "principal-pm": "Principal PM",
    "principal-architect": "Principal Architect",
    "scrum-master": "Scrum Master",
    "kensaiapp-auditor": "KensaiApp Auditor",
    "kaizen-fix-author": "Kaizen Fix Author",
    "kaizen-fixer": "Kaizen Fixer",
}

# Merge actor -> `Merge-Authorized:` authorizer token.
#
# THIS TABLE IS AN ALLOWLIST, NOT A DICTIONARY, AND ITS MEANING IS IN WHAT IT
# OMITS. Every value here is spelled identically in AGENT_ROLE, so as a
# translation table it would be pure duplication and someone would rightly
# delete it. What it does that AGENT_ROLE cannot is be **narrower**: AGENT_ROLE
# is everyone who may author a commit; this is the subset who may authorize a
# merge to main, which is the highest-consequence op in the repo.
#
# The omission that carries the policy: `developer` is in AGENT_ROLE and is NOT
# here, deliberately. A developer does not authorize a merge **to `main`** —
# the `senior-engineer` runs `development-code-integrity` over it first and
# merges on the strength of that pass. That separation is the whole point of
# the worker/reviewer split (the Developer implements, the Senior Engineer
# reviews and merges), and this table is where it is written down in executable form.
# `test_role_tables.py` pins the exclusion, because an intentional absence
# has no line to read and is otherwise indistinguishable from an oversight.
#
# A developer DOES authorize its own branch's `advance` — a merge that lands
# nothing on `main` and is the branch's own housekeeping. That path derives
# its authorizer from AGENT_ROLE directly, never from this table, so this
# stays the to-`main` allowlist alone.
#
# What this is NOT: enforcement. The actor is self-declared, so a `developer`
# passing `--actor pm` would produce `Merge-Authorized: PM` and nothing here
# would catch it. The table buys a stated policy and deliberate friction — you
# must edit it to add an authorizer — not a security control. Do not reason
# about it as a gate.
#
# Adding an ACTOR authorizer is a data change, not a new code path. An
# INTERACTIVE, human-gated merge does not belong here at all — it has no actor
# to key on; see INTERACTIVE_MERGE_AUTHORIZERS below.
MERGE_AUTHORIZER = {
    "pm": "PM",                            # the automated seal (tobiishi-seal)
    "senior-engineer": "Senior Engineer",  # merges after code-integrity passes on a branch
}

# The authorizers an INTERACTIVE caller may claim verbatim, with no subagent identity to derive
# from.
#
# This mirrors the commit path's `--actor` XOR `--role` split, which the merge path lacked: a merge
# the owner directed had no way to say so, and the only honest-looking option was to borrow an actor
# that did not do the authorizing. `Product` is what doctrine already named for this case —
# commit_format.md:
# "a future interactive, human-gated merge would derive Merge-Authorized: Product".
#
# It is a SET, not a free-form string, and that is the point. `--role` on the commit path is
# verbatim and unvalidated, which is fine there; a merge to main is the highest-consequence op in
# the repo, and MERGE_AUTHORIZER's whole value is being a closed, deliberately narrow list. An
# unchecked `--authorizer` would dissolve that in one flag — any caller could write anything and the
# allowlist would mean nothing. Two closed sets, one per identity kind, is what keeps the property
# true on both paths.
#
# Why `Product` cannot simply be a MERGE_AUTHORIZER row: that table is keyed by **actor** (a
# subagent `agent_type`), and its rows must be spelled as that actor's own `Role:` — a property
# test_role_tables.py pins as a strict subset of AGENT_ROLE. `Product` is a Role value
# with no corresponding subagent; there is no `product` agent to be the actor. It belongs on the
# interactive axis, not the actor axis.
INTERACTIVE_MERGE_AUTHORIZERS = {
    "Product",   # the owner directed this merge — a human gate, not an automated one
}
