"""kensai.entrypoints.commit_builder — the one command that constructs every commit and merge.

Single place a caller (a skill, a workflow subagent, an interactive session)
hands a subject + body and its own identity, and gets back a commit or merge
with every required trailer in canonical order, with the git op already run.
One code path serves both `git commit` and `git merge --no-ff` — the merge
path additionally emits `Merge-Authorized:` in place of the directional
trailer and `Role:`.

The formats live in `core/tools/kensai/domain/commit_builder/message_format.py`, which is their
single source, and the actor -> Role and merge-authorizer tables live in
`core/tools/kensai/domain/commit_builder/role_tables.py`. The command reads both and hands the
message to the git operation it is for, which runs in `core/tools/kensai/domain/commit_builder/`
(`commit`, `merge` and `advance`) on the `Git` port.

`Co-Authored-By:` is optional on both ops. Every caller until 2026-09-03 was
an AI session with a real model to name, so the flag was required; the first
committer that runs no model at all — `core/launchers/product-skeleton/`, a
deterministic copier the owner invokes — has none, and naming one would put a
model's signature on bytes it never saw. Omitted, no line is written, and the
absence positively means no model authored the commit. Doctrine already
allowed it: `commit_format.md` makes `Role:` and `Surface:` the enforced set
and `verify_commit_msg.py` presence-checks exactly those two, so only this
CLI insisted.

The staged-set guard and what a commit takes: the `commit` op stages its `--rm` and `--add` paths
first. Unless the call passes `--take-index` or `--only`, the op then reads the staged set, with a
staged rename read as its two halves, and refuses, making no commit, when a staged path is not
covered by `--add` ∪ `--rm` ∪ `--staged`. (`--staged` is a declaration only: "this was staged
outside the builder, deliberately", for a caller that pre-staged with `git mv`.) The guard catches
what another session staged before the call. What the commit takes does not rest on that read.
Without `--take-index` or `--only`, the commit is made from a private index, an index file of the
call's own rather than the repository's shared one. It holds `HEAD`'s tree with each declared path
set to what the shared index holds for it when the private index is built. That includes what
another session staged for a declared path after the guard's read. A path the call did not declare
stays out of the commit and stays staged, whenever another session stages it. The commit still runs
through `git commit`, so every hook runs on what it lands. `git commit-tree` is not used, because it
would bypass the `commit-msg` hook that verifies every trailer. `--only` commits the declared paths
through git's own `--only`. `--take-index` waives the guard for one call and commits the whole
shared index, for an interactive session that staged by hand and cannot usefully enumerate paths.

A call that is refused, fails or is interrupted (SIGINT, as Ctrl-C sends) after its staging began,
and makes no commit, puts back every index entry its own `--rm` and `--add` changed. It writes
nothing else: not another session's staging, not a path declared with `--staged`, and no file in
the working tree. A call whose process is killed from outside by any other signal, such as SIGTERM
or SIGKILL, puts nothing back. Every index entry its own `--rm` and `--add` had changed by then
stays as the call left it in the shared index. The commit the killed call had already started may
still land. When git refuses the put-back, the call's message lists the paths it could not put
back, and offers commands to unstage them or to run the call again only when it lists at least one.
What the message says in each case is stated in `core/doctrine/governance/commit_format.md`, under
"A call that fails puts back its own staging".

A third, non-required trailer — `Skill-Version:` — records provenance: which
skill produced this commit's output, at what declared semantic version and
exact source SHA (`<name>@<semver> <sha>`, added 2026-07-09). It is stamped
**iff** the caller passes `--skill <name>`, naming the producing skill outright
(explicit-only, 2026-07-24). The earlier `--actor` → `ACTOR_SKILL` derivation
was retired: it inferred *what skill produced the output* from *who committed*,
so any role or general-purpose session that committed via `--actor` without
running a skill got a skill falsely stamped. Absence of the line now positively
means **no producing skill authored this commit** — a role or general-purpose
session hand-authoring, a `pm` seal/bookkeeping commit, every merge — never
"unknown." `resolve_skill_version`, in
`core/tools/kensai/domain/commit_builder/skill_version.py`, turns the explicit name
into the value and it is placed last in the trailer block — on the `commit` path
only. A merge is authored by the merge authorizer, not a producing skill,
so it never carries the line. Its presence or absence never blocks a commit;
the required set `verify_commit_msg.py` enforces is unchanged.

`Prompt-Version:` is its sibling, and answers the case `Skill-Version:`
structurally cannot (added 2026-08-20). A **prompt** read straight by a
session has no `SKILL.md` to read a version out of, so its output committed
with no provenance line at all — making a run that followed a versioned lens
byte-identical to a hand-authored commit. `--prompt <name>` names the prompt
outright and stamps `Prompt-Version: <name>@<semver> <sha>`, resolved from
`core/prompts/<name>.md`, or — for `<skill>/<prompt>` — from that skill's own
`prompts/<prompt>.md` — a **name**, never a path, because `--repo` is
frequently not the instance and there is exactly one `core/prompts/` (a
satellite carries no `core/` at all and resolves `<CORE>` to this instance's).
The two trailers are independent facts — which skill ran, which prompt ran —
so there is no mutually-exclusive group: a thin skill over a fat prompt
records both, in that order. Everything else is `Skill-Version:`'s contract
verbatim: explicit-only, non-required, best-effort, omitted rather than
fabricated, and never on a merge.

`Workflow-Version:` is the third of the set, and closes the last silent case
(added 2026-08-25). A **workflow** can hold the load-bearing half of a
capability — the SDD conversation's turn loop, closure rule and report
derivation all live in `.claude/workflows/sdd-conversation.js` — so a run could
commit a document while naming the skill and the prompt and staying silent
about the component that actually drove it. `--workflow <name>` stamps
`Workflow-Version: <name>@<semver> <sha>` from `.claude/workflows/<name>.js`.

Its **read** is the one thing that does not copy from its two siblings. A skill
and a prompt both declare their version in frontmatter; a workflow has none,
and `versioning.md` puts its `// Version: x.y.z` marker **below** the `meta`
block rather than at the head of the file — because the workflow tests execute
the real bytes through an anchored `source.replace(/^export const meta/, …)`
that anything above the block would turn into a no-op. So the workflow resolver, in
`core/tools/kensai/domain/commit_builder/workflow_version.py`, reads a comment,
not frontmatter. Everything else is the siblings' contract verbatim: a bare name
(never a path), resolved against the **instance** repo and never `--repo`,
explicit-only, non-required, best-effort, omitted rather than fabricated, and
never on a merge.
"""

__version__ = "1.0.0"
