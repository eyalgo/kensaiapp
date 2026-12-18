---
version: "3.90.0"
---

# kensaiapp-instance structure manifest

Declares the expected file tree for a **kensaiapp instance** — a workspace that hosts one or more
**projects**.

Consumed by whatever stamps a kensaiapp:
- **Per-project (§2)** — `project-stamp` creates the folder tree from `templates/`.
- **Instance-level (§1)** — **`core/tools/spawn_satellite.py`, for a shared-core satellite.** It stamps
  the §1 files from `templates/`; § Templates layer names exactly which, and they are the whole of what
  it reads. It is the *code* replacement for the withdrawn `kensaiapp-spawn` **skill** (`f6d5c0a`),
  whose prose steps could assert something false with nothing to evaluate the assertion — which is how
  that skill's one run carried a sibling instance's own facts into a fresh instance.
  A **standalone** instance — one carrying its own `core/` — still has no stamper and is built by hand
  from `templates/`; `spawn_satellite.py` never creates a local `core/`, by design.
- **Audit** — **no executor today.** Nothing diffs this manifest against disk, which is why the
  enumerations below drift: with nothing counting them, each list is a floor rather than an inventory.

> **See also — the ordered setup flow.** This manifest declares *what* an instance's tree
> contains. The ordered flow for setting up a project — scaffold (which stamps the setup seed)
> → walk that seed's stations — lives in `setting_up_a_project.md`, its sibling in this folder.

> **Three scopes.**
> 1. **Instance-level** — shared, cross-project structure: doctrine, role definitions, app-level queues.
> 2. **Per-project** — one folder per project under `system/projects/<name>/`, owning that project's
>    Finish line (`finish_line.md`) + journey (its change-work in motion) + doctrine, and pointing at its product.
> 3. **Product** — what a project builds (`docs/fdr.md`, `docs/adr/`, `docs/nfdr.md` + code); lives **inside or outside**
>    the instance, bound by `Product path:` in `project.md`.
>
> *Organizing principle: decision records travel with the product; work-in-progress travels with the
> project; the project points at its product by path.*

> **Design principle — harmless.** A public kensaiapp **only creates files and sets pointers** (paths in
> `AGENTS.md` / loaders / `project.md`). It **never manipulates the user's environment or global Claude
> Code config** — no `CLAUDE_CONFIG_DIR`, no forced writes into the user's `~/.claude`, no assumption about
> how they launch Claude. Every system-touching skill obeys this.
>
> **Design principle — `<CORE>` indirection (core is referenced, never hardcoded).** The core root
> is bound in exactly one place: the `CORE=` value in the instance's untracked `.env` (template:
> `.env.example`; default `core/` — the vendored core, so a fresh clone is ready-to-run with no `.env`).
> The `resolve_core.py` SessionStart/SubagentStart hook resolves it once and injects the resolved path
> into session context. Every file that points into
> core — skills and their own `prompts/`, `core/prompts/*.md`, `system/loaders/*.md`, `system/projects/*/contexts/CONTEXT_PM.md`, `system/CROSS_ROLE.md`,
> `skills/*/.claude/agents/*.md` and an instance's own `.claude/agents/*.md` — references it **only** through the `<CORE>` token, **never** a literal `core/…`
> and **never** a host-global `~/.claude/…`.
> This is what lets the core root move (rename, relocate, centralize) by editing one line in `.env`. **Drift-checks
> (instance-wide):** a literal `core/…` path, or any `~/.claude/…` path, in a core-referencing file is a
> defect. (The harmless principle forbids `~/.claude/…`; this principle forbids the hardcoded `core/…`.)
>
> Every entry (or its section heading, when the whole group shares one) carries exactly one tag. What each
> disposition *does* — and the per-file content drift-checks — is defined in `setup_scope.md`; that file
> does **not** re-list this tree.
> - **`[hybrid]`** — create if missing; on fix, offer the a/b/c choice (template-owned, drift-checked).
> - **`[create]`** — create if missing; never overwrite, never delete.
> - **`[template]`** — the template's bytes, the same in every instance: create if missing, and rewrite from the template whenever the two differ.
> - **`[user]`** — never created or modified by setup, in any mode (user-/pipeline-authored).
> - **`[special]`** — host-local special files (`.gitignore`, `.claude/settings.local.json`): create if missing; per-file fix behavior (append-only / grant auto-fill) defined in `setup_scope.md`.

---

## 1. Instance-level (all instances) — shared across projects

### Root
- `AGENTS.md` — `[template]`, stamped from `templates/agents_md_template.md` — the instance's
  **routing**: the loader map, the direction-and-journey paths, the commit-format pointer and the
  doctrine stubs, all through `<CORE>`. It carries nothing true of one instance only, so it is the
  same bytes in every instance and `spawn_satellite.py` rewrites it on a re-run; an instance never
  edits its own copy. It names the identity file beside it twice — in a sentence, and as a bare
  `@kensaiapp.md` import line — because one provider expands an import and another reads only the
  sentence.
- `kensaiapp.md` — `[create]`, stamped from `templates/kensaiapp_md_template.md` — the instance's
  **identity**: its title, what it is about, its prime directives, its own commit trailers, and any
  standing statement true of this instance alone (a host's satellites, the state its own doctrine
  files are in). Filled at instance setup by `kensaiapp-michi` and the instance's from then on.
- `CLAUDE.md` — `[template]`, stamped from `templates/claude_md_template.md` — one line, the bare
  import `@AGENTS.md`, and nothing else. It is Claude Code's own entry point: with it in place the
  harness loads `AGENTS.md` through the import, and `kensaiapp.md` through `AGENTS.md`'s, rather than
  falling back to `AGENTS.md` and announcing the fallback at every session start. It states no
  routing and no identity of its own — anything written here belongs in one of the two files it
  leads to. `core/tools/check_satellites.py` names an instance whose copy is missing or has grown.
- `.gitignore` — `[special]`, stamped from `templates/gitignore_template.md`
- `.gitattributes` — `[create]` — one rule, `CHANGELOG.md merge=union`, so every changelog merges by
  union. Why is § *The changelog*.
- `.env.example` — `[create]` — tracked template for the untracked `.env` (`CORE=` binding; copied per machine via `cp .env.example .env`)
- `.providers.toml.example` — `[create]` — tracked template for the untracked `.providers.toml` (the provider each unforced launch goes to, read by `core/tools/providers.py`; copied per instance via `cp .providers.toml.example .providers.toml`, and to a new satellite by `core/tools/spawn_satellite.py`)
- `.telemetry.env` — `[user]` — tracked, and read on a host only: the one line naming the
  telemetry package's command for a launch whose environment holds no
  `KENSAIAPP_TELEMETRY_COMMAND`. `core/tools/telemetry_command.py` reads it as data, from the
  source host of the core a launch runs on, so a launch from a pin or for a satellite reads its
  host's file and a satellite needs none. The command's name is written there and in no file under
  `core/`. Without it, a launch whose environment names no command runs uninstrumented.
- `claude-design-instructions.md` — `[create]`, stamped from
  `templates/claude_design_instructions_template.md` — the instance's entry point into Claude Design,
  read by both of that tool's routes (a linked-folder run from its setup form, and a `/design-sync`
  run in this repository). Root because the tool's file selection starts from the connected folder.
  It **names no product** — it resolves the one it is told from `system/projects/<name>/project.md`
  `Product path:` — and it **enumerates no input filenames**, naming folders and telling the run to
  list them. `[create]` because the instance edits its own copy: one satellite's took eight commits to
  reach the shape the template carries, and a stamper that overwrote it would discard that. It points
  at **no path outside the instance folder**, so it is the one file here with no `<CORE>` reference
  by design — the linked-folder route copies selected files out of the connected folder and follows
  no path leading out of it (`setup/shared_core_instance.md` § What is shared: a satellite has "no
  local `core/`" of its own, so a core pointer here is dead for that route).
- `README.md` — `[user]` — the instance's public-facing summary. A *summary*: the load-bearing identity
  statements live in `kensaiapp.md` § "What this is about" and `system/michi.md`, which it points at.
  Authored at instance setup and reconciled by `kensaiapp-michi`; setup never writes it.
- `system/satellites.md` — `[user]`, **host-only** — the roster of the instances that bind `<CORE>`
  to this one, with each one's path and kind, and § *Names a release must not carry*: the names no
  shipped file may carry beyond the satellites' own — a platform, the host's own name, a retired
  product or instance — and § *Projects a release ships*: the example projects a release carries
  whole, which the same check scans for those names. They are kept here because this file never ships, and
  `core/tools/check_vendor_neutrality.py` reads them, with every satellite's name, from here. Not a per-instance `[create]` item: an instance with no
  satellites has no roster, and a satellite never has one (it has no satellites of its own), so its
  absence is not drift. The rule it answers to — why placement is free and therefore has to be
  recorded — is `setup/shared_core_instance.md`, which owns it.
- `about/` — `[user]`, **host-only** — files this host stores and releases but **another instance
  manages**: documents that describe kensaiapp, written by a satellite's project and handed over to
  this host. Each one is handed over byte for byte, version line included, and is **never edited
  here**; a defect found in one is reported back to the instance that manages it, which hands over a
  new version. A release cut from this host ships the folder at the same path, unchanged, so the
  managing instance can check its own copy against the stored one with a plain `diff`. **One file
  is the exception: `about/README.md` is the public repository's README**, and the release places it
  at its own root as `README.md`, unchanged, with none left under `about/`. It is stored here, not at
  this host's root, because the root `README.md` is this host's own and is not handed over. Neither
  existing home fits: `core/docs/` would make these files core's own machinery, and root `docs/` is
  the workbench, which a release does not carry. Which instance manages which file is that instance's
  own record — its placement record names each handover by file, version, path and commit — not this
  host's. Not a per-instance `[create]` item: a satellite never has one, and a host nothing has been
  handed to has none, so its absence is not drift.
- `skills/` — `[create]` — the **grouped** skills root: `skills/<group>/.claude/skills/<name>/`, where
  `<group>` is one folder holding the skills that are read together, and `<name>/` beneath it is an
  ordinary skill directory identical in shape to a flat one under `.claude/skills/<name>/`. The two
  layouts coexist and name the same kind of thing at two depths — the flat root is what the harness
  indexes first, and a group is where a skill lives once it has moved out of it. This host's flat root holds no skill of its own. Every one of its skills is grouped, and the flat root holds only links into the `skills/pm/`, `skills/principal-pm/` and `skills/scrum-master/` groups (§ *Native `.claude/` layer*). No satellite is linked to this flat root. A consumer gets its own links to the three journey seats' agents and skills in their groups, and a producer gets none of those (`setup/shared_core_instance.md`). A host that has
  created no group has no `skills/` at all, and that is not drift: `core/tools/link_satellite.py`
  states the same posture for a satellite — *"A host with no root `skills/` — one that has created no
  group — is not drift"*. Resolved by `core/tools/skill_path.py`, which takes a skill's name and answers with
  its directory under either layout; scoped by `core/tools/written_forward.py`'s `SCOPED_ROOTS`
  alongside `.claude/skills/`; and ignored, per group, by `.gitignore`'s
  `skills/*/.claude/skills/*/evals/workspace/`. Mirrored into a producer satellite as a tree. A consumer gets no
  root `skills/`. Each skill in the `skills/pm/`, `skills/principal-pm/` and `skills/scrum-master/`
  groups is linked into its `.claude/skills/`, and its launchers look every other group up under the
  host root (`<CORE>/..`) and grant it (`core/launchers/skill/launcher.sh` § A GROUPED SKILL'S GROUP
  IS GRANTED; `setup/shared_core_instance.md`).
- `docs/proposals/` — `[user]` — one of **two** homes an ad-hoc plan can have; this one is for a plan
  with no project journey to hold it. One folder per proposal, `docs/proposals/<slug>/`, holding
  `ad_hoc_plan.md` and its reasoning (`rationale.md` / `research.md`); the ad-hoc flow filed its
  `code-integrity-report.md` beside them, keyed by the plan's `plan-id:` frontmatter. Sealed
  proposals are `git mv`d whole to `docs/proposals/archive/<slug>/` (park-don't-strike, same move as a
  journey `trail/`). Written by `agent-invoke` deliverables. **A proposal need not be a plan**
  (the owner's call, 2026-10-10): research or an idea for a satellite to take up lives here too, as
  `docs/proposals/<slug>/research.md` with no `ad_hoc_plan.md`, because this is where the satellites
  look. One of the instance's two root-level `docs/` subfolders —
  distinct from the *product's* `<product>/docs/` (§3) and from `core/docs/`.
  **The other home is a project's journey — the 宿場 Shukuba station whose work the plan describes,
  inline.** Not the 根回し Nemawashi seed, and not a file beside either: the owner's call of
  2026-08-31, which overturns the 2026-08-21 ruling that put it in the seed. **A plan and a station
  have the same lifetime and a plan and a seed do not** — a plan is the task decomposition of one leg,
  a station is created when that leg opens and moves to `shukuba/trail/` when it closes, so the plan
  retires with the work it describes and sits permanently beside the reached-when it was built
  against. A seed outlives every station on it, so a seed-homed plan is overwritten once per leg and
  the plan actually built from survives only as a diff. The station already holds the rest of one
  leg's detail; the seed holds the idea, the rulings and the route.
  `core/templates/journey_nemawashi_template.md:21` — "There is no separate plan folder — the
  checklist *is* the plan, living with the idea" — is not the counter-argument it was read as in
  2026-08-21: at `:19-21` it answers where the list of **legs** lives, not where one leg's task list
  does. Both prior records stand as records and are annotated, not rewritten.
  A plan goes here, under `docs/proposals/`, when it has no station to live in. "Archived" differs
  by home: a `docs/proposals/` plan is archived by the `git mv` above; a journey-homed plan retires
  with its station through `shukuba-retire`, run by the **Scrum Master**, which also ticks the seed's
  item. **Nothing runs a plan from either home now.** `ad-hoc-flow` — the launcher and workflow that
  did, over the `ad-hoc-implementation` skill — retired on 2026-09-18, the owner's call; the last
  commit holding all three is `a01eb180`
- `docs/reviews/` — `[user]` — one folder per outside review of this instance,
  `docs/reviews/<YYYY-MM-DD>_<reviewer>-<slug>/`, holding `report.md` (what was asked and what came
  back, including the correction history) and `conclusions.md` (the owner's calls — accepted,
  declined, and what became a seed). Optional and occasional: an instance that has never been
  reviewed has no folder, so its absence is not drift. Distinct from a **ratification verdict**,
  which judges one skill version against its own evidence and is owned by the managing project's
  `docs/` (`kaizen/ratification.md`); a review here judges the instance from outside and answers to
  nothing but the record. First folder: `2026-08-03_perplexity-outside-review/`.

- `docs/findings/` — `[user]` — one file per run that found something wrong with **kensaiapp itself**
  rather than with a product: `docs/findings/<YYYY-MM-DD>_<slug>.md`, each finding naming the piece of
  machinery it is about and what is wrong with it. **Any layer counts** — a skill, a prompt, a
  template, a loader, a doctrine file, a hook, a launcher, a workflow, a tool under `core/tools/` — and
  so does the **absence** of one, where work a run had to do by hand belongs to a tool that does not
  exist. A defect in something the run **executed** counts as much as one in a file it read. Enumerated
  rather than left to "machinery" alone because a run reads the list as the bound on what it may file,
  and a narrower list silently drops what it found (the owner's call, 2026-09-12, on a run that had a
  tool's wrong output in hand and filed it as a parenthetical). Root, because no project owns those
  files. A resolved finding sits one level down, at `docs/findings/resolved/<YYYY-MM-DD>_<slug>.md`,
  under the name it was filed with. **Who writes it, that a satellite writes to its own and never to
  the host, that the host's reading of it is by hand, that a file here is never the repair, and when
  and how a finding moves to `resolved/` are `governance/found_while_walking.md` § *Where a surfaced
  defect is written down*'s** — this row owns the path and what an entry names, and no more.
- `docs/seeds-from-idea/` — `[create]` on demand — an idea cut's brief when the seeds it produced land in
  the instance seedbed, or when the cut was left to decide the owner: `<YYYY-MM-DD>_<slug>_brief.md`, and
  its `_report.md` beside it.
  A cut whose owning project is named keeps its brief in that project's `docs/seeds-from-idea/`
  instead (§2).

### Native `.claude/` layer — the instance's own project-scoped Claude Code config

Project-scoped configuration (**not** `~/.claude`) — harmless per the design principle above: it is the
project's *own* `.claude/`, never the user's global config.

- `.claude/settings.json` — `[create]` — committed project config: the hooks wiring, and nothing else. The wiring includes the developer
  prompt read guard, `core/tools/kensai/entrypoints/prompt_read_guard.py`, run behind
  `core/tools/locked_python.sh` as a `PreToolUse` hook on `Read|Grep|Bash`.
  Permissions and the `worktree` setting are the machine owner's own, and go in
  `.claude/settings.local.json` — the owner's call, 2026-10-08. Drift-reported (see `setup_scope.md`).
  Setup never overwrites it. A satellite's is the exception: `core/tools/link_satellite.py` writes it
  from the host's and rewrites it whenever it differs.
- `.claude/settings.local.json` — `[special]` — host-local machine overrides, **gitignored, never
  committed**; setup auto-fills the external-product directory grant (per-file behavior in `setup_scope.md`).
- `.claude/agents/pm.md` · `.claude/agents/principal-pm.md` · `.claude/agents/scrum-master.md` — `[user]` — tracked relative links, one to each of those three seats' agent files in `skills/pm/`, `skills/principal-pm/` and `skills/scrum-master/`. Through them, a Claude Code session started at the host root with no directory added can start those three agents. A launched run does not read them from the folder it runs in. It takes its agents from its pin, where each link resolves to the same group file. A session asked for a journey move one of those three seats owns runs it through that seat's agent without first asking the user whether to, and then tells the user which seat ran it and what the run did (§ *Agents*, below).
- `.claude/skills/<name>` — `[user]` — tracked relative links, one for each skill in `skills/pm/`, `skills/principal-pm/` and `skills/scrum-master/` and for no other skill, each pointing at `skills/<group>/.claude/skills/<name>/`. Through them, a Claude Code session started at the host root with no directory added reaches those three seats' skills. Each skill still lives in its group, and a link is not a second copy of it. A pinned run is served a linked skill only when that skill's group is granted to it, so the links widen no launched run's reach. A session asked for a journey move one of those three seats owns runs the seat's skill through that seat's agent without first asking the user whether to, and then tells the user which seat ran it and what the run did (§ *Agents*, below).
- `.claude/hooks/permission_mode_reminder.py` — `[create]` — UserPromptSubmit hook, vendored stdlib-only:
  advisory when a prompt mentions a bypass-mode flag.
- `.claude/hooks/resolve_core.py` — `[create]` — SessionStart/SubagentStart hook, vendored stdlib-only:
  resolves `<CORE>` from `.env` (`CORE=`, default `core/`) and injects the resolved path into session
  context; also exports `CORE` for subsequent Bash via `$CLAUDE_ENV_FILE`, and wires `core.hooksPath` to
  `<resolved-core>/githooks` when unset (guarded — see the git-native hooks layer below).
- `.claude/hooks/development-bash-approve.py` — `[create]` — PreToolUse/Bash hook, vendored stdlib-only:
  auto-approves a Bash call only when every command head is in a conservative safe set (unknown or
  dangerous ones defer to the normal prompt; `deny` rules still override), so a long unattended run
  completes without mid-run prompts and without bypass mode.
- `.claude/hooks/written_forward_guard.py` — `[create]` — PreToolUse/`Edit|Write` hook, vendored
  stdlib-only: refuses a write that would put a written-forward violation on disk, importing the
  checker (`written_forward.py`, below) through the resolved core.
- `.claude/hooks/_task_map.py` — `[create]` — **not a hook**: the compatibility import through
  which the two Claude salience hooks resolve the instance's `<CORE>` and reach
  `<CORE>/tools/task_context.py`. No `main()`, never named in `settings.json`; the leading underscore
  says so. It owns no parser or context text.
- `.claude/hooks/task_map_salience.py` — `[create]` — SessionStart/SubagentStart hook, vendored
  stdlib-only: injects **every route in the task→doctrine map**, derived from the table at run time,
  so a session knows a doctrine governs its task before it acts. It carried a hand-picked eight of
  the map's routes until 2026-09-02; that list is what kept `found_while_walking.md` unsurfaced.
  Carries a `KENSAIAPP_TASK_MAP` sentinel. The parser and rendered block come from
  `<CORE>/tools/task_context.py`, shared with Codex. Fail-open.
- `.claude/hooks/manifest_salience.py` — `[create]` — SessionStart/SubagentStart hook, vendored
  stdlib-only: injects **this file's own section index**, computed at run time, so a run can reach the
  section governing where its output belongs instead of reading 900 lines. Carries a
  `KENSAIAPP_STRUCTURE_MAP` sentinel. Fail-open.
- `.claude/hooks/standing_rules_salience.py` — `[create]` — SessionStart/SubagentStart hook, vendored
  stdlib-only: injects the routes `task_map.md` marks `unprompted` as **standing rules** rather than
  as routes — the class whose trigger a session fails to notice rather than aims at, which a routing
  index cannot deliver because consulting it is the step that never happens. Names each rule and its
  doctrine; never restates one. It then carries § The rules of `governance/talking_to_the_owner.md`
  whole, read from that file each time, under a `KENSAIAPP_OWNER_REPLY` sentinel. Carries a
  `KENSAIAPP_STANDING_RULES` sentinel. The rendered block
  comes from `<CORE>/tools/task_context.py`, shared with Codex. Fail-open.
- `.claude/hooks/brief_anchor_guard.py` — `[create]` — PreToolUse/`Agent` hook, vendored stdlib-only:
  refuses a subagent spawn whose brief cites text that is not at the lines it names, names no model
  tier for `delegate` (the one agent whose tier is chosen per run — no agent file carries a `model:` line), or names a tool that agent was not granted. Denies before the run
  starts; asserts nothing it cannot prove; fail-open.
- `.claude/hooks/subagent_stop_notify.py` — `[create]` — SubagentStop hook, vendored stdlib-only:
  posts a finished subagent's own closing message through `$KENSAIAPP_NOTIFIER`, so a delegated run
  reaching its end no longer depends on the spawning session remembering to relay it. Matched to one
  agent type (`delegate`) in `settings.json` and again in the file, on a measured volume estimate —
  every agent type is ~20 spawns a day in this instance where `delegate` is ~6. Writes nothing to
  stdout and always exits 0 on every path: `SubagentStop`'s exit code 2 *prevents the subagent from
  stopping*, so fail-open here means fail-open harder than a guard's. No host-global notifier
  default, because every satellite runs this file from the host.
- `.claude/hooks/context_cap.py` — `[create]` — PostToolUse/`Bash` hook, vendored stdlib-only: once
  a run's current context is over `$KENSAIAPP_CONTEXT_CAP`, tells it to finish the task in progress,
  make the pause commit and end, so a chain can relaunch a fresh developer after that task. When the
  run carries `KENSAIAPP_PHASE_LEDGER` it also adds one cap-fired line to that ledger, in the format
  `core/tools/kensai/domain/phase_ledger.py` owns, so the phase prompt program can hand the run its
  `pause` prompt. Silent
  when the variable is unset or not a positive integer, which is every session but the chain's
  implementation step. Reads the gauge through the telemetry gateway (`telemetry_gateway.py`) in the
  resolved core, never a path beside itself. Where the Python running it cannot import the telemetry
  package, it runs itself once more under `~/.kensaiapp/venv/bin/python`, where that interpreter
  exists. Where neither can, and the cap is set, it prints one line on stdout saying the cap
  needs the telemetry package and this run is not capped. Every other failure stays silent.
  Fail-open, exit 0 on every path, because every satellite runs this file from the host.
- `.claude/hooks/read_first_guard.py` — `[create]` — PreToolUse hook on every tool, vendored stdlib-only:
  refuses an agent run's calls until the run has read the files its agent file tells it to read
  first. `Read`, `Grep` and `Glob` are never refused. Every other call the run makes is refused, from
  the first one on, while any of those files has not been named by a `Read` call in the same session.
  A `Grep` or `Glob` that touches a file does not count as reading it. The refusal names each file
  still unread. A call with no agent, or whose agent has no agent file, is never refused. Fail-open:
  on any error the hook prints nothing and leaves the call alone.

> **Hooks are stdlib-only, and they run on the pinned Python through uv.** Each vendored hook command
> runs its script through the runner `core/tools/locked_python.sh`, with project-relative
> `${CLAUDE_PROJECT_DIR}` paths —
> `"${CLAUDE_PROJECT_DIR}/core/tools/locked_python.sh" "${CLAUDE_PROJECT_DIR}/.claude/hooks/<name>.py"`
> — never through `python3` and never through a hardcoded interpreter path. So no hook runs on the
> machine's `python3`: each runs on the Python that `.python-version` at the instance root names. A
> satellite's `.claude/settings.json` is the one exception to that form.
> `core/tools/link_satellite.py` writes each of its commands with the host's absolute `core/` and
> `.claude/hooks/` paths in place of `${CLAUDE_PROJECT_DIR}/core/` and
> `${CLAUDE_PROJECT_DIR}/.claude/hooks/`, because a satellite holds no hook scripts and no `core/` of
> its own. A satellite's hooks therefore run on the host's pinned Python. A hook added from now on has
> its module where the Python packet's `layout.md` § *Where a new file goes* puts a new hook's, and
> its command names that path in the same form.
>
> **Init vs Audit for this layer.** **Audit** enumerates these paths and gap-reports a missing/dangling
> layer today. **Init auto-creation** of the `.claude/` layer (stamping `settings.json`, vendoring the
> hook scripts) awaits vendored hook sources + a settings template — a follow-up increment.

#### Agents — fork-invocable subagents (`skills/<name>/.claude/agents/`)

`[create]` — vendored role/pipeline subagents; create if missing, never overwritten (a user may customize
one). Each is a thin **plumbing** file: front-matter (`name` / `description` / `tools`) plus a load-chain
that points the fork at its operating contract. On vendoring the chain is **repointed off the host global**:
core paths go through `<CORE>` (resolved at session start by the `resolve_core.py` hook from `.env` — same
indirection the flow-* skills use, so a moved/renamed core root only changes one line in `.env`), and
overlay paths are app-level under `system/`:
- `<CORE>/roles/loaders/<role>_global.md` — global posture
- `system/loaders/<role>.md` (via `AGENTS.md`'s Loader map) — instance overlay + on-invocation context read
- `<CORE>/roles/CROSS_ROLE.md` + `system/CROSS_ROLE.md` — cross-role contract (core + overlay)

**Drift-checks:** per the instance-wide `<CORE>`-indirection + harmless principles above — a literal
`core/…` path or any `~/.claude/…` path in a vendored agent is a defect.

**Adding the agent for a *role* is not a standalone act** — the file is one step of a closure that
includes the posture pair, the overlay, and four registration surfaces this file is only one of.
`adding_a_role.md` owns that order, and owns how the plumbing body is derived (stamped from
`templates/role-templates/agent_template.md`, not authored and not copied from a sibling).

Nineteen agents — each in the group of its own name except `delegate`, all fork-invocable:
- `skills/cpo/.claude/agents/cpo.md`
- `skills/cto/.claude/agents/cto.md`
- `skills/cdo/.claude/agents/cdo.md`
- `skills/architect/.claude/agents/architect.md`
- `skills/tech-lead/.claude/agents/tech-lead.md`
- `skills/developer/.claude/agents/developer.md`
- `skills/senior-engineer/.claude/agents/senior-engineer.md`
- `skills/content-manager/.claude/agents/content-manager.md`
- `skills/content-editor/.claude/agents/content-editor.md`
- `skills/product-owner/.claude/agents/product-owner.md`
- `skills/pm/.claude/agents/pm.md`
- `skills/principal-pm/.claude/agents/principal-pm.md`
- `skills/principal-architect/.claude/agents/principal-architect.md`
- `skills/scrum-master/.claude/agents/scrum-master.md`
- `skills/qa/.claude/agents/qa.md`
- `skills/kensaiapp-auditor/.claude/agents/kensaiapp-auditor.md` — pipeline auditor, no loader chain (task-driven; launched by the chain's audit step — `core/launchers/change/launcher.sh` → `core/tools/chain_development.py`)
- `skills/kaizen-fix-author/.claude/agents/kaizen-fix-author.md` — kaizen fix author, no loader chain (task-driven; spawned by `launch-fix-author.sh`)
- `skills/kaizen-fixer/.claude/agents/kaizen-fixer.md` — kaizen fixer, no loader chain (task-driven; spawned at step 5 to apply an approved fix packet)
- `skills/interactive/.claude/agents/delegate.md` — the owner's one-off delegated work, no loader chain and no pinned model (the spawner resolves the tier per run). Its load-chain has a single step, `<CORE>/roles/delegate_contract.md` — the one agent whose body is not a loader stack, because it holds no posture to load (`authoring_layers.md` § The carriers)

Two of those groups hold an agent and nothing else: `skills/kaizen-fix-author/` and `skills/kaizen-fixer/`. `delegate` is held by `skills/interactive/`, beside `agent-invoke`, the skill that spawns it, so the one grant an interactive session already takes reaches both. Grouped, so a session has an agent after `--add-dir` / `/add-dir` on its group, `skills/<name>/`. A Claude Code session started at the host root with no directory added also has `pm`, `principal-pm` and `scrum-master`, through the links in the host's `.claude/agents/`. A session asked for a journey move starts the agent of the seat that owns it, `pm`, `principal-pm` or `scrum-master`, and runs the move through it without first asking the user whether to. When the move ends, the session tells the user which seat ran it and what the run did. A journey move is one that `<CORE>/docs/michi_agari.md` § *How we work — walking a project's journey* or § *Who owns each step — and where the seeds come from* gives one of those three seats, except authoring the FDR, which writes a definition document rather than moving the journey. Where a move ends in the owner's own answer, that answer stays the owner's. The session puts the question to the owner, and neither the session nor the seat's agent answers it in the owner's place (§ *A skill that acts unattended gates to its seat* in `authoring_layers.md`, the skill that ends in an owner pick). A pinned Claude run carries all nineteen in its `--agents`, whatever group it is granted. When an instance holds its own `.claude/agents/<name>.md`, a launched run takes it in place of the group file of the same name. The host's `.claude/agents/` holds no agent of its own. It holds those three links into the groups, and a tracked `.gitkeep` keeps it in every clone. No satellite links to it, because each satellite's `.claude/agents/` is its own.

#### Skills — vendored skill definitions (`skills/<group>/.claude/skills/`)

`[create]` — vendored; create if missing, never overwritten (a user may customize one). Each skill is a
folder holding `SKILL.md` plus optional support subfolders (`references/`, `evals/`,
`agents/`, `scripts/`, `assets/`) — the audit checks the skill folder + `SKILL.md`, not the support-file
inventory. A skill that declares an unattended launch also holds a `launcher.md` at its root: the agent,
the argument shape, the fixed prompt and, optionally, the completion
message's reporter and what it reads, all of which `<CORE>/launchers/skill/launcher.sh` reads to start it (§ *Owner-run launcher folder*). The file is the launch's, not the skill's method — adding one changes
no `SKILL.md`. `skills/pm/.claude/skills/tobiishi-open/launcher.md` is the first. A skill a chain launches — all but `companion-self-answer` — also holds `intelligence/<provider>.md`: the model and effort its work runs at, one file per vendor. A skill outside the chains may hold one too; which may, and what reads it, is `<CORE>/doctrine/governance/skill_intelligence.md` § *Scope*. `evidence/` is the versioned record of how the skill behaves, and the host holds none: it is kept in the producer satellite
(`<CORE>/doctrine/engineering/skill_evidence.md`). **Drift-checks:** per the instance-wide `<CORE>`-indirection + harmless principles above — a
core-referencing skill points into core **only** via `<CORE>`; a literal `core/…` or `~/.claude/…` path
is a defect.

The flow family — the change pipeline (10):
- `skills/product-owner/.claude/skills/development-specs/` · `skills/architect/.claude/skills/development-design/` · `skills/tech-lead/.claude/skills/development-plan/` · `skills/content-editor/.claude/skills/development-content/` · `skills/developer/.claude/skills/development-implementation/` · `skills/senior-engineer/.claude/skills/development-code-integrity/` · `skills/pm/.claude/skills/tobiishi-seal/` — the seven producer stages. `development-content` is the Content Editor's step, run between plan and implementation only when the design's `Publishes text:` line reads `yes`, and it writes `change_text.md`. `development-plan` is the Tech Lead's step, run between design and content only when the design's `Needs a plan:` line reads `yes`, and it writes `tl_instruction.md`. When the change chain starts it as its plan step, the run reads `development-plan` and `ad-hoc-plan` from a copy the agent runner fetched from the journey server, not from `skills/tech-lead/` (§ Shared-tools layer, the `<CORE>/tools/agent_run.py` entry). All seven are grouped, each under its seat, so a session reaches one only after `--add-dir` / `/add-dir` on `skills/product-owner/`, `skills/architect/`, `skills/tech-lead/`, `skills/content-editor/`, `skills/developer/`, `skills/senior-engineer/` or `skills/pm/`, except `tobiishi-seal`, which a Claude Code session started at the host root also reaches with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher. A session asked to seal a change unit runs `tobiishi-seal` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.
- `skills/pm/.claude/skills/tobiishi-open/` — the FDR-optional front door: places the `change_request.md`. **Gated to PM posture**, and the only member of this family that is — with a station open it derives the change from that station's reached-when and commits with no owner in the room, which is what earns the gate (§ *A skill that acts unattended gates to its seat* in `authoring_layers.md`). With no station it opens nothing and asks nothing — it reads the project's journey state, names the one next move that state determines, and returns. That is **routing, not refusal**: a project with no route yet is handed one named next action inside itself rather than being turned away, which is what the menu of candidate changes standing here until 2026-09-06 was protecting, and what a menu was the wrong shape for. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher. A session asked to open a change unit runs `tobiishi-open` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.
- `skills/kensaiapp-auditor/.claude/skills/development-audit/` — per-stage fresh-eyes audit (writes `flow_findings/<step>.md`, one file per audited step). Grouped under the agent the chain runs it as — the owner's call, 2026-10-03 — so a session reaches it only after `--add-dir` / `/add-dir` on `skills/kensaiapp-auditor/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher
- `skills/qa/.claude/skills/red-behaviour/` — QA's step, run between the spec and the design wherever the project card reads `behave` and the spec reads `changing`, and passed with no launch everywhere else. It writes one change's behaviour scenarios from its spec into the product's `.behave`: scenarios for what the change adds or changes, which must fail on the code before the change, and for existing behaviour it touches and keeps, each reaching the product through the way in the product's NFDR records. It commits them as the change's red once the chain's red verdict accepts them, then commits QA's record, `qa_record.md`, in the change folder. Thin over its own `prompts/thin.md`, which sorts each behaviour, and `prompts/rich.md`, which owns the scenario rules, the way-in reading and the verdict's answers. **Gated to QA posture.** Declares an unattended launch in `launcher.md`, taking `<project> <key>`, with its `intelligence/` beside it, which the skill launcher reads (`<CORE>/doctrine/governance/skill_intelligence.md` § *Scope*). Grouped, so a session reaches it only after `--add-dir` / `/add-dir` on `skills/qa/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher.

The security review (1) — the chain's `security` step, listed beside the flow family rather than in its count:
- `skills/senior-engineer/.claude/skills/development-security/` — reviews a change's branch after its code-integrity step: it runs the dependency audit the product's NFDR names, repairs advisories and code holes within the owner's rules, excepts an advisory the product does not reach, and reports the rest for the PM in `security-report.md`. Thin over its own `prompts/rich.md`. **Gated to Senior Engineer posture.** Declares an unattended launch in `launcher.md`, taking `<project> <key>`, with its `intelligence/` beside it, which the skill launcher reads (`<CORE>/doctrine/governance/skill_intelligence.md` § *Scope*); the chain runs it as its `security` step, after `code-integrity`. Grouped, so a session reaches it only after `--add-dir` / `/add-dir` on `skills/senior-engineer/`

The spec's blind reader (1) — the chain's `spec-review` step, listed beside the flow family rather than in its count:
- `skills/product-owner/.claude/skills/change-blind-review/` — one change's `change_spec.md` read blind, by a fresh run that did not write it, against the change's `change_request.md`, its `deferred_decisions.md` when it holds one, and the product's records in `docs/` and `docs/adr/`. Thin over its own `prompts/rich.md`. Its `scripts/review.py`, tested beside it, owns validity. It finds the change folder, open or under `trail/`, and refuses a checkout on `main` or on no branch, a folder missing either document, and a document git has not committed as it stands. It lists what the run reads, prints the review's head with the spec's digest from `<CORE>/tools/seed_route.py`, and checks the written review. The skill writes one file, `spec-review.md`, in the change folder, with a `**Findings:**` line counting what it raised, and commits it on the branch checked out there. It edits nothing it reads, halts no change and writes no `halt_report.md`. **Gated to Product Owner posture.** Declares an unattended launch in `launcher.md`, taking `<project> <key>`, with its `intelligence/` beside it, which the skill launcher reads (`<CORE>/doctrine/governance/skill_intelligence.md` § *Scope*). The chain runs it as its `spec-review` step, after `specs`, only while `<CORE>/tools/seed_route.py` reads the spec as owing its review, and its `spec-fold` step then runs `development-specs`'s fold run on what the review found. By hand, it runs in a fresh `product-owner:` session or a new `product-owner` subagent. Grouped, so a session reaches it only after `--add-dir` / `/add-dir` on `skills/product-owner/`.

The repair of a red `main` (1) — not a step of the chain's tables; a Senior Engineer runs it on `main` itself, and the chain launches it once per walk when QA's step finds `main` red on a product with an NFDR:
- `skills/senior-engineer/.claude/skills/dependency-repair/` — repairs a product's `main` gone red by itself: on a branch off `main` it runs the dependency audit the NFDR names, answers every advisory by `<CORE>/prompts/senior_engineer_repair_dependencies.md`, writes `system/projects/<project>/docs/dependency-repair/<key>_report.md`, and merges with no suite run of its own. **Gated to Senior Engineer posture.** Declares an unattended launch in `launcher.md`, taking `<project>`, with its `intelligence/` beside it (Haiku on Claude, `gpt-6-luna` on Codex, both medium — the owner's call, 2026-10-24); the chain launches it, once per walk, when QA's verdict finds `main` red (`qa-main-red`, `core/tools/chain_development.py`), and halts the change or asks QA's verdict again by its report. Grouped, so a session reaches it only after `--add-dir` / `/add-dir` on `skills/senior-engineer/`

Shared by every producer skill, in `<CORE>` rather than in a skills root (Read on demand):
- `<CORE>/doctrine/governance/commit_via_builder.md` — the producer-commit-through-the-builder recipe, beside `commit_format.md`. The audit checks the file itself, since the citing skills break without it.

  (The `--no-ff` merge format that `merge-format.md` carried until it retired on 2026-07-08 is in `core/tools/kensai/domain/commit_builder/message_format.py` — the merge/seal callers now build their merge directly through the builder (`core/tools/kensai/entrypoints/commit_builder/commit_builder.py merge`), so there is no shared merge prose file.)

The journey ops — folder-based journey maintenance (6), grouped by destination:
- `skills/scrum-master/.claude/skills/shukuba-retire/` — close a **reached** 宿場 Shukuba station: move it into its sibling `trail/`, tick the item it was opened from on the active Nemawashi seed, and report whether any item is still unchecked. It asks nothing about what comes next — the next station is `shukuba-open`'s, and the idea's retire is `nemawashi-retire`'s, which this skill names as owed once no checklist item remains. **Gated to Scrum Master posture.** Project-level only — the instance's **router** station (§1) is a different kind and is moved to its `trail/` by hand. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/scrum-master/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher. A session asked to close a reached station runs `shukuba-retire` through the `scrum-master` agent without first asking the user whether to, and then tells the user that the Scrum Master ran it and what the run did.
- `skills/scrum-master/.claude/skills/nemawashi-retire/` — retire a **walked** 根回し Nemawashi seed: move it whole into its sibling `trail/`, restoring nothing, and remove its line from the Principal PM's `## Picked seeds`, in one commit. Mechanical — no report and no judgment; it names `nemawashi-refine` as owed to the Principal PM, and the pick after it. Refuses a seed with an open item or no checklist, one not at the seedbed root, and a seed with a station or change unit still open. **Gated to Scrum Master posture** — the owner's call, 2026-09-24. Project-level only — an instance seed is moved to `trail/` by hand. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/scrum-master/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh nemawashi-retire <project>` is granted that group by the launcher. A session asked to retire a walked seed runs `nemawashi-retire` through the `scrum-master` agent without first asking the user whether to, and then tells the user that the Scrum Master ran it and what the run did.
- `skills/pm/.claude/skills/shukuba-park/` — park an **unreached** station: move it into its sibling `parked/` and leave the seed's checklist item unticked. It asks nothing — the idea's un-pick is `nemawashi-unpick`'s. A station it finds already reached it closes through `shukuba-retire` instead of parking — the one way the PM reaches the close. **Gated to PM posture** — the owner's call, 2026-10-03: a station set down unreached frees the slot the PM's traverse fills. Project-level only — a router station has no `parked/` (§1). Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`. A session asked to park a station runs `shukuba-park` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.
- `skills/principal-pm/.claude/skills/nemawashi-drop/` — drop a **killed** 根回し Nemawashi idea: move it into its sibling `drop/`, restoring nothing. **Principal PM only**, because it decides whether the program walks an idea at all. Takes the active idea from the root and — the one origin no other journey skill accepts — a candidate from `unpicked/` ruled out before it was ever picked, which never had a checklist to have walked. Dropping the active idea also removes its line from the Principal PM's `## Picked seeds`. One procedure at both levels. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/principal-pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a project seed launches through `<CORE>/launchers/skill/launcher.sh nemawashi-drop <project> <slug> "<reason>"` from its `launcher.md`, and an instance seed is dropped from a `principal-pm:` session, which reaches the skill by adding the group or through that link. A session asked to drop a seed runs `nemawashi-drop` through the `principal-pm` agent without first asking the user whether to, and then tells the user that the Principal PM ran it and what the run did.
- `skills/pm/.claude/skills/nemawashi-unpick/` — un-pick an **unfinished** idea: the inverse of a pick, so it moves the seed itself, root → `unpicked/`, leaving the root **empty** — no candidate moves — checklist intact, which is what "no longer active" means — and removes the seed's line from the Principal PM's `## Picked seeds`. **Gated to PM posture.** Declares an unattended launch in `launcher.md`, taking `<project> <reason>`; the reason is the commit body. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`. Project-level only — the instance seedbed has a pick too (§1), but it is made and undone there by hand. A session asked to un-pick a seed runs `nemawashi-unpick` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.

- `skills/pm/.claude/skills/tobiishi-drop/` — drop an **unsealed** 飛び石 Tobiishi change unit: move its folder whole into `journey/tobiishi/drop/`, mark the project's PM context dropped when it names the unit, commit that on `main` with the caller's reason as the body, then close the change's worktrees. **Every branch is kept, unmerged** — a drop merges nothing, which is where it departs from the seal. Refuses a blank reason, a sealed or already dropped unit, and a worktree holding uncommitted work. Touches no station, no seed and no seal. **Gated to PM posture**, because whether a unit is dropped is the PM's judgment: `shukuba-refine` makes it and runs this skill as one of its moves — the owner's call, 2026-09-19. Declares an unattended launch in `launcher.md`, taking `<project> <key> <reason>`. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher. A session asked to drop a change unit runs `tobiishi-drop` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.

  (All six are interactive rather than pipeline steps. Five move a station or a seed. `tobiishi-drop` is a Tobiishi's — a finished Tobiishi is sealed by `tobiishi-seal` and one that will not be finished is dropped by `tobiishi-drop`, never retired or unpicked. `nemawashi-unpick` halts outside the **PM**, because setting an idea down frees the slot the PM's traverse fills — the owner's call, 2026-09-17 — and so does `shukuba-park`, for a station set down unreached — the owner's call, 2026-10-03 — and `tobiishi-drop`, because the PM decides a drop inside `shukuba-refine` — the owner's call, 2026-09-19. `shukuba-retire` and `nemawashi-retire` halt outside the **Scrum Master** — save that the PM's `shukuba-park`, finding the station it was asked to set down already reached, closes it through `shukuba-retire` itself, the owner's call, 2026-10-03 — the second the owner's call, 2026-09-24, because it is a mechanical move — and `nemawashi-drop` halts outside the **Principal PM**, because it decides whether the program walks an idea at all — the owner's call, 2026-09-12. They no longer form pairs, and `nemawashi-drop` is why: it has no station counterpart, because a station set down is parked and taken up again where an idea can simply be dead. The four that do pair split by destination — `trail/` for what ripened into work, `unpicked/`/`parked/` for what is waiting — and `drop/` holds what is dead — a seed `nemawashi-drop` kills, or an unsealed change unit `tobiishi-drop` sets down. Historically: the retire pair replaced the single `journey-retire`, which carried the archive move for both parts and deliberately stopped there; the navigation each part owes after the move was documented in the journey READMEs but performed by no skill. The unpick pair covers the third destination: `trail/` is the record of things that *ripened*, so a station or idea being set down mid-walk needs `unpicked/`, and the operation must not tick or mark anything done.)

Shared by every skill that moves a journey item, in `<CORE>` beside `michi_agari.md` (Read on demand):
- `<CORE>/docs/journey_move.md` — the journey-move mechanic and its bookkeeping commit: the two levels, the **seedbed's `unpicked/` is the candidate pool** invariant (holds any number of candidates at any time, whether or not an idea is active) and **the pick and the un-pick** — the two single-file moves a nemawashi skill performs — **the Principal PM's picked seeds** (the line a pick adds and an un-pick, a drop of the active idea or a retire of a project seed removes), target resolution, park-don't-strike, move-whole and the one correction a move may make, the destination stub, the builder call (`--role`, `--staged` both halves, no `--skill`, the directional's `progress:`/`aside:` reading), the stat check, and don't-bloat. Single source for every skill that moves a journey item — the six above and others that make a move among their steps; each points at it rather than carrying a copy, and the file keeps no roster of them.

The seedbed's producers (2) — where the six above *move* a journey item, these *write* new ones.
Their shared run mechanics are `<CORE>/prompts/principal_pm_cut_seeds_run.md`. They differ in their input:
- `skills/principal-pm/.claude/skills/seeds-from-idea/` — the **idea** cutter: one idea in — something said in passing, a note, a seed someone else wrote — and 根回し Nemawashi seeds out, each landing in the owning project's `unpicked/` pool (or the instance seedbed) with its own station checklist and its trace back to the idea. Thin over its own `prompts/rich.md`, which extends `<CORE>/prompts/principal_pm_cut_seeds.md`. The one of the two whose input is itself a journey artifact, which earns it two moves the other has no use for: picking or un-picking that idea-seed, and leaving its retire — made by hand at instance level — to wait on the cut being approved. It writes seeds and never a station — opening one is a later move, made from the seed's own checklist item. **Gated to Principal PM posture, and grouped under that seat beside its sibling** — the owner's call, 2026-10-24, reversing the 2026-09-18 move to `skills/interactive/`: `nemawashi-refine` calls it inside its own run, and one group reaches both. So a session reaches it after `--add-dir` / `/add-dir` on `skills/principal-pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`. It has **no launcher of any kind** — the owner's call, 2026-10-24, superseding the 2026-09-18 plan to move it onto `<CORE>/launchers/skill/launcher.sh`: it runs in an owner's session, or inside `nemawashi-refine`'s own unattended run, which invokes it as a skill. A session asked to cut seeds from an idea runs `seeds-from-idea` through the `principal-pm` agent without first asking the user whether to, and then tells the user that the Principal PM ran it and what the run did. The brief the skill drafts still goes to the owner to confirm (§ *Agents*).
- `skills/principal-pm/.claude/skills/seeds-from-product-docs/` — the same seat's **document** cutter: a product's settled `docs/fdr.md`, `docs/adr/` and `docs/nfdr.md` in, with its `docs/SDD.md` where it has one, seeds out, landing in the owning project's `unpicked/` pool. Thin over `<CORE>/../skills/principal-pm/.claude/skills/seeds-from-product-docs/prompts/rich.md`. What it adds over its sibling is resolving *which* product to cut — the project from the invocation, the product path from that project's `project.md`, which may sit outside the instance — and a settled-input check before the lens is applied. It yields four kinds of seed, and the **upstream** kind owes a second write the sibling has no equivalent of: the item raised on the owing document's own `*_open_issues.md` companion, by hand, which the seed then tracks until it is folded in. Like its sibling it writes seeds and never a station, and it picks nothing it produced. Declares an unattended launch in `launcher.md`, taking `<project>`. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/principal-pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher. A session asked to cut seeds from a product's documents runs `seeds-from-product-docs` through the `principal-pm` agent without first asking the user whether to, and then tells the user that the Principal PM ran it and what the run did.

Shared by every cutter, in `<CORE>` beside the two cut prompts (Read on demand):
- `<CORE>/prompts/principal_pm_cut_seeds_run.md` — the run shape a cut has whatever its input is: where the run works, where a seed lands and under what name (a project's `unpicked/` pool or the instance seedbed, never a seedbed root), the `Cut from ` trace-back line every seed opens its `## Source` with, what a run may move in a seedbed and what it may not, the builder commit (`--skill`/`--prompt`, one commit per scope, the originator derived from the actor), and the shape of a clean close and of a stop. Single source for the cutters; each points at it and adds only its own posture gate, its method prompt, and any move its particular input earns.

The seed's picker (1) — where the producers above stock the pool, this one elects from it. The **PM**'s,
gated to that seat:
- `skills/pm/.claude/skills/seed-pick/` — one seed lifted from `unpicked/` into an empty seedbed root. The
  judgment is `prompts/thin.md`, inside the skill folder, and chooses only; `scripts/pick.py` (tested in
  `tests/`) owns validity — it refuses an active seed, an open station or change unit, an empty pool, a
  dirty tree, a record naming other than one seed, a seed outside `unpicked/` or fully walked, and a
  stated condition — then makes the move, and appends the pick to `## Picked seeds` in the instance's
  `system/contexts/CONTEXT_PPM.md` when that file and section exist (append only; the move that takes
  the seed off its root removes the line — `<CORE>/docs/journey_move.md` § *The Principal
  PM's picked seeds*). The model's record is the commit body. Declares an unattended launch in `launcher.md`.
  Project-level only. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`, and a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the
  launcher.
  A session asked to pick a seed runs `seed-pick` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.

The seed's splitter and its blind reader (2) — where the producers above write seeds and the six before them move one,
this one settles the **route inside** a seed already picked. The **PM**'s, and gated to that seat as
`tobiishi-open` is:
- `skills/pm/.claude/skills/stations-from-seed/` — the picked seed's `## Stations — dynamic checklist` re-cut into
  the 1 to N 宿場 Shukuba stations that will be walked, in place, in the seed itself. Thin over
  `<CORE>/../skills/pm/.claude/skills/stations-from-seed/prompts/rich.md`. It stops on an empty seedbed root and on a seed being walked, never
  touches an already-ticked item, and writes no station file and no `change_request.md` — the blind
  review, opening a station and opening a change unit are the moves that follow it, and all three stay
  the PM's own. It marks the route cut with a `**Route:**` line under the section's heading, written by
  `<CORE>/tools/seed_route.py mark` with the route's digest, and says `review folded` on it once it has
  folded a blind review.
  Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher.
  A session asked to cut the picked seed's route into stations runs `stations-from-seed` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.
- `skills/pm/.claude/skills/stations-blind-review/` — that route read blind, by a fresh run that did not
  cut it, against every ruling the seed records. Thin over its own `prompts/rich.md`. It writes one
  review to the project's `docs/` (§ 2 Per-project), with a `**Findings:**` line counting what it
  raised, and edits no journey file; the PM fixes its findings in the route before the first station
  opens, through `stations-from-seed`.
  Grouped the same way.
  A session asked to review a seed's route blind runs `stations-blind-review` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.

The station's opener (1) — where the splitter settles the route, this one opens its next leg. The
**PM**'s, gated to that seat:
- `skills/pm/.claude/skills/shukuba-open/` — the next unticked item on the active seed's route opened as the one
  station at `journey/shukuba/`'s root. No prompt: the judgment is
  `<CORE>/templates/journey-templates/shukuba_template.md`'s comment block, which the run writes the
  station from; `scripts/open.py` (tested in `tests/`) owns validity — it refuses no active seed, an
  open station or change unit, a seed with no route or nothing on it unticked, an item with no slug, a
  dirty tree, and a station whose `*Item` line or three parts are not the template's — then lands it
  under today's date. A parked station of the same seed for that item is taken up again instead, moved
  whole. Declares an unattended launch in `launcher.md`. Project-level only. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher.
  A session asked to open a station runs `shukuba-open` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.

The route's refiners (2) — where the splitter settles a route before it is walked, these re-read it:
the PM's after a unit lands, the Principal PM's after a seed is retired. Each is gated to its seat:
- `skills/pm/.claude/skills/shukuba-refine/` — reads what a sealed or halted unit, or an ad-hoc merge, left and what moved upstream, and acts on
  the project's route. Thin over `<CORE>/../skills/pm/.claude/skills/shukuba-refine/prompts/rich.md`. It parks, un-picks and drops a
  halted unit through their own skills, names a reached station's close as owed to the Scrum Master, raises companion items on upstream documents rather than editing them, and
  always leaves `<unit-key>_report.md` and `<unit-key>_recommendations.md` in the unit's seed
  folder. It never drops, closes or writes a seed. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by `<CORE>/launchers/skill/launcher.sh` is
  granted that group by the launcher, which is also how that run reaches `nemawashi-unpick` and
  `tobiishi-drop`.
  A session asked to refine a project's route runs `shukuba-refine` through the `pm` agent without first asking the user whether to, and then tells the user that the PM ran it and what the run did.
- `skills/principal-pm/.claude/skills/nemawashi-refine/` — the Principal PM's answer to a retired seed,
  run after `nemawashi-retire`: every recommendation the seed's `shukuba-refine` runs left in
  `trail/<seed>/` is processed — a companion item, a docs cut, carried by a candidate, a drop, a seed
  cut from an idea, a route across projects, or ignored with its reason — and every candidate in `unpicked/` is
  kept, modified or dropped. It drops through `nemawashi-drop`, cuts work no product document should
  state through `seeds-from-idea`, and writes companion items rather than editing documents. It never
  runs `product-fdr` or `seeds-from-product-docs`, picks, retires, or writes under `trail/` or `drop/`;
  its `## Next moves` names the companion sweep (`product-docs` or `prd-and-finish-line`, as the project
  card's `**Definition:**` line names), `seeds-from-product-docs` — even with candidates left in
  `unpicked/` — `seed-pick` and `stations-from-seed`. Thin over its own `prompts/rich.md`, its report's shape
  `templates/report.md`, both inside the skill folder. Always leaves
  `system/projects/<project>/docs/nemawashi-refine/<seed>_report.md`, opening with `## Next moves`. The
  owner's call, 2026-09-25. Project-level only. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/principal-pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`; a run started by
  `<CORE>/launchers/skill/launcher.sh nemawashi-refine <project> [<seed>]` is granted that group by the
  launcher.
  A session asked to answer a retired seed runs `nemawashi-refine` through the `principal-pm` agent without first asking the user whether to, and then tells the user that the Principal PM ran it and what the run did.

The skill-* authoring cluster (4) — three grouped under `skills/interactive/`, so a session reaches them only after `--add-dir` / `/add-dir` on `skills/interactive/`, and the eval runner under `skills/experimental/` — the owner's call, 2026-10-17 — so a run `launch-skill-evals` starts is not granted the session-only skills beside the other three:
- `skills/interactive/.claude/skills/skill-creator/` — skill authoring
- `skills/interactive/.claude/skills/skill-evals-creator/` · `skill-evals-trigger/` — eval authoring + trigger-eval authoring
- `skills/experimental/.claude/skills/skill-evals/` — eval runner. `skill-creator`'s `depends-on:` names it, so a grant of `skill-creator` reaches `skills/experimental/` too

The definition family — the upstream chain, thin skill over fat prompt (9). **All nine are
grouped**, so a session reaches one only after `--add-dir` / `/add-dir` on that group; a run started
by `<CORE>/launchers/skill/launcher.sh` is granted the group by the launcher. Seven sit under the seat
that authors their document. Two members sit outside that sentence: **`project-stamp` and
`project-setup` are grouped apart**, under `skills/interactive-product/`, because neither gates to a
posture (`project-stamp`'s § *Posture*: "no `<role>:` prefix, no loader, no posture"; `project-setup`
runs with the owner answering), so there is no seat whose group either would sit in:
- `skills/cpo/.claude/skills/product-prd/` — the PRD (CPO)
- `skills/cto/.claude/skills/product-srs/` — the SRS (CTO)
- `skills/cdo/.claude/skills/product-uxd/` · `product-design/` — the UXD and the design language (CDO)
- `skills/content-manager/.claude/skills/product-content/` — the verbal language, `CONTENT.md` (Content Manager): voice and
  tone, grammar and mechanics, terminology, the message patterns for the error / empty / loading /
  partial / recovered states, the accessibility bar for text, and localization. `DESIGN.md`'s peer
  and the only member of this family whose seat is delivery-tier. The one member with **no machine
  gate** — its sibling lints `DESIGN.md` against an external format, and nothing publishes a schema
  or a lint for a content standard, so its bar is carried entirely in the wording of
  `skills/content-manager/.claude/skills/product-content/prompts/rich.md` § The checkability bar.
- `skills/cto/.claude/skills/product-sdd/` — the SDD, station 5 of the definition sequence (CTO).
  One CTO run drafts the whole document; the CPO's and the CDO's calls reach it as companion items
  carrying their `Seat:`, folded in on the skill's next round. Grouped like the rest, so a session
  reaches it only after `--add-dir` / `/add-dir` on `skills/cto/`; a run started by
  `<CORE>/launchers/skill/launcher.sh product-sdd <project>` is granted that group by the launcher,
  reading the skill's own `launcher.md` (`**Agent:** cto`, `**Reporter:** sdd-document`).
- `<member>/stack.json` — the stack manifest: which files are that skill's substance.
  **The audit checks the file itself** — the `ratify` and `cold-read` launchers resolve what to judge
  and what to read blind from it, so a member missing one drops out of both silently. Carried by
  `development-implementation`, `kensaiapp-writing-bar`, `product-architecture`, `product-card`, `product-content`,
  `product-design`, `product-fdr`, `product-prd`, `product-sdd`, `product-srs` and `product-uxd` — eleven, counted
  2026-11-28 with `for d in .claude/skills/*/ skills/*/.claude/skills/*/; do [ -f "$d/stack.json" ] &&
  basename "$d"; done`, which scans both roots — a member's own directory sits under either, and
  `product-fdr` prints twice, once through its link in `.claude/skills/`.
  The five this line used to name were the definition family alone, and the enumeration had not
  moved since.
- `skills/cpo/.claude/skills/project-finish-line/` — the project's finish line declaration (CPO). **Gated to
  CPO posture**, so it is grouped beside `product-prd`: a session reaches it only after `--add-dir` /
  `/add-dir` on `skills/cpo/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that
  group by the launcher
- `skills/interactive-product/.claude/skills/project-stamp/` — the per-project folder tree (§2), over `scripts/stamp_project.py`.
  Grouped under `skills/interactive-product/` — the owner's call, 2026-09-18 — so a session reaches it
  only after `--add-dir` / `/add-dir` on that group; `core/tools/spawn_satellite.py` resolves it
  through `core/tools/skill_path.py` and runs its script by path, which needs no grant
- `skills/interactive-product/.claude/skills/project-setup/` — the front door: one plain-language interview with the
  owner, then `project-stamp`'s script, the PRD's and the finish line's companions written as round 0 by
  `scripts/write_companion.py` and committed, and the walk the chosen definition names started —
  `core/launchers/product-docs/` under `full`, `core/launchers/prd-and-finish-line/` under
  `prd-and-finish-line`, none under `none`. Interactive
  and posture-free; carries a README, its script and its tests. Grouped beside `project-stamp`, which
  it calls, so a session reaches it only after `--add-dir` / `/add-dir` on that group

The companion loop — answering the open-issues file a definition run parks (2):
- `skills/interactive/.claude/skills/companion-answer/` — walks a `*_open_issues.md` companion **with the owner present**,
  one item per turn: it puts each unanswered item to them in plain language, writes their words into
  that item's slot, commits, and names the launcher that re-runs the producing skill. It fills slots and
  never writes the document; the fold is the producing skill's. Posture-neutral, and useless unattended
  by design. It knows no list of producing skills, documents or companion paths — every fact comes off
  the companion's own header — which is why it serves this family and the definition family above
  without naming either. Grouped under `skills/interactive/` — the owner's call, 2026-09-18: the
  session that reaches for it is one the owner is in, which is the only session it can serve. So a
  session reaches it only after `--add-dir` / `/add-dir` on `skills/interactive/`. Its sibling below
  is grouped apart, under `skills/companion/`, because its session is the unattended one
- `skills/companion/.claude/skills/companion-self-answer/` — the same walk **with the run in the owner's seat**: same
  finding, same slots, same commit, same stop at naming the launcher. What differs is who decides, and
  the deciding is not in the skill — it is `skills/companion/.claude/skills/companion-self-answer/prompts/rich.md`, the fat half of
  a thin-skill-over-fat-prompt pair. It reaches further than its sibling in one direction only: it may
  raise a change on the companion it is answering, and open or update another document's, on its own
  judgment with nobody to ask. Run from `core/launchers/companion-self-answer/`, whose seat is resolved
  per run from the companion rather than pinned. Grouped under `skills/companion/` — the owner's call,
  2026-10-03: it has no one seat to be grouped under, since it answers in whichever seat owns the
  document — so a session reaches it only after `--add-dir` / `/add-dir` on that group; its launcher
  grants it through the pin, `--grant-skill` on the Claude path

The instance + kaizen family (7):
- `skills/interactive-product/.claude/skills/kensaiapp-michi/` — declares an instance's identity and its 道 Michi.
  Grouped under `skills/interactive-product/` — the owner's call, 2026-09-18 — so a session reaches it
  only after `--add-dir` / `/add-dir` on that group
- `skills/content-manager/.claude/skills/kensaiapp-writing-bar/` — settles the instance's **writing bar**, the bar every document authored here is held to (Content Manager posture): `system/doctrine/writing_bar.md`, with an open-issues companion whose absence is the done signal and a permanent trail under `system/doctrine/trail/writing_bar/`. **The bar is always the run's output** — core holds none to fall back on, so every instance states its own (§ Instance-shared doctrine). Thin over `<CORE>/../skills/content-manager/.claude/skills/kensaiapp-writing-bar/prompts/rich.md` and the `writing-bar-templates/` shapes. Step 3 of `setting_up_an_instance.md`; instance-level, so its own commits take `Michi:`. Grouped, so a session reaches it only after `--add-dir` / `/add-dir` on `skills/content-manager/`; it declares an unattended launch in `launcher.md`, and a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher
- `skills/cdo/.claude/skills/experience-visual/` — authors the instance's **visual** experience layer (CDO posture): `system/experience/visual_restrictions.md` and `visual_direction.md`, each with an open-issues companion whose absence is that document's done signal. **Creates** `visual_voice_contract.md` on a first run, from `experience-templates/visual_voice_contract_template.md`, and records a row there for every entry of the fence it writes — marking the ones that reach the verbal medium; `visual_direction.md`'s values carry no slug and no reach and get no row (`setting_up_an_instance.md` § The three rules, rule 2). Thin over `<CORE>/../skills/cdo/.claude/skills/experience-visual/prompts/rich.md` and the `experience-templates/` shapes. Step 4a of `setting_up_an_instance.md`; instance-level, so its own commits take `Michi:`. Grouped, so a session reaches it only after `--add-dir` / `/add-dir` on `skills/cdo/`; it declares an unattended launch in `launcher.md`, and a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher
- `skills/content-manager/.claude/skills/experience-voice/` — authors the instance's **verbal** experience layer (Content Manager posture): `system/experience/voice_restrictions.md` and `voice_direction.md`, each with an open-issues companion whose absence is that document's done signal. Reads the entries `experience-visual` marked in `visual_voice_contract.md` and records its own rows there. Thin over `<CORE>/../skills/content-manager/.claude/skills/experience-voice/prompts/rich.md` and the `experience-templates/` shapes. Step 4b of `setting_up_an_instance.md`; instance-level, so its own commits take `Michi:`. Grouped, so a session reaches it only after `--add-dir` / `/add-dir` on `skills/content-manager/`; it declares an unattended launch in `launcher.md`, and a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher
- `skills/experimental/.claude/skills/kaizen-audit/` — the blind auditor fan-out over a produced
  artifact. Grouped under `skills/experimental/` — the owner's call, 2026-10-17, moving it out of
  `skills/interactive/` so an audit run is not granted the session-only skills there — so a session reaches
  it only after `--add-dir` / `/add-dir` on that group; a run started by `<CORE>/tools/launch-audit.sh`
  is granted the group by the launcher, which reads it off the resolved path
- `skills/interactive/.claude/skills/agent-invoke/` — runs an owner's ad-hoc delegated work as a configured background subagent. Grouped under `skills/interactive/`, beside the `delegate` agent it spawns, so a session reaches it only after `--add-dir` / `/add-dir` on that group, and that one grant gives it the agent too
- `skills/interactive/.claude/skills/session-close/` — closes a working session by sweeping what it
  produced onto durable surfaces, so the next session picks it up cold: four gated sweeps in order —
  uncommitted work, the journey's position, findings the session surfaced but must not act on, and
  durable session-craft. It **routes rather than acts**, each sweep naming the skill or file that owns
  the move. Grouped under `skills/interactive/`, so a session reaches it only after `--add-dir` / `/add-dir` on that group. Listed here from 2026-09-18 — it carried
  no manifest entry from its own grouping commit `e8a1a985`, found by the disk-vs-manifest sweep a
  cold read of the seat-group branch ran

The engineering-practice family (7):
- `skills/tech-lead/.claude/skills/ad-hoc-plan/` — the plan half of the ad-hoc pair: a hand-opened
  飛び石 Tobiishi planned end to end in one pass — a stub `change_spec.md`, a stub `change_design.md`
  and a full `tl_instruction.md` planned by
  `skills/tech-lead/.claude/skills/development-plan/prompts/plan.md`, the body `development-plan`
  follows too, with a report beside them — so the chain can
  carry it from the content step, or from implementation when the change publishes no text, onward.
  It plans a product in this repository or in its own. **Gated to Tech Lead posture**, and grouped
  under its seat beside its pipeline sibling `development-plan` — the owner's call, 2026-10-17,
  moving it out of `skills/interactive/`, where the call of 2026-09-18 had put it. So a session
  reaches it only after `--add-dir` / `/add-dir` on `skills/tech-lead/`; a run started by
  `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher
- `skills/developer/.claude/skills/test-driven-development/` · `source-driven-development/` · `debugging-and-error-recovery/`
- `skills/developer/.claude/skills/refactor-for-clarity/` · `refactor-for-reuse/` · `refactor-for-optimize/`
- The six above are grouped under the Developer's seat, so a session reaches one only after `--add-dir` / `/add-dir` on `skills/developer/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher
The verification helper (1):
- `skills/developer/.claude/skills/verify-before-claim/` — grouped under the Developer's seat with the six above, whose loader and two refactor skills are its only callers — the owner's call, 2026-10-03

The foundation family — the three decision records, written once per product, after the SDD where the card's `Definition:` is `full` (2):
- `skills/principal-pm/.claude/skills/product-fdr/` — the FDR (`docs/fdr.md`): the **Principal PM**'s thin orchestrator
  over `skills/principal-pm/.claude/skills/product-fdr/prompts/rich.md`, gated to that seat's posture, reading the template
  pair in `product-templates/` and run through `core/launchers/skill/launcher.sh` from its own
  `launcher.md`, which grants it its group. Grouped, so a session reaches it after `--add-dir` / `/add-dir` on `skills/principal-pm/`, and a Claude Code session started at the host root reaches it with no directory added, through its link in the host's `.claude/skills/`. Carries `stack.json` and
  `evals/`, so it is cold-readable
- `skills/principal-architect/.claude/skills/product-architecture/` — the Principal Architect's two records: the append-only decision log (`docs/adr/`) and the constraint set (`docs/nfdr.md`). Grouped, so a session reaches it only after `--add-dir` / `/add-dir` on `skills/principal-architect/`; a run started by `<CORE>/launchers/skill/launcher.sh` is granted that group by the launcher

After the foundation — the step that makes the product buildable (1):
- `skills/interactive-product/.claude/skills/product-card/` — the project card's derived fields (`Languages:`,
  `Language roots:`, `Test command:`, `Behave:`, `Unit-tier command:`) and the product's `README.md`. The
  README and every field but `Unit-tier command:` are derived from whichever definition and
  foundation documents the product has, and `Unit-tier command:` from the testing packs and skeleton
  frames of the languages the card declares. It is the **Principal PM**'s thin orchestrator over
  `skills/interactive-product/.claude/skills/product-card/prompts/rich.md`, gated to that seat's posture. Carries `stack.json`,
  so it is cold-readable, and no template — the card's shape is `project_template.md`'s and a
  product's README has none. It runs after the foundation records land and **before**
  `core/tools/kensai/entrypoints/product-skeleton/launcher.sh`, which reads the card it writes. It is the only
  member of this family that writes into two repositories in one run, because the card is the
  instance's and the README is the product's. Grouped under `skills/interactive-product/` — the
  owner's call, 2026-09-18 — so a session reaches it only after `--add-dir` / `/add-dir` on that
  group; a run started by `core/launchers/product-card/launcher.sh` is granted that group by the
  launcher, which reads it off the resolved path

#### Workflows — saved Workflow scripts (`.claude/workflows/`)

- `.claude/workflows/run-skill-evals.js` — `[create]` — the eval-runner script the `skill-evals` skill
  launches by name (`meta.name: 'run-skill-evals'`); allow-listed via `Workflow(run-skill-evals)`.
- `.claude/workflows/eval-fix.js` — `[create]` — the eval-fix loop.

#### Rules — path-scoped session rules (`.claude/rules/`)

`[create]` — vendored project rules: markdown files with optional `paths:` frontmatter, loaded by Claude
Code's memory system (unscoped rules at launch; path-scoped rules on-demand when a matching file is opened).
Create if missing, never overwritten (a user may add their own). **No rule ships today**, so the audit
checks the folder only — the directory exists as the place a rule lands, not as a carrier of one. When a
rule is added, enumerate it here in the same change.

> `core-change-blast-radius.md` was enumerated here until 2026-07-25. It was deleted in `c9703bb`
> (2026-07-09) as defective — "a memory-driven prose checklist of dependents to hand-sync… it relied on
> recall, grew a bullet each time it failed, and omitted the generator" — but this entry outlived it, so
> the manifest kept asserting a file that setup would stamp and the audit would check. That gap is the
> reason a later document cited the rule in good faith as still governing.

> **Drift-checks — rules are exempt from the `<CORE>`-indirection literal check.** Unlike the vendored
> plumbing above, a rule is behavioral prose and is **not** in the `<CORE>`-substitution set (§1 design
> principle lists skills / prompts / loaders / contexts / `CROSS_ROLE` / agents — not rules); its `paths:` frontmatter
> is matched literally by Claude Code. So rules **reference `core/…` paths literally** and a literal `core/…`
> in a rule is **not** a defect. The harmless principle still holds: no host-global `~/.claude/…` path.

### Shared-tools layer — vendored executables under `core/tools/`

`[create]` — the standalone executables a kensaiapp **element** (a role, a skill, a hook, the pipeline, a
workflow, the harness) *calls* to do a cross-cutting job it would otherwise hand-implement — or that the
machine runs on the system's behalf with no caller at all — reached by every caller through the
already-resolved `<CORE>`; create if missing, never overwritten. This is the
`tools` project's home (`system/projects/tools/`); it **succeeds the retired `scripts` project — there is
no `core/scripts/`.** Audit enumerates these paths; Init auto-creation follows the same later-increment
posture as the `.claude/` layer.

**What belongs here is decided by lifetime, not by how many instances use it.** Almost everything below
is *invoked and exits* — it runs inside a caller's lifetime and is handed its subject by argument. A
program that must be alive when nothing is calling it, up before a run starts and still up after it
ends, has no caller to be invoked by, so the machine starts it instead. Its **code** still belongs
here — written, tested and audited like the rest — because what makes it a singleton is its launchd
plist, not its source: it names no port and no data directory, both are handed in, so a test binds
neither. The plist, and the bytes it writes, are machine state rather than instance files (§5).

Do not read that criterion as *"would two copies conflict"*. A tool that collides with its own second
copy has hardcoded what it should have been given; that is a defect to fix by injection, never a reason
to move it out of this layer.

- `core/tools/kensai/entrypoints/commit_builder/commit_builder.py` — `[create]` — the one commit-message builder: assembles a commit's
  trailers in canonical order and hands the git op to `core/tools/kensai/domain/commit_builder/`,
  which runs it on the `Git` port for `commit`, `merge` and `advance`, so no caller re-implements the format. Before a
  feature-branch commit lands, it also refuses marker movement against local `main`, while allowing
  a marker-preserving rename, a new artifact at `1.0.0`, and a new file at another version whose
  bytes equal a file at a source declared with `--copied-from`. Landing bumps remain the merge
  path's.
- `core/tools/kensai/entrypoints/commit_builder/__init__.py` — `[create]` — the package of the commit builder's command: its docstring holds the reasons the command is shaped as it is, and it carries the package's one version marker. It imports and re-exports nothing.
- `core/tools/kensai/entrypoints/commit_builder/arg_parser.py` — `[create]` — builds the command-line parser the builder reads every operation's options with, and declares every subcommand except `commit`.
- `core/tools/kensai/entrypoints/commit_builder/arg_parser_commit.py` — `[create]` — declares the `commit` subcommand's options.
- `core/tools/kensai/entrypoints/commit_builder/arg_parser_attribution.py` — `[create]` — declares the attribution options that the `commit`, `merge` and `advance` subcommands share.
- `core/tools/kensai/entrypoints/commit_builder/commit_builder_commit.py` — `[create]` — runs the `commit` operation's command steps, from the body to the report.
- `core/tools/kensai/entrypoints/commit_builder/effort_levels.py` — `[create]` — names the reasoning-effort levels the builder admits, which `commit_format.md`'s Shape line names too.
- `core/tools/kensai/entrypoints/commit_builder/body_file.py` — `[create]` — handles the file `--body-file` names, from its read to its removal.
- `core/tools/kensai/entrypoints/commit_builder/program_path.py` — `[create]` — the one place that says where a core holds the builder's runner and program: `builder_command` and `builder_program`. Every Python caller that runs the builder asks it.
- `core/tools/verify_commit_msg.py` — `[create]` — the pure, stdlib-only trailer checker (home-of-record
  here): presence-checks the required trailer keys (commit → `Role:`, `Surface:`; `--no-ff` merge →
  `Merge-Authorized:`, `Surface:`) and exits non-zero naming any missing key. Its consumer is the
  git-native `commit-msg` hook (below).
- `core/tools/written_forward.py` — `[create]` — the pure, stdlib-only written-forward checker
  (home-of-record here): holds the phrase set and the scope, and takes the repo it scans by
  argument rather than deriving one from its own location, so the checker reads whichever repo git
  is committing in when a satellite routes `core.hooksPath` here. Two consumers: the `pre-commit`
  hook (below) and the `.claude/hooks/` `PreToolUse` guard (above).
- `core/tools/testing/check_test_isolation.py` — `[create]` — the stdlib-only test-isolation checker
  (home-of-record here): reads the test files a commit carries, in any language, and refuses the
  commit when one names the machine it runs on. In a repository that holds `core/tools/testing/`,
  it also refuses a Python test under `core/`, `.claude/`, `skills/` or `system/` that patches the
  code it tests or builds a bare mock. Takes the repo it scans by argument, as `written_forward.py`
  does, so it reads whichever repo git is committing in. The rules it holds are
  `<CORE>/doctrine/engineering/testing_doctrine.md` § *A test reads nothing of the machine it runs
  on*, and the same file's § *Below end-to-end, a test's double is the language's checked library
  mock*, with its bullet *Reach a collaborator through a seam; never patch the subject*. Its
  consumer is the `pre-commit` hook (below).
- `core/tools/check_record_privacy.py` — `[create]` — the record-privacy checker (home-of-record here): reads the lines a commit adds to records, and refuses the commit when one names the home folder or the login name of the machine committing, or the repository's own `<owner>/<name>` address. Takes the repo it scans by argument, as `written_forward.py` does, so it reads whichever repo git is committing in. The rule it holds is `<CORE>/doctrine/governance/records_name_no_machine.md`. Its consumer is the `pre-commit` hook (below).
- `core/tools/acceptance_records.md` — `[create]` — the document of acceptance records (home-of-record
  here): where the records live, the five values one holds, the form it is written in, and what makes
  it cover a line a security report leaves for the PM, stay in force or lapse. A person writes a
  record and no run does. Two commands read records by this shape: the security evidence register,
  `core/tools/kensai/entrypoints/security_register.py`, and the judging command,
  `core/tools/kensai/entrypoints/judge_acceptance.py`.
- `core/tools/unmoved_modules.md` — `[create]` — the queue of unmoved modules: every Python and shell module under `core/tools/`, `core/launchers/` and `.claude/hooks/` that sits outside `core/tools/kensai/` and `core/tools/testing/`, each listed once under one of five parts, with each part's count and the total. It only shrinks, and no module joins it. The ways a module leaves it are stated once, in the queue's own opening rules. The `pre-commit` hook's fourth checker, `core/tools/kensai/entrypoints/check_unmoved_modules.py`, holds it to every commit `git commit` makes. The `pre-merge-commit` hook runs the same checker, beside the server-mark check, on the commit a one-step `git merge` makes (§ Git-native hooks, below). `core/tools/testing/test_unmoved_modules_queue.py` checks its structure under the test command.
- `core/tools/kensai/domain/server_marks.py` — `[create]` — the judgment behind the server-mark
  check, which refuses a file of the server below `core/tools/kensai/`. A file the index holds there
  is refused for any of these marks: it sits in a folder the server left; it bears the name of the
  server's journey port or adapter, or of the test of one, below `ports/` or `adapters/`; it shares
  its name with a file below `core/mcp/kensai_mcp/` or `core/mcp/tests/`, the two file names Python
  gives a package aside; or it is a Python file with a line that imports `kensai_mcp`. The module
  holds those folders and names. The server's file names are read from the index and from the last
  commit. The module reaches git only through the `Git` port handed to it. Both commit hooks,
  `pre-commit` and `pre-merge-commit`, and the tools suite run the check.
- `core/tools/kensai/entrypoints/check_server_marks.py` — `[create]` — the server-mark check as a
  command, `--staged --repo <repo>`. It refuses a file of the server below `core/tools/kensai/`,
  writing one line for each mark each such file carries and exiting 1, and it refuses when git cannot
  be read or started. `core/githooks/pre-commit`, `core/githooks/pre-merge-commit` (§ Git-native
  hooks, below) and the tools suite run it.
- `core/tools/kensai/domain/name_status.py` — `[create]` — reads the listing of `git diff --name-status -z` into records, one for each changed path: its status, its path and, for a rename or a copy, its new path. It answers `None` for a listing that ends inside a record, and asks nothing of git or the disk.
- `core/tools/kensai/domain/porcelain_entries.py` — `[create]` — judges which porcelain status records of a checkout a merge may not meet: `parse_entries`, `refusing_entries` and the `Entry` and `Cause` they answer in. It reaches nothing.
- `core/tools/kensai/domain/porcelain_code.py` — `[create]` — names what a porcelain status code says git holds uncommitted about a path.
- `core/tools/kensai/domain/template_metadata.py` — `[create]` — strips a core template's leading metadata comments from its body.
- `core/tools/kensai/domain/skeleton_unit_paths.py` — `[create]` — judges what a unit path in a product's SDD names, for the product-skeleton launcher's refusals.
- `core/tools/kensai/domain/commit_builder/__init__.py` — `[create]` — the package of the decisions the commit builder makes apart from its command: its docstring names that one responsibility and it carries the package's one `__version__`. It re-exports nothing.
- `core/tools/kensai/domain/commit_builder/role_tables.py` — `[create]` — states which identities may author a commit and which may authorize a merge: `AGENT_ROLE`, the actor -> `Role:` map, `MERGE_AUTHORIZER`, the narrower allowlist of who may authorize a merge to `main`, and `INTERACTIVE_MERGE_AUTHORIZERS`, the closed set an interactive merge may claim. The comment above each table, which says what it leaves out on purpose, sits above it.
- `core/tools/kensai/domain/commit_builder/message_format.py` — `[create]` — words the message of one commit, merge or advance: `build_message`, with the lookups that derive the `Role:` and `Merge-Authorized:` values from `role_tables.py` and refuse an actor or an authorizer no table admits. Callers still build a commit or a merge through `core/tools/kensai/entrypoints/commit_builder/commit_builder.py`. It imports only the standard library and `role_tables.py`.
- `core/tools/kensai/domain/commit_builder/body_file_text.py` — `[create]` — words what the builder says about a body file it could not use or remove.
- `core/tools/kensai/domain/commit_builder/moved_files.py` — `[create]` — decides which deleted path of a branch is which added path, moved.
- `core/tools/kensai/domain/commit_builder/own_paths_commit.py` — `[create]` — the judgment behind the `commit` op of `core/tools/kensai/entrypoints/commit_builder/commit_builder.py`, from the call's first staging to its commit. It decides whether a declaration covers a path and whether the staged-set guard refuses, with the guard's refusal text. It also decides whether `--only` cannot run, with that refusal's text. Without `--take-index` or `--only`, it makes the commit from a private index holding `HEAD`'s tree with each declared path set to what the shared index holds for it when that index is built, so a path the call did not declare stays out of the commit. When a call is refused, fails or is interrupted after its staging began, and makes no commit, it puts back each index entry the call's own `--rm` and `--add` changed, and writes nothing else. A call killed by any other signal puts nothing back, and may still land its commit, as `core/doctrine/governance/commit_format.md` states under "A call killed from outside puts nothing back". It reaches git only through the `Git` port handed to it.
- `core/tools/kensai/domain/commit_builder/refused_put_back_text.py` — `[create]` — words what a caller can do when git refuses to put back a failed `commit` call's own staging. The message it writes quotes git's refusal. Where it lists at least one path the call could not put back, it says whether those paths are known to still hold the call's staging, and gives two ways as whole shell commands, each value passed as one argument: one unstages the listed paths, and the other unstages them and runs the call again through the builder. What the message says in each case is stated in `core/doctrine/governance/commit_format.md`, under "A call that fails puts back its own staging". It imports only the standard library.
- `core/tools/kensai/domain/commit_builder/version_source.py` — `[create]` — answers what the three version resolvers ask of a source file: the version its frontmatter declares, and the last commit that touched a path, asked at `HEAD` or, where the root is a pin, in the host the pin records at the commit it records. It reaches the machine only through the ports it is handed: the disk, the git port, the pinned source and the skill folders.
- `core/tools/kensai/domain/commit_builder/skill_version.py` — `[create]` — turns a skill's name into the `Skill-Version:` trailer value, `<name>@<semver> <sha>`, or no value. Callers still build a commit through `core/tools/kensai/entrypoints/commit_builder/commit_builder.py`.
- `core/tools/kensai/domain/commit_builder/prompt_version.py` — `[create]` — turns a prompt's name, bare or `<skill>/<prompt>`, into the `Prompt-Version:` trailer value, `<name>@<semver> <sha>`, or no value.
- `core/tools/kensai/domain/commit_builder/workflow_version.py` — `[create]` — turns a saved workflow's name into the `Workflow-Version:` trailer value, `<name>@<semver> <sha>`, or no value. It reads the `// Version: x.y.z` comment, and never asks for a pin.
- `core/tools/kensai/domain/commit_builder/directional_line.py` — `[create]` — judges the shape of a `--directional` line: the one referent that has to resolve (`directional_referent`), and the refusal for a `Shukuba:` or `Finish-line:` line that puts a reading where its station or project belongs (`unnamed_referent_refusal`), with that refusal's text. It touches no tree. Callers still build a commit through `core/tools/kensai/entrypoints/commit_builder/commit_builder.py`.
- `core/tools/kensai/domain/commit_builder/directional_check.py` — `[create]` — decides whether a `--directional` line's referent refuses the commit: a `Finish-line:` project, a `Michi:` Way or a `Shukuba:` station that is not in the tree (`commit_directional_refusal`), with the refusal's text. It reaches the tree only through the `ReferentTree` port it is handed.
- `core/tools/kensai/domain/commit_builder/version_patterns.py` — `[create]` — states the line forms a version is written in: the frontmatter `version:`, the workflow `// Version:`, the Python `__version__` and the shell `# Version:`, each once, for the trailers and the marker code to read.
- `core/tools/kensai/domain/commit_builder/marker_location.py` — `[create]` — finds a text's live version marker in the five forms `versioning.md` names, and answers its form, its line and its version, or no marker.
- `core/tools/kensai/domain/commit_builder/marker_at_ref.py` — `[create]` — finds a file's marker as it stood at a commit, through the git port, and refuses a ref that names no commit with `UnknownRefError`.
- `core/tools/kensai/domain/commit_builder/kensaiapp_paths.py` — `[create]` — decides whether a path is one of kensaiapp's own artifacts: the work tree's top holds `kensaiapp.md` and the path sits under `core/`, `.claude/`, `skills/` or `system/`.
- `core/tools/kensai/domain/commit_builder/marker_report.py` — `[create]` — words what the `markers` operation prints: a path's marker, or the markers that moved since a ref.
- `core/tools/kensai/domain/commit_builder/version_note.py` — `[create]` — derives the note a shell bump writes after `# Version: x.y.z —`: the merge's description less what the vendor-neutrality check would report in that file.
- `core/tools/kensai/domain/commit_builder/marker_bump.py` — `[create]` — moves a file's marker one level up: `merge --bump`'s refusal before the merge, and its rewrite and staging after it.
- `core/tools/kensai/domain/commit_builder/branch_reads.py` — `[create]` — answers what a branch is measured against: the landing base, `main`, the merge base the branch left it at, the changes the branch made since, and the branch that is checked out, each asked of the `Git` port and each answering "no answer" where git gives none.
- `core/tools/kensai/domain/commit_builder/copy_check.py` — `[create]` — judges whether a file's bytes equal a file at a declared copy source: matched, no match, or a source that does not resolve. It asks the `Git` port for the source's blobs and compares the raw bytes, and it words the hint a refusal ends with.
- `core/tools/kensai/domain/commit_builder/copy_declaration.py` — `[create]` — keeps the copy sources a branch declares with `--copied-from`: it resolves each source to an absolute path and a commit, refuses one that cannot be declared, records the declaration in git's configuration and reads it back. It asks the `Git` port and the `ReferentTree` port.
- `core/tools/kensai/domain/commit_builder/marker_observer.py` — `[create]` — gives the branch marker guard its answers about the repository and its working tree: `GitMarkerObserver`, whose every method composes decisions of this package over the `Git` and `MarkerFiles` ports it is handed.
- `core/tools/kensai/domain/commit_builder/moved_file_renames.py` — `[create]` — lists a file the branch moved and grew as the rename git did not pair, by what its two paths hold, asking the observer for the texts.
- `core/tools/kensai/domain/commit_builder/branch_marker_guard.py` — `[create]` — decides whether the marker edits a branch made refuse its commit, and words the refusal: the landing commit owns version movement, and a rename that keeps its marker, a new artifact at `1.0.0`, a package submodule dropping its marker and a verified copy are let through. It asks everything of the observer it is handed.
- `core/tools/kensai/domain/commit_builder/branch_observer.py` — `[create]` — answers what a branch carries since it left a base, from committed git objects only: `GitBranchObserver`, whose `changes`, `added_line_numbers` and `branch_file_lines` ask the `Git` port it is handed and answer `None` where git gives none. A git program that did not start is not "no answer": the error goes through.
- `core/tools/kensai/domain/commit_builder/changelog_contract.py` — `[create]` — decides whether a merge into `main` is refused for its changelog: it refuses a merge that adds no entry under `## [Unreleased]` in a `CHANGELOG.md` and declares no `--user-invisible` reason, and a reason that is blank or holds a line break, with each refusal's text. It asks everything of the `GitBranchObserver` it is handed.
- `core/tools/kensai/domain/commit_builder/git_relay.py` — `[create]` — the git steps the builder runs for a commit, and the relay of what git printed: each step runs on the `Git` port, and its standard output and standard error are shown through the `Terminal` it is handed, in the order the runs were made.
- `core/tools/kensai/domain/commit_builder/commit_report.py` — `[create]` — says how a `commit` call ended through the `Terminal` it is handed: git's output as git wrote it, and why no commit was made with the exit status.
- `core/tools/kensai/domain/commit_builder/ref_reads.py` — `[create]` — what the merge and advance operations ask of git about refs, on the `Git` port, each answering "no answer" where git gives none.
- `core/tools/kensai/domain/commit_builder/merge_text.py` — `[create]` — the refusals and the conflict-resume hints of the `merge` and `advance` operations, word for word.
- `core/tools/kensai/domain/commit_builder/merge_op.py` — `[create]` — the git steps of the `merge` operation, with or without `--bump`, and the roll-back of a bump whose commit does not land.
- `core/tools/kensai/domain/commit_builder/advance_op.py` — `[create]` — the git steps of the `advance` operation: its refusals, the resume test, the nothing-to-take test, the message and the merge with its closing commit.
- `core/tools/tests/unit/test_git_committed_reads.py` — `[create]` — its tests of the two reads of committed objects on the `Git` port, over a checked `ProcessRunner`: the exact git call, the failures and the two decodings.
- `core/tools/tests/unit/test_branch_observer.py` — `[create]` — its tests of `GitBranchObserver` over a checked `Git` port: what it asks, what reads as `None`, and how it numbers lines.
- `core/tools/tests/unit/test_changelog_contract.py` — `[create]` — its tests of the changelog contract over a checked observer: when it asks nothing, what it refuses and the text of each refusal.
- `core/tools/tests/integration/test_adapters_git_committed_reads.py` — `[create]` — its tests of the two reads of committed objects on real git, in repositories it makes under a temporary folder.
- `core/tools/tests/unit/test_git_process.py` — `[create]` — its tests of `GitProcess`, the environment a git process is given, over a checked `ProcessRunner`.
- `core/tools/tests/unit/test_git_merging.py` — `[create]` — its tests of the five calls of the merging git port: the port read off its class and the adapter's argv.
- `core/tools/tests/unit/test_terminal.py` — `[create]` — its tests of the `Terminal` port and of its two adapters, over in-memory streams and a recording write.
- `core/tools/tests/unit/test_git_relay.py` — `[create]` — its tests of the git steps the builder runs for a commit, over checked `Git` and `Terminal` ports.
- `core/tools/tests/unit/test_ref_reads.py` — `[create]` — its tests of the ref reads of the merge and advance operations, each answering "no answer" where git raises.
- `core/tools/tests/unit/test_merge_text.py` — `[create]` — its tests of the refusal texts that need a git no repository gives.
- `core/tools/tests/integration/test_adapters_git_merging.py` — `[create]` — its tests of the five calls of the merging git port on real git, in repositories it makes under a temporary folder.
- `core/tools/tests/integration/test_commit_builder_no_answer.py` — `[create]` — its tests of the commit builder where git gives it no answer: what it prints, on which stream, and the exit status.
- `core/tools/tests/unit/test_commit_builder_arg_parser.py` — `[create]` — its tests of the builder's argument parser: the reasoning-effort levels each operation admits, and the defaults of the staging and hatch flags.
- `core/tools/tests/integration/test_commit_builder_effort_levels.py` — `[create]` — its tests that the reasoning-effort levels the builder admits are the ones `commit_format.md`'s Shape line names.
- `core/tools/tests/integration/test_deliver_change_default_builder.py` — `[create]` — its test that a delivery given no `--builder` lands its merges through the builder's program file.
- `core/tools/tests/integration/test_spawn_satellite_settings_local.py` — `[create]` — its tests of the satellite's own `settings.local.json`.
- `core/tools/tests/unit/test_commit_builder_program_path.py` — `[create]` — its tests of where `program_path` puts the runner and program under a core.
- `core/tools/tests/unit/test_porcelain_entries.py` — `[create]` — its tests of which porcelain records a merge may not meet.
- `core/tools/tests/unit/test_chain_development_repair.py` — `[create]` — its tests of how a walk launches the repair of a red that is `main`'s and reads its end.
- `core/tools/tests/unit/test_install_behave_starter_refusal_reason.py` — `[create]` — its tests of the reason read from a builder's captured output.
- `core/tools/tests/e2e/test_githooks_judged_commit.py` — `[create]` — its tests that the size guard judges the commit git is making.
- `core/tools/tests/e2e/test_tobiishi_seal_delivery_audit_cleanup.py` — `[create]` — its tests that the audit cleanup removes only the worktrees it was handed.
- `core/tools/tests/architecture/test_commit_builder_has_one_home.py` — `[create]` — its test that the builder's command has one home: no tracked file at the old path, none that names it, and each of `main`, `_main` and `build_arg_parser` defined once.
- `.claude/hooks/tests/unit/test_development_bash_approve_walk_dry_run.py` — `[create]` — its tests that the bash-approve hook allows the walk launcher's dry run and nothing else of it.
- `core/tools/kensai/ports/pinned_source.py` — `[create]` — the pinned-source port: `PinnedSources`, which answers where a pinned core was copied from, the host folder and the commit the pin records, or nothing when the core is in no pin.
- `core/tools/kensai/ports/skill_folders.py` — `[create]` — the skill-folders port: `SkillFolders`, which answers which one folder a skill's name names under a root, relative to it, or nothing.
- `core/tools/kensai/ports/git_merging.py` — `[create]` — the five calls the commit builder asks of git beyond the rest of the git port, in `MergingGit`, the base class `Git` subclasses: `merge`, `commit_staged`, `is_ancestor`, `short_id` and `one_line_log`.
- `core/tools/kensai/ports/terminal.py` — `[create]` — the terminal port: `Terminal`, which shows text on standard output and on standard error and adds no newline.
- `core/tools/kensai/ports/referent_tree.py` — `[create]` — the referent-tree port: `ReferentTree`, which answers whether a path is a file, whether it is a directory, what a directory lists, a file's text, and a path resolved.
- `core/tools/kensai/ports/marker_files.py` — `[create]` — the marker-files port: `MarkerFiles`, which reads a file's text with its newlines translated, writes it back keeping a link and a mode, and answers whether a path is a file or is there at all.
- `core/tools/kensai/ports/neutrality_check.py` — `[create]` — the neutrality-check port: `NeutralityCheck`, which answers whether a path is one the vendor-neutrality check scans, which projects a work tree holds, whether a text written into a path would be reported, and the text with its reported names removed.
- `core/tools/kensai/adapters/pinned_source.py` — `[create]` — the real pinned source: the one call to `pin.of_core`, mapped to the host folder and the recorded commit.
- `core/tools/kensai/adapters/skill_folders.py` — `[create]` — the real skill folders: the one call to `skill_path.resolve_skill_dir`, whose found folder it answers relative to the root.
- `core/tools/kensai/adapters/terminal.py` — `[create]` — the real terminals: `StandardStreams` writes to the two text streams it is handed, and `FileDescriptors` to the process's descriptors 1 and 2 through the write it is handed.
- `core/tools/kensai/adapters/referent_tree.py` — `[create]` — the real referent tree: it answers the `ReferentTree` port from the disk and decides nothing.
- `core/tools/kensai/adapters/marker_files.py` — `[create]` — the real marker files: it answers the `MarkerFiles` port from the disk and decides nothing.
- `core/tools/kensai/adapters/neutrality_check.py` — `[create]` — the real neutrality check: it answers the `NeutralityCheck` port from the rules of `core/tools/check_vendor_neutrality.py` and decides nothing.
- `core/tools/kensai/domain/size_guard.py` — `[create]` — the judgment behind the size guard: it
  judges the production files and test files a commit or a branch changes against their budgets, a
  production file against its language's file budget and a test file against its test file budget.
  Whether a file over its budget fails is one rule in
  `core/tools/kensai/domain/code_quality/budget.py`, which the `code-quality` step's judgment calls
  too. Both commit hooks, `pre-commit` and `pre-merge-commit`, run the check.
- `core/tools/kensai/domain/staged_change.py` — `[create]` — it reads what a commit or a branch
  changes from its base. For a commit, it reads the production files and test files whose content
  the commit changes from the last commit and that also differ from the base, each with its kind and
  its counted lines at the base and in the commit, which paths each side holds, and a file's text on
  either side when asked. For a branch, it reads the same between the merge base of `main` and the
  branch's tip, and refuses a repository with no `main` or a branch git cannot read. The size guard
  and the moved-tests check, which both commit hooks run, read a commit through it, and their
  `--branch` commands read a branch through it. It reaches git only through the `Git` port handed to
  it.
- `core/tools/kensai/entrypoints/check_size_guard.py` — `[create]` — the size guard as a command,
  `--staged --repo <repo>` or `--branch <name> --repo <repo>`, never both. With `--staged` it
  refuses a production file or a test file whose content the commit changes from the last commit,
  and which differs from the base, that ends the commit over its budget and no smaller than at the
  base: a production file's budget is its language's file budget, and a test file's is its test file
  budget. A file whose content the commit leaves as the last commit holds it is not judged, whatever
  earlier commits on the branch did to it. With `--branch` it judges what that branch's merge into
  `main` would be judged on: every file whose content differs between the branch's tip and its merge
  base with `main`, measured at each. It writes one line for each refused file, with its counted
  lines at the base and in the commit or at the tip and its budget, then once what those lines hold
  a person to, and exits 1. A file moved byte for byte with nothing left at its old path is not
  changed, and one moved and edited counts as created at its new path, with 0 lines at the base. The
  base is the merge base of `main` and the commit being made, a merge's other parent included. For a
  commit made on `main`, and in a repository with no `main`, the base is the last commit, so a merge
  landing on `main` is judged on every file the branch changed. A `--branch` run in a repository
  with no `main`, or on a branch git cannot read, is refused with one message. On a branch with no
  commit yet there is no base. The repository's top-level `code-quality.json` decides which files
  are production files and which are test files where it exists, and each registered language's test
  patterns decide where it does not. A file it excludes is never judged. The command also refuses
  when git cannot be read or started, and when that `code-quality.json` cannot be read and the
  commit touches a file it would classify. Its judgment is `core/tools/kensai/domain/size_guard.py`,
  and `core/tools/kensai/domain/staged_change.py` reads the commit through the `Git` port.
  `core/githooks/pre-commit` and `core/githooks/pre-merge-commit` (§ Git-native hooks, below) run it
  in whichever repository is committing, whatever a product's `size_budget` setting reads. The rule
  it holds a commit to is `developer_standards.md` § *One job, within a budget*.
- `core/tools/kensai/adapters/code_quality/base_sizes.py` — `[create]` — reads a file's counted
  lines at a base revision through git, for the `code-quality` step's judgment of a file over its
  budget. A file the base does not hold reads as 0 lines there.
- `core/tools/kensai/domain/top_level_names.py` — `[create]` — lists the names a source file defines
  at its top level, in each registered language but Shell, for which it lists none. It reads only
  the text it is handed. The moved-tests check uses it to find a piece moved out of a production
  file.
- `core/tools/kensai/domain/mirror_tests.py` — `[create]` — names the test file that mirrors a
  production file, by its name and never by what a test file imports: in Python `test_<stem>.py`, or
  `test_<folder>_<stem>.py` where that name was taken; in JavaScript `<stem>.test.js`, `.test.mjs`
  or `.test.cjs`; in TypeScript `<stem>.test.ts` or `<stem>.test.tsx`; in Swift `<Stem>Tests.swift`;
  in Rust `tests.rs` in the folder named for the module beside it. It names none for a Shell file.
  The moved-tests check uses it.
- `core/tools/kensai/domain/moved_tests.py` — `[create]` — the judgment behind the moved-tests
  check. A commit moves a piece when a top-level definition a production file holds at the base and
  in the last commit is gone from it in the commit, and a production file of the same language that
  the base does not hold defines it. A branch moves a piece when the definition is gone from the old
  file at the branch's tip and a production file the base does not hold defines it there. For each
  such piece whose name the old file's test file named at the base, it refuses the move when that
  test file still names it, or when the commit or the branch creates or changes no test file of the
  piece's new file. Each refusal names the tests to move, by the name each test's definition gives
  it, a mention outside every test by its line, and the test file they move into. It reads the
  commit or the branch through `core/tools/kensai/domain/staged_change.py`.
- `core/tools/kensai/entrypoints/check_moved_tests.py` — `[create]` — the moved-tests check as a
  command, `--staged --repo <repo>` or `--branch <name> --repo <repo>`, never both. With `--staged`
  it refuses a commit that moves a piece out of a production file, when the old file's test file
  named the piece at the base and still names it in the commit, or when the commit creates or
  changes no test file of the piece's new file. A commit is judged only on the pieces it moves
  itself. With `--branch` it judges every piece moved between the branch's merge base with `main`
  and its tip, as that branch's merge into `main` would be judged. It writes one line for each
  refused move, naming the tests to move and the test file they move into, then once what those
  lines hold a person to, and exits 1. A piece the old file's test file did not name at the base is
  not judged, and a Shell file is never judged. Which files are test files, and what the base is,
  are decided as the size guard decides them. It refuses when git cannot be read or started, and
  when the repository's top-level `code-quality.json` cannot be read and the commit touches a file
  it would classify. Its judgment is `core/tools/kensai/domain/moved_tests.py`.
  `core/githooks/pre-commit` and `core/githooks/pre-merge-commit` (§ Git-native hooks, below) run it
  in whichever repository is committing, whatever a product's `size_budget` setting reads. The rule
  it holds a commit to is `testing_doctrine.md`, "A moved piece's tests move with it".
- `core/tools/kensai/domain/test_server_marks.py` — `[create]` — the layer-1 tests of
  `server_marks.py`: which files the check refuses as the server's below `core/tools/kensai/`, which
  pass, and what it asks of git. Both commit hooks and the tools suite run the check they cover.
- `core/tools/kensai/entrypoints/test_check_server_marks.py` — `[create]` — the layer-1 tests of
  `check_server_marks.py`: what it writes and how it exits when it refuses a file of the server below
  `core/tools/kensai/`, when it passes and when git cannot be read or started. Both commit hooks and
  the tools suite run that command.
- `core/tools/testing/test_no_server_file_in_tools.py` — `[create]` — the layer-6 test through which
  the tools suite runs the server-mark check against the checkout it sits in, so the suite fails
  while the check refuses a file of the server below `core/tools/kensai/` there. It proves on
  disposable clones that the check fails on a planted file and passes beside untracked bytecode. Both
  commit hooks run the same check.
- `core/tools/kensai/domain/seed_items.py` — `[create]` — the one statement of a seed's checklist
  item, in words in the module's own opening text: where an item stands in a seed, how it starts and
  wraps, how its tick, name, clause, note and slug are read, and the six ways it is malformed.
  `parse_items` reads every item of a seed's text and never fails, and `check_items` returns the
  malformed ones. It takes a slug's characters from `core/tools/journey_names.py`. The seed
  template, `core/templates/journey-templates/nemawashi_template.md`, states the same grammar in
  short and names this module as its owner. The seed-item check judges commits by it.
- `core/tools/kensai/domain/seed_item_text.py` — `[create]` — splits an item's first paragraph into
  its name and its clause, at its first em dash with whitespace on both sides, and reads the item's
  slug from its name. `seed_items.py` is its only caller.
- `core/tools/kensai/domain/seed_positions.py` — `[create]` — names the seed a repository path
  holds, if it holds one: a `<name>.md` file other than `README.md`, or a `<name>/seed.md` file, in
  an instance's or a project's seedbed, or in that seedbed's `unpicked/`, `trail/` or `drop/`
  folder. A path under `system/archive/` holds no seed. The seed-item check judges only the files it
  names.
- `core/tools/kensai/domain/walk_end_hook.py` — `[create]` — reads which project a walk's end hook
  hands back to build-idea: the word after the build-idea launcher's path, split as the engine
  splits the hook. A piece lifted out of `core/tools/chain_board.py`, which is its only caller.
- `core/tools/kensai/domain/indented_block.py` — `[create]` — finds the lines a parent line's
  indented block holds. A piece lifted out of `core/tools/setup_seed.py`, which is its only caller.
- `core/tools/kensai/domain/labelled_line.py` — `[create]` — reads the value of a labelled line, read
  past its indent, list dash or backticks. A piece lifted out of `core/tools/seed_route.py`, which is
  its only caller.
- `core/tools/kensai/domain/consumer_skills.py` — `[create]` — names the entries of a consumer's
  skills folder that are no journey seat's skill. A piece lifted out of
  `core/tools/check_satellites.py`, which is its only caller.
- `core/tools/kensai/domain/satellite_roster.py` — `[create]` — reads the rows of a satellites
  roster's text, each with the kind its section gives it. A piece lifted out of
  `core/tools/check_satellites.py`, which is its only caller.
- `core/tools/kensai/ports/satellite_tree.py` — `[create]` — the satellite tree port,
  `SatelliteTree`: what the satellites checker reads off the machine. It serves
  `core/tools/check_satellites.py`.
- `core/tools/kensai/ports/satellite_linker.py` — `[create]` — the satellite linker port,
  `SatelliteLinker`: the linker's check of one satellite, and the seat links a consumer is owed. It
  serves `core/tools/check_satellites.py`.
- `core/tools/kensai/adapters/satellite_tree.py` — `[create]` — the real satellite tree,
  `DiskSatelliteTree`, which reads the paths off the disk. It serves
  `core/tools/check_satellites.py`.
- `core/tools/kensai/adapters/satellite_linker.py` — `[create]` — the real satellite linker,
  `LinkSatelliteLinker`, which asks `core/tools/link_satellite.py` in check mode. It serves
  `core/tools/check_satellites.py`.
- `core/tools/kensai/domain/seed_item_judgment.py` — `[create]` — decides which items of one
  committed seed the seed-item check refuses. An item already committed passes when the commit
  leaves it unchanged or only ticks it from `[ ]` to `[x]`, its seed found at the same path or, where
  the seed was moved, under the same name at another seed position. An item stamped from one of the
  three setup seed templates passes. Every other item is refused when it is malformed, or when
  `shukuba-open` cannot read its first line.
- `core/tools/kensai/domain/seed_item_refusal_text.py` — `[create]` — writes each refused item as
  the one line a refused commit is told, `<seed path>:<line>: <reason>`, the seeds in the byte order
  of their paths, with each control character from a path or a box written as `\xNN`.
- `core/tools/kensai/domain/seed_item_commit.py` — `[create]` — gathers the seeds a commit adds or
  changes, with each one's counterpart in the last commit and in every commit being merged, and
  hands each seed to the judgment. It reaches git only through the `Git` port handed to it, and
  gives git no seed path as an argument.
- `core/tools/kensai/entrypoints/check_seed_items.py` — `[create]` — the seed-item check as a
  command, `--staged --repo <repo>`, given `--merging` at a one-step merge so that it reads the
  commits being merged from the names git merges. It refuses an item a commit adds to a seed's
  station checklist, or changes other than by ticking it, when the item is malformed or
  `shukuba-open` cannot read it, writing one line for each such item, then once what those lines
  hold a writer to, and exiting 1. It refuses when git cannot be read or started, when a one-step
  merge's commits cannot be found, and when a seed it judges is not UTF-8 text. It reads the three
  setup seed templates from the core it runs from. `core/githooks/pre-commit` and
  `core/githooks/pre-merge-commit` (§ Git-native hooks, below) run it.
- `core/tools/kensai/entrypoints/read_seed_items.py` — `[create]` — the item grammar's reading of a
  seed's text as one JSON array, for a program that cannot import the grammar. It reads the text on
  standard input and writes one object for each item `seed_items.py` returns, in its order: the
  item's tick, name and slug. It refuses a text that is not UTF-8 with one line on standard error
  and exit 1. It restates no rule of the grammar. The journey server's adapter runs it.
- `core/tools/testing/seed_item_lines.py` — `[create]` — the shared set of item lines the tests of
  the item grammar read: a wrapped item, a bold name, a numbered bold name, a note after a blank
  line, a dash at the line's end and a `[~]` box, each copied as written from a sealed seed git
  tracks and marked as copied, naming no seed, and one item written for the set for each way an item
  is malformed, marked as written. A test of another reader of items may read it too.
- `core/tools/testing/start_checks_scenes.py` — `[create]` — the scenes, launches and checks the two
  test files of the start-of-run list in `pin_run.sh` share:
  `core/tools/tests/integration/test_start_checks.py` and
  `core/tools/tests/e2e/test_start_checks_end_to_end.py`.
- `core/tools/empty_home.py` — `[create]` — the stdlib-only environment a test runs in when it may
  see nothing of the owner's home: the empty home, the `XDG_*` folders dropped, each toolchain's
  folders kept, and on macOS the real `git` put first on PATH. Two consumers, so they cannot drift
  apart: `pytest_guardrails.py` guard 7 and `gate_suite.py`'s run on the owner's Mac.
- `<CORE>/tools/core_indirection.py` — `[create]` — the forward-only `<CORE>` indirection checker:
  reads newly added staged lines when explicitly invoked, reports hardcoded shared-core paths, and leaves
  historical debt visible without making every unrelated commit repair it. Doctrine/rule files,
  tests and historical records are exempt for the reasons their own layers state.
- `<CORE>/tools/model_assignment.py` — `[create]` — the provider binding for the four stable Kensaiapp
  workload tiers (Fable / Opus / Sonnet / Haiku). It resolves a tier to a concrete provider model and,
  where the provider exposes one, reasoning effort. Doctrine owns why work earns a tier; this small
  replaceable map owns what that tier means to Claude, Codex, or Gemini today.
- `<CORE>/tools/intelligence.py` — `[create]` — the reader of a skill's
  `intelligence/<provider>.md` (`<CORE>/doctrine/governance/skill_intelligence.md`): `read(skill_dir,
  provider)` returns its `**Model:**` and optional `**Effort:**`, `None` when the skill has no `intelligence/` folder,
  and raises naming the file when the provider's file is missing or malformed. Its command line
  answers the launchers in shell — `model=` and `effort=` on exit 0, silent exit 3 for an absent
  folder, exit 4 naming a missing file, exit 2 naming a malformed one. The launchers that read a skill's file
  reach it through `run_intelligence.py`, below: the skill and companion launchers, and the one that
  runs a skill of its own (`product-card`).
- `<CORE>/tools/run_intelligence.py` — `[create]` — the one resolution of a run's model and effort,
  and of where they came from. It composes `intelligence.py`'s `read` and `model_assignment.py`'s
  `resolve`. It reads no environment and spawns nothing. Its command line is `--provider
  <claude|codex|gemini|hf|ollama> [--skill-dir <dir>] [--tier <t>]`. On exit 0, stdout is
  exactly three lines in order: `model=` (the id, or empty), `effort=` (the level, or empty) and
  `source=`, which is `intelligence`, `tier` or `default` and never another value. The order: a skill
  dir with an `intelligence/` folder answers from its provider's file (`source=intelligence`).
  Otherwise a tier answers through `model_assignment.py`
  (`source=tier`, a null effort printed empty). Otherwise the answer is `source=default` with an empty
  pair. Exit 4 is a missing provider file and exit 2 a malformed one, with `intelligence.py`'s own
  `intelligence:` message. Exit 5 is an unknown tier, with `model_assignment.py`'s own
  `model-assignment:` message. Exit 6 is a tier named for a skill whose folder exists, which wins over
  a missing or malformed file. Exit 64 is a usage error. No exit 3 exists: an absent folder is `tier`
  or `default`. Every instrumented launcher calls it once, hands its run the model and effort it
  answers, and stamps the same values with `source=` on its `run_telemetry` line. So the stamp and the
  run are one resolution. A launcher's own documented input overlays the answer, and the overlay stays
  in that launcher: `ratify`'s non-tier `--model` (the raw value, no source), the companion's fixed
  effort `high` (`<CORE>/doctrine/governance/skill_intelligence.md`).
- `<CORE>/tools/task_context.py` — `[create]` — the provider-neutral reader and renderer for
  `<CORE>/doctrine/task_map.md`: one parser produces the complete routing block and the `unprompted`
  standing-rules block, and a second reads § The rules of `governance/talking_to_the_owner.md`,
  which ends the standing-rules block. Claude's salience hooks wrap those blocks in hook JSON; Codex adapters
  prepend the same blocks to a run prompt. It is handed the resolved core root and fails empty.
- `<CORE>/tools/development_path.py` — `[create]` — where a change lives: reads a project's
  `Product path:` and returns the contract the pipeline skills route commits and delivery by — `kind` (`relative`,
  one repo; `fixed`, the product its own repo), each repo and worktree, `code_worktree`,
  `pipeline_worktree` and `delivery_repos`. `validate` and `resolve --strict` prove the worktrees exist,
  belong to their repos and are on `<key>`. Standard library only. `create_change_worktree.py`,
  `development-implementation`, `development-code-integrity` and `tobiishi-seal` call it through
  `<CORE>`; it replaced the two prose path skills `development-path-fixed` and
  `development-path-relative`.
- `<CORE>/tools/agent_run.py` — `[create]` — the provider-neutral boundary for one unattended agent
  run. Callers hand it a prompt plus optional agent, model tier or explicit provider model, an effort level
  (`low`, `medium`, `high`), which the Claude and Gemini adapters pass as `--effort` and the Codex
  adapter as the one `model_reasoning_effort`, over the tier's, directory grants, settings, logical name or conversation ID to
  resume; a provider adapter alone owns the
  executable and provider-specific flags. Its
  Claude adapter builds `claude --bg` (`Shape.BACKGROUND`, the owner-run launchers' shape, unchanged)
  and `claude --print --output-format stream-json --permission-mode auto --permission-prompts none`
  (`Shape.TURN`, the shape every run the three chains start takes). Its Codex adapter maps the
  shared subset to `codex exec --approve-for-me` and an existing thread to `codex exec
  resume`, resolves `--model-tier` to
  model plus reasoning effort, translates `agent` into a sentence naming the agent and its file,
  prepended to the prompt — translates
  `settings`'s `env` object into the process environment as a leading `env KEY=value …` on the argv,
  and refuses `name`. When handed
  `--core-dir`, the Codex adapter prepends `task_context.py`'s resolved route and standing-rule
  blocks; Claude keeps receiving those blocks through its existing session hooks. The Gemini adapter
  builds `agy -p --mode accept-edits --output-format stream-json`, resolves `--model-tier`
  to model plus `--effort`, translates each directory grant into `--add-dir`, and prepends
  the same blocks through `task_context.py` `gemini_bootstrap`. The
  background contract serves every adapter, and who owns the detach is the adapter's to say per request:
  a `claude --bg` launch owns its own detached run, while a Claude `--print` run and every Codex or Gemini run
  are started in a new local process session under an exit-record wrapper (a `kensai.exit` line once
  the process ends) and identified by PID. A detached `--print` run ends with its turn and nothing
  wakes it after, the way a `--bg` session was woken when its background work finished, so it is
  started with background tasks off (`CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1`), a ten-minute default
  and six-hour ceiling on a Bash command (`BASH_DEFAULT_TIMEOUT_MS`, `BASH_MAX_TIMEOUT_MS` — the
  ceiling is as long as the run watcher's own deadline); a command past its timeout is stopped and
  reported to the run, which can run it again with a longer one, and `CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0`. All write to a caller-supplied new log and return normalized JSON naming the
  provider, lifecycle owner, PID, the Claude session ID the run was started under, and the log. The
  two launchers the chains start — `skill` and `companion-self-answer` — are its callers on that
  process path, for each provider. Handed `--served-skills`, as the skill launcher hands it the
  change chain's plan step, it first fetches `development-plan` and `ad-hoc-plan` from the journey
  server over the skills extension, through the client under `core/tools/kensai/`
  (`served_skill_fetch.py` and its ports and adapters, below). It writes them into a fresh folder
  under the system's temporary directory once every file matches the listing's SHA-256 and size. The
  run is given that copy in place of the two skills' links: through a plugin of the run's own on
  Claude, `hf` and `ollama`, and as the selected `SKILL.md` on Codex. A fetch that fails starts
  nothing, and the runner exits 4 with one line on standard error. Gemini refuses `--served-skills`.
- `core/tools/kensai/ports/skill_server.py` — `[create]` — the skill-server port: `SkillServer`,
  which answers one JSON-RPC request with its reply's `result` and ends the connection, and
  `SkillServerError`, which it raises for an error reply, a closed stream, a reply that is not a
  JSON object, or no reply within the limit.
- `core/tools/kensai/ports/served_copy.py` — `[create]` — the copy port: `CopyWriter`, which makes a
  fresh, empty folder for one fetch and writes one served file below it, refusing a file that is
  already there.
- `core/tools/kensai/domain/served_skill_fetch.py` — `[create]` — the fetch of the plan step's
  skills from the journey server. It asks for discovery, the skills listing and the reads of the two
  Tech Lead skills' files and nothing else, picks the skills by served name, and checks each file
  against the listing's SHA-256 and size. Only after every check passes does it write the copy, so a
  failed fetch leaves no folder behind. It reaches the server and the disk only through the two
  ports above. Its consumer is `<CORE>/tools/agent_run.py`.
- `core/tools/kensai/adapters/skill_server.py` — `[create]` — the real skill server: it starts the
  journey server's start file with the seat stamp left out of its environment, and speaks to it one
  JSON line per request, waiting for each reply for at most a finite limit.
- `core/tools/kensai/adapters/served_copy.py` — `[create]` — the real copy writer: one fresh
  `kensaiapp-served-skills-*` folder under the parent it is handed for each fetch, which the agent
  runner gives as the system's temporary directory, outside every checkout.
- `core/tools/kensai/domain/test_served_skill_fetch.py` — `[create]` — the layer-1 tests of
  `served_skill_fetch.py`: which requests it makes, which skills it writes and which it never reads,
  and each failure that leaves nothing written. The tools suite runs it.
- `core/tools/kensai/adapters/test_skill_server.py` — `[create]` — the layer-2 tests of the real
  skill server against the repository's own start file: the two Tech Lead skills fetched byte for
  byte under a seat stamp, a start file that is not there, a server that stops answering, and a
  server that exits early. The tools suite runs it.
- `core/tools/kensai/adapters/test_served_copy.py` — `[create]` — the layer-2 tests of the real copy
  writer in a temporary folder. The tools suite runs it.
- `core/tools/testing/test_server_package_imports_no_kensai.py` — `[create]` — the layer-6 test that
  no module of the server's package under `core/mcp/kensai_mcp/` reaches `kensai`, directly or
  through another module, which the server-mark check cannot see. The tools suite runs it.
- `core/tools/kensai/domain/phase_ledger.py` — `[create]` — the one owner of the line format of a
  developer run's phase ledger: it renders a handed-phase line and a cap-fired line, and reads a
  ledger's text into the phases handed, in order, and whether the cap fired. It does no I/O.
- `core/tools/kensai/domain/phase_prompts.py` — `[create]` — decides whether a phase's prompt may be
  handed to a developer run in a given state, and which phase each developer commit kind needs. It
  holds the nine phases and the refusal lines, and reaches nothing outside the state it is handed.
- `core/tools/kensai/entrypoints/phase_prompt.py` — `[create]` — the command a launched developer run
  asks for each phase's prompt. It prints the prompt whole and adds a handed line to the run's ledger
  when the run's state allows the phase, and prints one refusal line otherwise. Above the review
  prompt it prints the language lines: a counting saved result's block, or else the packets picked
  from the project card's `Languages:` line. Where no result counts and the card declares no
  language, the prompt stands alone. A prompt that holds the closing commit's slot line is printed
  with that phase's part of the closing commit's forms and record in its place: the forms and the
  record come with the close, and each other phase gets the part it uses.
- `core/tools/kensai/domain/closing_text.py` — `[create]` — reads the marked source of the closing
  commit's text, picks the pieces a phase is handed, takes a kept piece out of the skill's
  `SKILL.md`, and fills a prompt's slot line. It does no I/O.
- `core/tools/kensai/domain/relabel.py` — `[create]` — owns the words that relabel a small change
  full, which the chain and its tests read. It does no I/O.
- `core/tools/kensai/domain/review_result.py` — `[create]` — the one owner of the record a saved
  review result carries of the documents it was made from: it renders the record and decides whether a
  saved result still counts. It also says where the saved language block ends, for the programs that
  hand that block on. It does no I/O.
- `core/tools/kensai/domain/language_registry.py` — `[create]` — reads the language registry's table:
  each language's packet folder and file extensions. `core/tools/gate_suite.py` and
  `phase_prompt.py` both read the table through it, and so does the packet-image command. It does no
  I/O.
- `core/tools/kensai/domain/declared_packets.py` — `[create]` — reads the languages a project card's
  `Languages:` line declares and matches each to its packet's `README.md`. It does no I/O.
- `core/tools/kensai/domain/review_hand_over.py` — `[create]` — words what stands above a developer
  run's review prompt: the saved language block, or the picked packets. It does no I/O.
- `core/tools/kensai/domain/packet_image.py` — `[create]` — finds the first container image a
  packet's gate-environment text names under `## Provisioning`, with the line and the sentence that
  name it. It does no I/O.
- `core/tools/kensai/entrypoints/packet_image.py` — `[create]` — the command that prints, for each
  asked-for language, the image its packet names, so a developer run need not open `environment.md`.
  It writes no file.
- `core/tools/kensai/entrypoints/review_result.py` — `[create]` — the command a developer run asks for
  the saved review result's standing, or for the record to save with a new one. It hands out no prompt,
  reads no ledger and writes no file.
- `core/tools/kensai/domain/document_parts.py` — `[create]` — cuts one cited part out of a Markdown
  document's bytes, by heading text or rule identifier. It does no I/O.
- `core/tools/kensai/domain/task_slice.py` — `[create]` — decides what one task's slice of a change
  holds, or why it cannot be cut. It does no I/O.
- `core/tools/kensai/domain/design_coverage.py` — `[create]` — decides which pieces of a design's
  numbered parts no citation reaches, as the `Design coverage:` line. It does no I/O.
- `core/tools/kensai/entrypoints/task_slice.py` — `[create]` — the command a developer run asks for
  one task's slice of the change's documents. It also hands the plan's task list. It writes no file
  and makes no commit.
- `core/tools/kensai/entrypoints/check_phase_commit.py` — `[create]` — the check `core/githooks/commit-msg`
  runs after the trailer check: it refuses a developer task, deferral, pause or closing commit whose
  phase prompt the run's ledger does not hold.
- `core/tools/kensai/entrypoints/prompt_read_guard.py` — `[create]` — the `PreToolUse` hook that
  denies a developer run's direct reads of the `development-implementation` prompts, wired in
  `.claude/settings.json`.
- `core/tools/kensai/entrypoints/run_settings.py` — `[create]` — adds `NAME=VALUE` entries to the
  `env` of a run's settings document, keeping every other key; `core/launchers/skill/launcher.sh`
  calls it.
- `core/tools/kensai/entrypoints/skill_launch/` — `[create]` — the shell files
  `core/launchers/skill/launcher.sh` sources, with no `__init__.py`: `declaration.sh` reads and judges
  a skill's `launcher.md` fields, and `render.sh` renders the run's prompt and settings.
- `core/tools/kensai/entrypoints/cold_read/` — `[create]` — the shell file `core/launchers/cold-read/launcher.sh` sources, with no `__init__.py`: `prompts.sh` composes the fixed prompts a cold-read's readers are handed, one for each file under judgment and one for the seam reader, each ending with the same commit instruction and retry rule.
- `core/tools/kensai/entrypoints/run_sizes.py` — `[create]` — the run-size recorder as a command.
  `record --run-log <path>` writes one run-size record for the run that wrote that provider log.
  `record --all --logs-dir <dir>` writes one for every run a chain log in that folder names, so past
  runs whose logs are still on this machine are covered, and running it twice on the same logs writes
  the same records. `compare --records-dir <dir>` reads the records and answers whether the runs that
  touched a production file over its budget spent more tokens, and went over 250,000 tokens of
  context more often, than the runs whose production files were all within budget. `compare --json`
  prints the same figures as one JSON object. The run watcher records each run through this
  command's composition of the recorder.
- `core/tools/kensai/domain/run_sizes/` — `[create]` — the run-size recorder's rules, with no reach
  into the machine. It reads a run's launch out of its chain log, and the files the run read and the
  files it changed out of the run's own provider log. It sizes each of those files at the revision
  the run saw. It also holds the comparison `compare` prints.
- `core/tools/kensai/domain/run_sizes/effects.py` — `[create]` — what the run-size recorder asks of
  the machine: the chain logs and run logs, the run-size record store, and a Claude run's token use.
- `core/tools/kensai/adapters/run_sizes.py` — `[create]` — the local chain logs, run logs and
  run-size record store, and a Claude run's token use read through the telemetry gateway
  (`telemetry_gateway.py`).
- `core/tools/kensai/entrypoints/sealed_sizes.py` — `[create]` — the sizes of a project's sealed
  changes as a command. `--project <project>` lists the biggest first, ten unless `--limit <n>` says
  otherwise: each change's files, the new ones among them, its lines and its kind. With
  `--whole-instance` it lists every project's changes. Where the project has sealed nothing that can
  be measured, it lists the other projects' without being asked, and says so. It writes nothing. The PM runs it from `core/prompts/pm_right_size.md` § *The PM's size
  check*.
- `core/tools/kensai/domain/sealed_sizes/` — `[create]` — the rules behind that command, with no
  reach into the machine: which changes a project sealed, which merges on `main` brought each one,
  what counts toward its size, and the text the command prints.
- `core/tools/kensai/domain/seal_merge.py` — `[create]` — the one reading of a seal merge's subject
  line: the key of the change it sealed, or none. The run-size recorder and the sealed sizes use it.
- `core/tools/kensai/ports/product_home.py` — `[create]` — the product-home port: `ProductHome`,
  which answers the repository a project's card says its product has of its own, or none.
- `core/tools/kensai/adapters/product_home.py` — `[create]` — the real product home: the one call to
  `development_path.resolve`.
- `core/tools/kensai/adapters/git_process.py` — `[create]` — the git adapter's process plumbing: `GitProcess`, the base class `CommandLineGit` takes, which runs git through the `ProcessRunner` it is handed.
- `core/tools/kensai/adapters/git_changes.py` — `[create]` — the git adapter's reading of what many
  commits each changed, in one run of git.
- `core/tools/kensai/adapters/git_text.py` — `[create]` — the git adapter's reading and writing of git's
  text: the records of a `-z` listing, a path quoted for an index, and output decoded with every byte kept.
- `system/logs/run-sizes/` — one run-size record per pipeline run, as JSON, keyed by the run's
  telemetry run ID. It is local to this machine and never committed, like the rest of `system/logs/`.
  A record lists the files the run read and the files it changed as two lists. Each file of a
  registered language carries its population, production or test, and its counted lines as the
  change's line of work held it when the run began, or when the run ended for a file that line did
  not yet hold. A file that could not be sized carries its reason in place of a size, never `0`. The
  record also holds the run's tokens in each class its provider reports, never summed across
  classes, its peak context, and whether that peak went over 250,000 tokens. Where the cost could
  not be read it carries the reason and no figure.
- `<CORE>/tools/agent_session.py` — `[create]` — the persistent-conversation layer above `agent_run.py`.
  It starts a turn, captures the durable provider identity (Claude background-agent ID, Codex thread
  ID, or Gemini conversation ID), resumes that identity on a later turn, and normalizes inspection into starting / running / idle /
  completed / failed / vanished state. A launcher-computed logical name remains metadata around that
  provider identity; neither is an agent selection and neither is a role. Claude state comes from
  `claude agents --json --all`; Codex state and the last agent message come from its JSONL event log.
  A Gemini conversation ID is the `conversation_id`
  on its `stream-json` log, reduced by its own inspector.
  The layer does not translate a selected agent for Codex: callers must still make that identity
  explicit in the prompt as the general skill launcher does, rather than silently discard it.
- `<CORE>/tools/agent_turn.py` — `[create]` — one detached, machine-readable turn in a durable
  provider conversation. Claude runs in print / stream-JSON mode under a caller-visible UUID;
  Codex runs in JSONL mode and exposes its thread ID. Both return immediately with a PID and reduce
  their log to a normalized final reply. Starting a Codex conversation under a selected agent
  requires that agent's file and prepends an instruction to read it; every Codex turn can also
  prepend the same provider-neutral task context as `agent_run.py`, including after compaction or
  resume. The agent remains an identity, never a role, and is never silently dropped.
- `<CORE>/tools/seat.py` — `[create]` — the seat check every seat-gated skill opens its posture gate
  with: it reads the seat `agent_run.py` stamped on a launched run (`KENSAIAPP_SEAT`) and answers
  pass, wrong seat or not stamped by exit code, so a launched run's seat is read and never judged
  (`<CORE>/doctrine/setup/authoring_layers.md` § *A skill that acts unattended gates to its seat*).
- `<CORE>/tools/seed_route.py` — `[create]` — the one writer and reader of a picked seed's route
  marks: the seed's `**Route:**` line, which `stations-from-seed` writes through its `mark` command,
  and the `**Route digest:**` and `**Findings:**` lines of its blind review, each mark carrying the
  digest of the route it was made for; and the move they leave owed before a station opens — the cut,
  the review or the fold. It is also the one writer and reader of a whole document's folded mark, the
  `**Review folded:**` line naming the review folded into it, which `development-specs`'s fold run
  writes into a `change_spec.md`. The walk (`chain_development.py`), the queue (`build_idea.py`) and
  `shukuba-open`'s script read it.
- `<CORE>/tools/completion_shim.py` — `[create]` — the one owner of the completion-hook shim the
  walk engines (`chain.py`, `chain_development.py`, `build_idea.py`) write; its contract — a hook
  hands off and returns at once — is its own docstring's.
- `<CORE>/tools/walk_stop.py` — `[create]` — the shared launch identity and process-stop owner,
  used by the walk engines, by `detached_run.sh`'s `record_detached_run_identity` and by the
  process observer, which takes its process-group stop (`stop_lingering`) from it.
- `<CORE>/tools/watch_process.py` — `[create]` — the completion observer for detached provider
  processes whose lifecycle is a structured log — a Claude `--print` run's stream-json, a Codex
  run's JSONL, or a Gemini run's stream-json, read by the provider's own inspector (`agent_turn.inspect`). It honors the same
  optional completion marker and reporter contract as `watch_agent.py` and forwards the same
  completion hook outcomes that advance chains: a Claude `result` of any subtype ends the run and the
  disk decides, as an idle `--bg` session did; a Codex failed turn and a process that died with no
  terminal event are `failed`; a `--multi-turn` run that ends without its marker is `stopped`. It
  carries `watch_agent.py`'s refusal note, names the run's session and any permission denials, and
  stops a process that outlives its ending through `walk_stop.py`'s `stop_lingering`. At each run's
  ending, before its completion hook, it writes that run's run-size record. A recording that fails
  prints one line on its error output and changes nothing about how the run ended or what runs after
  it.
- `<CORE>/tools/detached_run.sh` — `[create]` — the launch half of that process path, sourced by the
  three chain launchers for either provider: `start_detached_run` hands `agent_run.py --background`
  its command with the launcher-scope variables a chain sets (`DETACH_WATCHER_ON_COMPLETE`,
  `INSTRUMENT_RUN_*`, `DETACHED_RUN_IDENTITY_FILE`) withheld from the run — none of them reached a `--bg` session —
  and reads back the run's PID and Claude session ID; `print_detached_run` is the dry run and
  `announce_detached_run` the lines naming the run's log and session. Required where the watcher
  home is optional: nothing launches without it. `record_detached_run_identity` writes the run's and
  the watcher's pid, each with its start time, to the file a walk engine names in
  `DETACHED_RUN_IDENTITY_FILE` — the identity `walk_stop.py` stops by; the `skill` and
  `companion-self-answer` launchers call it after their watcher block, so the
  watcher's pid is recorded only when a watcher was started.
- `<CORE>/tools/detach_process_watcher.sh` — `[create]` — the shared Bash home that detaches
  `watch_process.py`, gives it the provider, the run PID and its log, records the observer's own log
  under `detach_watcher.sh`'s one name for it (`detach_watch_log_file`, the name `chain_usage.py`
  reads), and binds optional `caffeinate` to the observer. A missing notifier becomes a silent notifier rather than
  disabling observation, because completion hooks must still advance unattended chains.
- `core/tools/watch_agent.py` — `[create]` — the completion watcher for the owner-run launchers that still
  start `claude --bg` (a chain's runs are `watch_process.py`'s): waits for a `claude --bg` run to reach
  a terminal state, then composes a notification via a named reporter and stops the run. Takes the instance
  by argument (`--cwd` / `--instance-root`), never from its own location. When it cannot identify which run
  is its own it **does not exit** — it holds, watches every unidentified background run under `--cwd`, and
  reports when all of them stop, saying what it could not identify and stopping none of them. That path
  exists because a `--keep-awake` `caffeinate` is keyed to this process's lifetime, so an exit at the
  appear window releases the machine mid-run; a launch that genuinely started nothing is still reported as
  such, and both paths share one `--timeout-seconds` deadline.
- `core/tools/chain.py` — `[create]` — the chain engine: walks an ordered spine of document cycles
  (`producer launcher -> companion-self-answer -> producer`), advanced by the completion event rather
  than by waiting. It **constructs nothing it uses**. The spine it walks, the document registry, and
  four ports — the filesystem, the process launcher, the self-answer report reader and the notifier —
  plus the environment a launch inherits and the engine path its completion shim pins, are all handed
  to `Chain(...)`; `main()` is the only function in the file that builds a concrete implementation, per
  `<CORE>/doctrine/engineering/arch_defaults.md` § Composition Root. That is load-bearing rather than
  tidy: at 1.x it built its own, and the three defects that got it rejected on 2026-09-01 were that one
  fact — a spine it could not be given (so a second chain could not differ from the first), a suite
  that could not see a walk (197 tests green over a feature that did not exist), and a shim reading
  `__file__` (so editing this file killed a chain in flight). A chain launcher hands it a spine through
  `--start ... --spine`; the state file it keeps carries a `schema_version` and a mismatch is a message
  naming the restart, never a raise out of the completion hook. One chain per project at a time — the
  state file is that project's chain — and a state this engine could not resume never blocks a fresh
  start. `core/launchers/product-docs/` and `core/launchers/prd-and-finish-line/` are its entry commands,
  each a folder plus one spine literal. Every producer runs as
  `core/launchers/skill/launcher.sh <skill> <project>` from that skill's own
  `launcher.md`, the SDD keeping its own launcher and the answer step staying
  `companion-self-answer`'s; an owed bullet is launched as quoted once it validates. The rule is the
  module header's § How a document is launched. `chain-foundation` and `chain-definition`, one spine
  per tier, were retired into it on 2026-09-17. Started with the optional `--on-end <command>`, it
  runs that command once when the chain ends, with the end appended and after the ended state is
  saved; a hook that fails is one message to the owner and never a change to the end, and
  `product-docs` passes the flag through.
- `core/tools/providers.py` — `[create]` — the one reader of the provider file, and the rule a launch follows. The provider file is `.providers.toml` at the root of the instance a launch is for (§ Root, `.providers.toml.example`), and it names the provider every chain launch, instance skill launcher and kaizen tool script (`launch-apply-packet.sh`, `launch-audit.sh`, `launch-fix-author.sh`) goes to. It names one for each member of the three engines — `[documents]` (`chain.py`'s registry), `[steps]` (the change and walk launchers' steps, one entry per step for both), `[build-idea]` (the queue's skill rows) and `[owed-items]` (`no-document`, the product chain's launch for an owed item that names no document) — and for the launchers: `[launchers]` (one entry per instance skill launcher, keyed by its folder name, and one per kaizen tool script, keyed by its name without `.sh`). The module owns the file's name, its format, the member names and the rule: the provider a walk was forced onto (`--provider`), else the file's entry for the launch's member, else a refusal naming the entry or the file — never a default. A missing file is refused naming its path and `cp .providers.toml.example .providers.toml`, and the example is never read in its place. The instance root is the one an engine was started or described with (`--instance-root`), or the one a launcher resolved and hands to `providers.py launcher --instance-root`. No file under `<CORE>` is read for a provider, so a satellite's launch reads the satellite's own file, and a walk running from a pin reads the live instance file. An unforced start checks every member the engine can launch, and each launch reads the file again as it stands then, so an edit reaches a walk that is already running. An entry no engine asks for is ignored.
- `core/tools/kensai/domain/close_suite.py` — `[create]` — reads one run of the change's whole suite
  into the close's verdict: the run's failing tests, its last line, the red it reports and the
  refusal that stops the walk at the close. It reads only the run it is handed.
  `core/tools/chain_development.py` calls it at the close.
- `core/tools/kensai/domain/branch_route.py` — `[create]` — decides whether a branch refusal from
  the size guard or the moved-tests check goes back to the developer or halts the walk, and words
  both. A walk has two go-back points, in front of the `code-quality` step and at the close, and
  each has one repair. A seal that ends without sealing spends the close's repair. A refusal at a
  point whose repair is spent halts `branch-refused`, and a branch the checks cannot read halts
  `branch-check-unavailable`. It reaches nothing of the machine. `core/tools/chain_development.py`
  calls it.
- `core/tools/chain_development.py` — `[create]` — the change chain engine: walks the
  change pipeline's thirteen steps (specs, spec-review, spec-fold, red-behaviour, design, plan, content, implementation, changelog, code-integrity,
  security, the
  `development-audit` fan-out — four runs, or five when the change publishes text, and one fewer when the design reads `Needs a plan: no` — seal) as one detached `claude --print` run per step, each started through
  `core/launchers/skill/launcher.sh` from that skill's own `launcher.md`, and advanced by the
  completion event. The `plan` step runs only when the design's `Needs a plan:` line reads `yes`. It is passed with no launch on `no`, and the walk halts `missing-plan-verdict` before any launch on any other reading. Before it launches the audit or the seal, in every walk that reaches either, it runs the close itself, which is not one of the thirteen steps: on a card whose `Behave:` line reads `behave`, it runs every scenario under the product's `.behave` on the change branch's tip in a throwaway copy, and it stops the walk when a developer commit changed that folder, when a scenario is not reported `passed`, or when none is reported. The close launches no run, needs no provider entry and writes nothing. The close, and the walk in front of the `code-quality` step, first judge the change branch in the code repository as its merge into `main` will be judged, by the size guard and the moved-tests check with `--branch`. A refusal from either sends the walk back to the developer through its re-entry, once at each of the two points, and the walk goes on from the developer's landing. A seal run that ends without sealing on a branch the checks refuse goes back through the close, spending the close's repair. A refusal at a point whose repair is spent halts the walk `branch-refused`, and a branch the checks cannot read halts it `branch-check-unavailable`. A fresh start of the walk has both repairs again. **It decides a step is done from disk, never from a message a run returns**,
  because a detached run returns none: the artifact on the change branch, the developer's closing marker
  read the way `tobiishi-seal` reads it, each audit's findings file on its own audit branch, and the
  change folder under `trail/` on `main`. A run that ends without its artifact halts the walk, pointing
  at a `halt_report.md` where one was left. Two cases are answered differently. A `records-owed` report from specs, design or plan is answered as the `records-owed` row of `core/doctrine/flow/step_outcome_contract.md` § *The halts* states, and on a card whose `**Definition:**` reads `full` that answer can launch `product-docs` and start the change again at specs. The developer's run past its context cap ends on a **pause commit** (`developer: <key> — implementation paused after task <N>`) rather than
  the closing marker: the engine reads `<N>` off it and relaunches the implementation step with `<N>`
  after the key, so the launch prompt starts a fresh developer at the next task, and a pause that is not
  after a later task than the last one halts. `--context-cap <tokens>` (default 250000) is that cap,
  kept on the walk's state and handed to the implementation run alone as `KENSAIAPP_CONTEXT_CAP`, which
  `.claude/hooks/context_cap.py` reads. It stands **beside** `chain.py` rather than extending it —
  it imports that engine's `Files`, `Processes`, `Notifier` and `IdSource` ports and changes nothing
  there — and adds a `Git` port and an exclusive `flock` on its state file, because four or five audit runs can
  end within a second of each other. Its state file is its own,
  `system/logs/chain-change-<project>-state.json`, so a change walk can run beside a document
  chain on the same project. Beside it the engine keeps two ask records per change.
  `system/logs/chain-qa-<project>-<key>.json` counts the runs of QA's step and holds every ask of QA
  it has answered, across every walk of the change and both step tables.
  `system/logs/chain-architect-<project>-<key>.json` holds every ask of the architect it has answered,
  and the one it accepted, across every walk of the change. The engine moves each answered ask out of
  the change folder. An ask of QA goes to `system/logs/chain-qa-<project>-<key>.ask-<n>.md`, and an
  ask of the architect to `system/logs/chain-architect-<project>-<key>.ask-<n>.md`. Each is numbered
  from 1 in the order its record's asks were answered. Each run's completion shim is `completion_shim.py`'s. Its suite,
  `core/tools/test_chain_development.py`, drives a whole walk through injected fakes and exercises the
  real `Git` port and lock against a scratch repository. `core/launchers/change/` is its
  entry command. Beside `--start` and `--advance` it has a third entry, `--describe`, which answers
  which change a start would carry and the step it would enter at — or why it would refuse — from
  the **same checks** `start` makes, and writes, launches, locks and sends nothing; the launcher's
  `--dry-run` is its one caller. It holds **two step tables**, and `--steps` says which walk a
  start is: `change`, the nine above, and `walk`, the same nine behind `shukuba-open` and
  `tobiishi-open` and ahead of `shukuba-refine` — the walk `core/launchers/walk/` enters.
  The flag names a literal the engine holds; a caller composes neither. A `walk` walk starts with
  **no key** — `tobiishi-open` is what makes one — so the key is read off the disk the moment that
  step lands, and the walk's own name, carried on its state, is what its shim, its log, its
  `INSTRUMENT_RUN_CHAIN` tag and every message the owner reads are named after. A `walk` walk
  does not end at the seal: its `refine` step runs `shukuba-refine` on the sealed unit, and is done
  when `<key>_report.md` sits in a seed folder under `journey/nemawashi/`. Started with no change
  open, a `walk` walk first takes the unit `contexts/CONTEXT_PM.md` names as `Sealed` — the
  default `shukuba-refine` itself takes — and, if that unit has no report yet and its station is
  still open at the shukuba root, carries its key and enters at `refine`; a sealed change's earlier steps are taken as landed on the seal's word.
  It takes the same optional `--on-end <command>`, carried on the walk's state and run once from the
  walk's one ending with `sealed` or `halted` appended; `core/launchers/walk/` always passes
  it, naming `build-idea`.
- `core/tools/build_idea.py` — `[create]` — the engine behind `core/launchers/build-idea/`.
  Runs refine reports' next moves and connects retirement to seedbed refinement; its kinds,
  landing checks, continuation and stop/resume contract are owned by the engine. State and
  completion shims live under `system/logs/`. Its suite is `core/tools/test_build_idea.py`.
- `core/tools/detach_watcher.sh` — `[create]` — the shared completion-watch home: a sourced bash library,
  never run directly, exposing one function (`detach_completion_watcher`) that resolves the watcher/notifier
  pair a caller already computed, detaches `watch_agent.py`, writes its own timestamped log, and holds
  `--keep-awake`'s `caffeinate` open on the spawned watcher's **identity** — its pid paired with the start
  time it had when spawned, never a bare pid number the kernel can reissue — carrying the two-condition
  `else` fix (name whichever of watcher/notifier is actually missing, independently) from the start rather
  than a copy of the bug. Every launcher that sources it carries no `caffeinate` of its own, so a fix here
  reaches all of them without one being edited; the file's own header names the current set. Since
  2026-08-22 that set is **every** launcher that detaches a watcher — the hand-copies migrated onto
  it, and `core/tools/test_keep_awake_binding.py` proves from disk that no copy is left and exempts
  nothing. It publishes the spawned watcher's identity as a **pair** — `DETACH_WATCHER_PID` and
  `DETACH_WATCHER_START` — which is what lets `core/launchers/cold-read/launcher.sh` bind one
  keep-awake across N watchers while still calling this library once per reader: the pid alone is
  not a handle, and a caller completing it with its own `ps` afterwards would be inside the reissue
  window the pairing closes. `cold-read` is the one caller that passes no `--keep-awake`, because
  the hold it wants spans the set rather than any one member of it.
- `core/tools/hook_wiring.py` — `[create]` — the one rewrite of a settings document's hook commands
  to a given hooks directory and a given core directory, at any depth of the document; stdlib only. It
  replaces `${CLAUDE_PROJECT_DIR}/.claude/hooks/` with the absolute hooks directory and
  `${CLAUDE_PROJECT_DIR}/core/` with the absolute core directory, so each command runs that core's
  runner on those hooks and no `${CLAUDE_PROJECT_DIR}` path is left in a hook command. Shared by
  `link_satellite.py` (a satellite's `settings.json`, given the host's hooks and `core/`) and
  `agent_run.py` (a pinned run's hook wiring, given the pin's).
- `core/tools/locked_python.sh` — `[create]` — the runner every hook and every launch goes through.
  It runs a Python script, with its arguments, on the Python that `.python-version` names at the
  root of the instance holding the runner: the directory two above its own, found from its own
  location and never from the working directory. It runs the script through
  `uv run --quiet --no-sync --project <that root>`, so stdin, stdout, stderr and the exit status are
  the script's. It takes `-` and `-c` as `python3` takes them, so a quoted heredoc and inline code
  run through it too. The script gets the environment its caller had: the runner hands it the
  caller's `PATH` and `VIRTUAL_ENV`, set or unset, and none of the variables uv sets for the process
  it runs, so a process the script starts, a launched agent included, does not run on the root's
  `.venv`. `--no-sync` means a first run may create the root's `.venv` but installs nothing into it,
  which a hook and a launch can afford because what they run through the runner uses only the
  standard library. A pytest suite that `core/tools/kensai/domain/suite_map.py` names runs through
  `uv run --locked pytest` instead, which installs the locked test tools. Where `uv` is not on
  `PATH`, the runner runs no Python, prints that uv was not found and how to install it, and exits
  `1`. It never falls back to `python3`. Its check-only form, `locked_python.sh --check <launcher>`,
  runs no script: where uv is found it prints nothing and exits `0`, and otherwise it prints the
  launch's own message naming that launcher and exits `1`. `pin_enter` in `core/tools/pin_run.sh`
  makes that check before anything else, so a launch without uv stops before it makes a pin or
  starts any Python. That check stays outside the start-of-run list that `pin_enter` and `pin_enter_renewing` run once the pin is decided. The list, and its one check today, the Behave check, are accounted for in § *Owner-run launcher folder*, under "Every launcher enters the pin first". The settings hooks, every git hook shim, every launcher under
  `core/launchers/`, every `core/tools/launch-*.sh` and the shell helpers they source name the
  runner. A kensaiapp Python that a launch runs starts another kensaiapp script through the runner in
  the `tools/` directory of its own core. In a satellite's settings the commands name the host's
  copy, and in a pinned run's settings the pin's copy, so each reaches the lock at that copy's own
  root.
- `core/tools/link_satellite.py` — `[create]` — writes a shared-core satellite's `.claude/settings.json`
  from its host's hook wiring, with each command pointed at the host's `.claude/hooks/` by absolute
  path. For a consumer it links the `pm`, `principal-pm` and `scrum-master` agents and those three
  groups' skills into the satellite's `.claude/`, and for a producer it links the host's root
  `skills/`, each by absolute symlink. Re-runnable, with `--check` as a drift gate.
- `<CORE>/tools/telemetry_command.py` — `[create]` — the one resolver of the name
  `run_telemetry.sh` runs as the telemetry command: the invoking environment's
  `KENSAIAPP_TELEMETRY_COMMAND` when it holds one, else the source host's `.telemetry.env`
  (§ Root). The precedence, how the source host is found and what an unreadable setting answers
  are the tool's own. Takes the core directory by argument (`--core`), never from the caller's
  working directory, and prints the name alone. It runs, checks and searches for no command: what
  happens to the name next is `run_telemetry.sh`'s.
- `<CORE>/tools/run_telemetry.sh` — `[create]` — the telemetry tagging every instrumented launcher
  sources and calls (`run_telemetry key=value ...`), over the telemetry package's `turn-on`. It
  hands the launch its settings document and its six telemetry exports, and it never fails the
  launch. Its contract, where the command's name comes from included, is its own header's.
- `core/tools/skill_path.py` — `[create]` — the one resolver: a skill name in, its directory out,
  under either layout — the flat path when it exists, else the single match of
  `skills/*/.claude/skills/<name>` (not found and ambiguous never look the same to a caller). Takes
  the instance root **by argument**, never derived from its own location, the same posture
  `written_forward.py` and `watch_agent.py` hold. Both an importable form (`resolve_skill_dir`,
  `instance_root`) and a command line whose exit codes (0 / 3 / 4) distinguish found from
  not-found from ambiguous, for the bash launchers that cannot import Python.
- `core/tools/check_satellites.py` — `[create]` — fans `link_satellite.py`'s `--check` across every
  satellite in an instance's own `system/satellites.md` and prints one headline each, with a line
  beneath it listing the agents a satellite overrides in its own `.claude/agents/`. Exits 1 if the
  host's or any satellite's instruction files or role overlays are wrong, or if any satellite is
  absent, fails `link_satellite.py`'s own `--check`, carries a skills layer whose shape contradicts
  its rostered kind (a consumer holding a root `skills`, a symlinked `.claude/skills` or an entry in
  `.claude/skills/` that is no journey seat's skill, a producer whose root `skills/` is a symlink), or holds
  `.claude/agents` as a symlink. An override is not drift and never sets the exit code. Read-only,
  and reuses `link_satellite` rather than holding a second definition of correct.
  Takes the instance by argument (`--instance-root`, defaulting to the caller's cwd), never from its
  own location — the rule this section states for `written_forward.py` and `watch_agent.py`.
- `core/tools/evals_round_lock.py` — `[create]` — the eval-round lock.
- `core/tools/reporters.py` — `[create]` — the run-outcome composers `watch_agent.py` dispatches on
  (`--reporter`): one per run type (`prd`, `srs`, `uxd`, `design`, `fix-author`, `apply-packet`,
  `generic`). A new run type is a new reporter here, not a watcher edit.
- `core/tools/launch-fix-author.sh`, `launch-apply-packet.sh`, `launch-audit.sh` — `[create]` — the
  run launchers still living flat here: each builds a FIXED `claude --bg` prompt for one pipeline run and
  detaches the watcher. Being core-shared, they resolve the
  **instance** from the caller's cwd (`--instance-root` defaults to `$PWD`), never from their own location,
  and take the notifier from `KENSAIAPP_NOTIFIER` (no host-global default). Invoked `<CORE>/tools/launch-…`
  from the instance root. **The not-yet-migrated remainder** — `core/launchers/<name>/` below is the
  destination for owner-run launchers, and these move there incrementally, one at a time (owner decision,
  2026-07-27). A launcher's move is otherwise mechanical: `CORE_DIR` resolves from the launcher's own
  location at any nesting depth, so the default watcher path (`$CORE_DIR/tools/watch_agent.py`) needs
  no change at all.
- `core/tools/brief_gaps.py` — `[create]` — reads every `delegate-report.md` in the repo and prints
  what each run recorded about its own brief. Computed, never maintained, so it cannot drift from the
  reports it reads. `agent-invoke` § Step 4 runs it before a brief is written.
- `core/tools/check_brief_quotes.py` — `[create]` — names every citation in a brief file whose quoted
  text is not at its lines, through `.claude/hooks/brief_anchor_guard.py`'s own check rather than a
  copy of it. `seeds-from-idea` runs it on its brief before it cuts, and `ad-hoc-plan` before it
  plans; each stops on any line it prints.
- `core/tools/journey_status.py` — `[create]` — reads an instance's own journey state
  (`system/nemawashi/`, `system/shukuba/`, and each project's `journey/`) and renders one
  self-contained HTML page naming every place the repo has drifted from `core/docs/michi_agari.md`'s
  own model. Read-only: never writes inside a journey folder, and never outside the instance it was
  run against. Its own output (`--out`, default `system/logs/journey_status.html`) is gitignored.
- `core/tools/journey_names.py` — `[create]` — the one statement of a station's slug and dated stem.
  `build_idea.py` imports it, and so do `shukuba-open`'s and `shukuba-retire`'s `scripts/`, which
  reach it through their own path, so the three cannot disagree on a station's name.
- `core/tools/chain_board.py` — `[create]` — reads one instance's `system/logs/` walk state, for every
  chain kind (`build-idea`, `walk`, `change`, `prd-and-finish-line`, `product-docs`), into
  WAITING ON YOU and RUNNING NOW, adds each listed project's route — its active seed's checklist, with
  the walks opened for each station — and prints them as JSON. Read-only: it opens no file for
  writing. Whether a walk still runs comes from `walk_stop.py`'s `launch_state`, never from a copy of its
  rules here; which station a walk was opened for comes from its opening commit's `Shukuba:` line.
- `core/tools/kensaiapp-panel/` — `[create]` — the home of the kensaiapp side pane: a Claude Code mod
  that draws `chain_board.py`'s output in a pane beside the session. It holds `.claude-plugin/plugin.json`,
  `hooks/hooks.json`, `hooks/register.tsx`, `types/index.d.ts`, `tests/pane.test.tsx` and `tsconfig.json`,
  and no Python. The engine lays `.claude-plugin/types/` there at each load, with its own `.gitignore`,
  so git never sees it. How the mod loads is the `CLAUDE_CODE_PLUGIN_DIRS` entry in § *Machine state*.
- `core/tools/kensai/entrypoints/product-skeleton/launcher.sh` — `[create]` — the owner-run command
  that gives a product its skeleton: resolves `<project>` and its `Product path:` the way the
  owner-run launchers do, then reads the card's `Languages:` and `Package slug:` and, where the
  product has one, its `docs/SDD.md` § 3 parts table. It is an owner-run launcher that lives here
  rather than in § Owner-run launcher folder, because it left the queue of unmoved modules by rule 1
  of `core/tools/unmoved_modules.md`, which sends a module under `core/tools/kensai/` or
  `core/tools/testing/`. Its folder keeps the name `product-skeleton`, so the start-of-run code in
  `core/tools/pin_run.sh` names the launch as before. **Unlike the owner-run launchers, it spawns no
  model at all.** It is a copier. It copies the language tree(s)
  `core/templates/skeleton-templates/<language>/` holds for each declared language (excluding that
  tree's own `README.md`, substituting every `__PROJECT__` token in file content and path names with
  the card's `Package slug:`, or, when the SDD's units table places the tree at a unit below the
  product root whose Unit cell does not end in a `.` segment, with that unit's last path segment),
  creates one directory per the SDD's parts-table row when the SDD has no units table, and exits —
  no `--agent`, no `--permission-mode`, no completion watcher, no `--keep-awake`. **A unit of the
  units table's Kind `binary crate` below the product root takes its
  language's binary-crate frame.** In that frame `__PROJECT__-app` takes the unit's last path
  segment, and `__PROJECT__` stays the card's `Package slug:`. The frame's one library dependency
  line in its manifest is replaced by one path dependency per library `crate` unit of that language
  in the table. **A units table naming a Rust `crate` or `binary crate` unit at the product root is
  refused, and nothing is written**, because the Rust tree's root `Cargo.toml` is the workspace's
  virtual manifest, which holds no `[package]` table for a crate at the root. A unit is at the
  product root when its Unit cell, with any leading or trailing `/` dropped, is empty or made only
  of `.` segments. **A units table naming a `crate`, `binary crate` or `package` unit whose Unit
  cell ends in a `.` segment, in any language, is refused the same way**, because the launcher names
  the unit's package after that last segment and `.` is not a name. **A product with no
  `docs/SDD.md` is built from the card alone**: each language's frame goes at the folder
  `Language roots:` names for it, or at the product root, and no part directory is made. Only
  "nothing is at that path" counts as no SDD, and anything else there that is not a file is refused
  naming the path. **A product that is its own repository gets
  `CHANGELOG.md merge=union`** in its root `.gitattributes`, combined with the product's own lines
  the way `.gitignore` is, and a product inside the instance gets none (§ *The changelog*). The
  decisions about what a frame places are made by `core/tools/kensai/domain/skeleton_plan.py`, which
  reads through the port in `core/tools/kensai/ports/skeleton_sources.py`, answered from the disk by
  `core/tools/kensai/adapters/skeleton_sources.py`. It **inspects nothing else it copies**: a tree
  carrying a placeholder-shaped token the launcher cannot substitute is caught by
  `core/tools/test_skeleton_trees.py` at authoring time, not by the launcher at the owner's copy
  time — the trees are ours, and a scan that runs where the copy happens can only refuse something
  too late, having already had to guess which angle brackets and braces were placeholders and which
  were code. A language folder holding only its own `README.md` is skipped and
  reported rather than copied or refused, and a declared language with no
  folder at all is fatal. It never overwrites a file or directory the product already has, and it
  places each frame (a language root, a unit of the SDD's units table, or a language's product-level
  tree) whole or not at all against what the product already holds: a frame with any of its files
  other than a `.gitkeep` already in the product is reported as already built, and none of it is
  placed. Invoked `<CORE>/tools/kensai/entrypoints/product-skeleton/launcher.sh <project>
  [--dry-run]` from the instance root. Built through `ad-hoc-implementation`, created 2026-09-02 in
  § Owner-run launcher folder under the same bare-identity folder name, and moved here by the queue's
  rule 1.
- `core/tools/tests/e2e/test_product_skeleton.py` — `[create]` — its
  contract-test suite in the end-to-end layer. Named for the identity rather than
  `test_launcher.py`, by the rule § Owner-run launcher folder states that test-file names must be
  globally unique. Builds its own fake project card, `docs/SDD.md` and skeleton-templates tree per
  test, except the tests that read a real tree through the pin (the Rust tree by a card's spelling
  and at binary crate units, the Swift tree at a package unit, the Shell tree by a card and at a
  package unit, the JavaScript tree by a card) — the templates root the launcher reads is itself
  overridable (`LAUNCH_PRODUCT_SKELETON_TEMPLATES_ROOT`), the one env-override seam this launcher
  needs though
  it spawns no watcher to justify the pattern's usual reason. Pins the argument contract, the
  path-shaped-positional refusal, the project/`Product path:` resolution, the three
  before-anything-is-written refusals and every other refusal the launcher can raise,
  `Package slug:` substitution in content and in a path name, the three per-language outcomes, that
  a file the launcher does not understand is copied byte for byte (a generic, HTML markup, a
  format-string brace escape), a tree's own `README.md` never copied, the parts-table rows becoming
  directories in the right places, the build from the card alone on a product with no SDD, the
  union rule in a product that is its own repository and its absence in a product inside the
  instance, the never-overwrite guard, `--dry-run`'s full listing with every refusal still firing,
  and that no model is ever spawned.

> **Tests ship alongside, but are not the shipped tools.** `core/tools/` also carries each tool's pytest
> suite (`test_agent_run.py`, `test_agent_session.py`, `test_agent_turn.py`, `test_intelligence.py`, `test_model_assignment.py`, `tests/integration/test_commit_builder_*.py` with their shared `test_commit_builder_support.py`, `tests/integration/test_codex_model_attribution.py`,
> `tests/integration/test_verify_commit_msg.py`, `test_watch_agent.py`, `test_reporters.py`,
> `test_watch_process.py`, `test_detach_watcher.py`, `test_detach_process_watcher.py`, `test_detached_run.py`,
> `test_keep_awake_binding.py`, `test_launch_fix_author.py`,
> `test_launch_apply_packet.py`, `test_launch_audit.py`,
> `test_link_satellite.py`, `test_skill_path.py`,
> `test_evals_round_lock.py`, `test_spawn_satellite.py`, `test_templates_are_instance_neutral.py`,
> `test_skeleton_trees.py`,
> `test_written_forward.py`, `conftest.py`) —
> vendored so the tools are provable on a fresh clone, but Audit checks the executables, not the fixtures
> (per the tools finish line: test artifacts are out of scope).
>
> **Two of those suites have no tool of their own here, and that is the pattern rather than an
> exception.** `test_templates_are_instance_neutral.py` and `test_skeleton_trees.py` hold
> `core/templates/` to a property — no instance fact in a template; no placeholder token in a
> skeleton tree that the product-skeleton launcher will not substitute. They live here because
> `core/tools/` is where a repo-wide rule over an artifact set runs (`test_language_packets.py`
> does the same for a doctrine family), and because the alternative for the
> second one was a scan inside the launcher, which could only ever refuse a tree of ours on the
> owner's machine, at copy time.
>
> **Drift-checks:** the tools are **executables, not core-pointing plumbing**, so — like the hooks — they
> are **not** in the `<CORE>`-substitution set (§1 design principle); the `<CORE>`-indirection literal-check
> does **not** apply here. Only the harmless principle holds: no host-global `~/.claude/…` path.

### Journey server — `core/mcp/`, sibling of `core/tools/`

The journey server has a home of its own beside the shared tools: its start file, its package, its
tests filed by test layer, their bootstrap and its changelog. Its definition documents sit in
`core/mcp/docs/`, as a product's do (§ 3 Product), and `core/mcp/docs/PRD.md` names it the
kensaiapp server.

- `core/mcp/kensaiapp_server.py` — `[create]` — the start file, the one way a session or the agent
  runner starts the journey server. The agent runner, `core/tools/agent_run.py`, runs it through
  `core/tools/locked_python.sh` with `--role tech-lead` and no seat stamp, to fetch the Tech Lead's
  two skills for the change chain's plan step. A session adds the server as an MCP server under the
  name `kensaiapp`, with an
  add line from the header of `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py`, and each add
  line runs this file through `core/tools/locked_python.sh`. It puts `core/mcp/`, which holds the
  `kensai_mcp` package, first on Python's import path and `core/tools/` second, each made absolute
  and never resolved. So the server, `core/tools/skill_path.py` and `core/tools/seat.py` all
  import, and a `core/` reached through a link stays the `core/` the server derives its launcher
  and skills root from. It then runs the server and exits with its status. Importing it runs
  nothing.
- `core/mcp/kensai_mcp/` — `[create]` — the journey server's package, in the four layers
  `core/tools/kensai/` has: `domain/`, `ports/`, `adapters/` and `entrypoints/`. Its `__init__.py`
  holds a docstring naming the package's one job and `__version__`, and nothing else. Its modules
  import each other by their dotted name under `kensai_mcp`, and nothing outside the server imports
  them. It holds no test. `core/tools/testing/test_architecture.py` checks its layers with the
  rules it applies to `kensai`.
- `core/mcp/kensai_mcp/domain/` — `[create]` — the domain layer. Its `__init__.py` holds a
  docstring only, and it holds one package, `journey/`.
- `core/mcp/kensai_mcp/domain/journey/` — `[create]` — the server's decisions, each in a module of
  its own below. Its `__init__.py` holds a docstring only.
- `core/mcp/kensai_mcp/domain/journey/mcp_stdio.py` — `[create]` — the Model Context Protocol over
  stdio for any set of tools handed to it: line framing, `initialize`, the 2026-07-28 revision's
  `server/discover`, `ping`, `tools/list` and `tools/call`. Handed a skill catalogue, it also
  declares the resources capability and the skills extension, `io.modelcontextprotocol/skills`, and
  answers its list, get and read requests from the catalogue. Its reply to `initialize` carries the
  instructions it is handed. It knows nothing of what a tool does, and it uses the standard library
  alone. `server.py` imports it.
- `core/mcp/kensai_mcp/domain/journey/skill_serving.py` — `[create]` — the catalogue of the skills
  the server serves: each a skill folder shown under a served name, which may differ from the
  folder's own. A skill's listing gives its URI, `skill://<served name>/SKILL.md`, its whole
  frontmatter as the served `SKILL.md` states it, and the manifest of every file it holds with each
  file's SHA-256 and size. A skill served under its folder's name is served byte for byte. One
  served under another name has its one plain `name:` line replaced and nothing else. Every other
  file is served as it is on disk, as text or, when it is not UTF-8, as base64. A URI naming no
  listed file is refused. A skill whose listing cannot be told truly is left out with its reason: a
  `SKILL.md` that is not UTF-8, has no closed frontmatter, writes its frontmatter in a shape the
  reader does not read or names it otherwise than its served name, or holds a file that cannot be
  read, and a served name already taken. A skill that fails a later listing is left out of that
  listing alone and reported. Its frontmatter reader reads the YAML subset skills use, since the
  server uses the standard library alone, and refuses every shape it would read differently from a
  YAML parser. It reaches the disk only through the port of `core/mcp/kensai_mcp/ports/journey.py`
  handed to it. `mcp_stdio.py` and `server.py` import it.
- `core/mcp/kensai_mcp/domain/journey/journey_reading.py` — `[create]` — reads one project's
  journey from an instance's files (the picked seed's stations, the trail's entries, each open
  station's reached-when) and returns it as data. It takes the picked seed's items through the
  abstraction of `seed_item_reading.py` handed to it, and reads the stations from what that gives:
  an item whose tick is open or ticked is a station, named by its slug, else by its name. It states
  no rule of the item grammar. It reaches the disk only through one port handed to it, and it only
  reads. `server.py` imports it.
- `core/mcp/kensai_mcp/domain/journey/seed_item_reading.py` — `[create]` — what the reader is
  handed to read a seed's items: the abstraction `SeedItems`, which returns the item grammar's
  reading of a seed's text, the record of one item's reading, its tick, name and slug, the three
  ticks an item can have, and the error raised when that reading cannot be had. It holds the
  contract only. The adapter that runs the program that reads the items is in
  `core/mcp/kensai_mcp/adapters/journey.py`, and the program is
  `core/tools/kensai/entrypoints/read_seed_items.py`. It knows nothing of stations or seeds.
  `journey_reading.py` and `core/mcp/kensai_mcp/adapters/journey.py` import it, and `server.py`
  wires the one to the other.
- `core/mcp/kensai_mcp/domain/journey/change_step_reading.py` — `[create]` — reads the steps one
  project's change walk is waiting on from the two state files a change walk is kept in,
  `system/logs/chain-change-<project>-state.json`, the change launcher's, and
  `system/logs/chain-walk-<project>-state.json`, the walk launcher's. It answers from the one whose
  walk has no end, else the one that ended, and from the one started later when both are in the
  same group. It returns them as data, with the file it read, the change that walk carries, and a
  status that names the case it met when no step is waiting. It tells a change walk from another
  kind, and an ended walk from one with no end, the way `chain_board.py` does. It reaches the disk
  only through one port handed to it, and it only reads. `server.py` imports it.
- `core/mcp/kensai_mcp/domain/journey/walk_states_reading.py` — `[create]` — reads the state files
  the launchers keep under `system/logs/` for one project's four kinds of walk, the walk, the change
  walk, the build-idea queue and the product-docs walk, and returns one entry for each, with its
  case, its end as the file records it, its reason and the steps it is on. It tells one kind of walk
  from another by what the file holds, never by its name, the way `chain_board.py` does. It reads
  the walk and change files through `change_step_reading.py`, so the two readings cannot disagree on
  a change walk. It reaches the disk only through one port handed to it, and it only reads.
  `server.py` imports it.
- `core/mcp/kensai_mcp/domain/journey/refine_reports_reading.py` — `[create]` — finds one project's
  refine reports, the `shukuba-refine` reports in its seed folders under
  `system/projects/<project>/journey/nemawashi/` and the `nemawashi-refine` reports in
  `system/projects/<project>/docs/nemawashi-refine/`, and picks the latest by when its content first
  entered the repository's history, which it reads by running `git log`. It returns that report's
  path, its kind and the rows of its `## Next moves` table, each cell as the report writes it. It
  reaches the disk and runs `git` only through two ports handed to it, and it only reads.
  `server.py` imports it.
- `core/mcp/kensai_mcp/domain/journey/journey_moves.py` — `[create]` — the journey moves the server
  can ask for, each a move of `pm`, `principal-pm` or `scrum-master` that a skill's `launcher.md`
  starts. It reads each skill's `**Agent:**` and `**Arguments:**` fields the way the skill launcher
  reads them, from the `launcher.md` the port of `core/mcp/kensai_mcp/ports/journey.py` hands it,
  which `core/mcp/kensai_mcp/adapters/journey.py` finds through `core/tools/skill_path.py`. It
  leaves out a move whose file names another agent or does not read. It judges one call's values
  before the launcher runs, refusing a missing argument and a value the launcher would read as its
  own option. It reaches the disk and runs the launcher only through collaborators handed to it.
  `server.py` imports it.
- `core/mcp/kensai_mcp/domain/journey/owner_launchers.py` — `[create]` — the owner's five launchers
  the server runs, `walk`, `change`, `build-idea`, `product-docs` and `prd-and-finish-line`, as a
  closed list in listing order, and the three ways one is run: a start with the project alone, a
  stop with `--stop` and a preview with `--dry-run`. It judges one call's values before anything
  runs, refusing a root holding a NUL, a project that is not one folder name or begins with `-`, and
  a launcher not on the list. A call that passes runs one program once,
  `<folder>/<name>/launcher.sh` in the launchers folder it is handed, with the instance root as its
  working directory. It holds no message and no protocol text. It runs the program only through the
  port of `core/mcp/kensai_mcp/ports/journey.py` handed to it. `server.py` imports it.
- `core/mcp/kensai_mcp/domain/journey/launcher_call.py` — `[create]` — the ending of one program's
  run: its exit status, the signal that ended it, or why it could not be started, with what it wrote
  to standard output and to standard error, kept apart. It holds the ending only. The port that
  returns it is in `core/mcp/kensai_mcp/ports/journey.py`, and the adapter that runs the program is
  in `core/mcp/kensai_mcp/adapters/journey.py`. It knows nothing of moves or the protocol.
  `server.py`, `journey_moves.py`, `owner_launchers.py`, `core/mcp/kensai_mcp/ports/journey.py` and
  `core/mcp/kensai_mcp/adapters/journey.py` import it.
- `core/mcp/kensai_mcp/domain/journey/instance_root.py` — `[create]` — finds the nearest instance
  root at or above a folder: the folder itself when it is one, else the first folder above it that
  is, else none. It reaches the disk only through the port of
  `core/mcp/kensai_mcp/ports/journey.py` handed to it. `server.py` imports it.
- `core/mcp/kensai_mcp/ports/` — `[create]` — the ports layer. Its `__init__.py` holds a docstring
  only.
- `core/mcp/kensai_mcp/ports/journey.py` — `[create]` — the server's six ports, each a plain class
  that names its methods and holds no logic: the marks of an instance root, which asks of one folder
  whether it is one; the journey's files; a walk's state file; a skill's `launcher.md`; the process
  that runs one program, a launcher or git; and a served skill's files. The abstraction that reads a
  seed's items is not among them: it is in the domain, in `seed_item_reading.py`, as the ending of a
  run is in `launcher_call.py`. It imports nothing that reaches the machine. `instance_root.py`, `journey_reading.py`, `change_step_reading.py`,
  `walk_states_reading.py`, `refine_reports_reading.py`, `journey_moves.py`, `owner_launchers.py`,
  `skill_serving.py` and `core/mcp/kensai_mcp/adapters/journey.py` import it.
- `core/mcp/kensai_mcp/adapters/` — `[create]` — the adapters layer. Its `__init__.py` holds a
  docstring only.
- `core/mcp/kensai_mcp/adapters/journey.py` — `[create]` — answers each port of
  `core/mcp/kensai_mcp/ports/journey.py` from the machine: the disk for the instance-root marks,
  the journey's files, a walk's state file, a skill's `launcher.md` and a served skill's files, each
  a regular file reached through no link and with no second hard link, tested again on every read,
  and a subprocess for the launchers, for git and for the item grammar's reader, the program
  `core/tools/kensai/entrypoints/read_seed_items.py`, which answers the abstraction of
  `seed_item_reading.py`. A folder is an instance root when it holds a file
  `AGENTS.md` and a folder `system/projects/`, so a main checkout, each change worktree of one and a
  satellite each are one, and no folder inside one of them is. `server.py` imports it, and no other
  module does.
- `core/mcp/kensai_mcp/entrypoints/` — `[create]` — the entry layer. Its `__init__.py` holds a
  docstring only, and it holds one package, `kensaiapp/`.
- `core/mcp/kensai_mcp/entrypoints/kensaiapp/` — `[create]` — the server's entry package. Its
  `__init__.py` holds a docstring naming the package's one job and `__version__`, the version the
  server reports, and nothing else.
- `core/mcp/kensai_mcp/entrypoints/kensaiapp/server.py` — `[create]` — the MCP server's main
  module. It offers three reading tools: `read_journey`, which returns a project's journey as data,
  its stations coming from the item grammar's reader, `read_change_step`, which returns the steps a project's change walk is waiting on, and
  `read_walk_states`, which returns where each of a project's four walks stands and the next moves
  of its latest refine report. It also offers one move tool for each move it can ask for on the list
  in `journey_moves.py`, such as `ask_shukuba_retire`. Seven launcher tools run the owner's five
  launchers under `core/launchers/`. `start_walk`, `start_change`, `start_build_idea`,
  `start_product_docs` and `start_prd_and_finish_line` each start one launcher for a project.
  `stop_launcher` runs a named launcher's `--stop`. `preview_launcher` runs a named launcher's
  `--dry-run`, returns what it printed, and starts nothing. Which tools a start lists is fixed when
  the server starts. A start given `--role` with `pm`, `principal-pm` or `scrum-master` lists the
  three reading tools and that seat's move tools, and no launcher tool. A start given any other role
  lists the three reading tools only. A start inside a launched run, which carries the seat stamp
  `KENSAIAPP_SEAT` that `core/tools/seat.py` reads, lists no tool, whatever its role. A start with
  no role and no stamp lists every tool: the three reading tools, the move tools, then the seven
  launcher tools. A call that names a tool the start does not list is refused as a call to a tool
  the server does not hold. A move tool asks `core/launchers/skill/launcher.sh` to start the move
  under the owning seat's agent, and returns `started` or `refused` without waiting for the run. A
  launcher tool runs `<launcher> <project>`, `<launcher> <project> --stop` or `<launcher> <project>
  --dry-run` once, with the instance root as its working directory, and returns as soon as the
  launcher exits, with its exit and what it wrote. `--launcher` replaces the skill launcher, and
  `--launchers-folder` replaces all five of the owner's launchers at once, each then found as
  `<folder>/<name>/launcher.sh`. A call that leaves `instance_root` out answers for the nearest
  instance root at or above the server's working directory, which the server finds once, when it
  starts. It also serves skills through the skills extension: the skills of each role its
  `SERVED_ROLES` names, today the Tech Lead alone, each read from that role's group,
  `skills/<role>/.claude/skills/`. A start given `--role` serves that role's skills when it is a
  served role and none otherwise, a start with no role serves every served role's, and a start under
  the seat stamp serves none. The agent runner is one client of it: before the change chain's plan
  step it starts the server with `--role tech-lead`, withholding the seat stamp, and fetches
  `development-plan` and `ad-hoc-plan`, which the step's run then reads from the runner's copy (§
  Shared-tools layer, the `<CORE>/tools/agent_run.py` entry). A start that serves no skill declares
  no skills extension, and a skill
  left out is named on standard error when the server starts. Its reply to `initialize` and to
  `server/discover` tells a session when to use it. The server's own process writes nothing in any
  journey folder. It is the composition root that wires `journey_reading.py`,
  `change_step_reading.py`, `walk_states_reading.py`, `refine_reports_reading.py`,
  `journey_moves.py`, `owner_launchers.py`, `launcher_call.py`, `seed_item_reading.py`,
  `mcp_stdio.py`, `skill_serving.py`, `instance_root.py`, `core/mcp/kensai_mcp/ports/journey.py` and
  `core/mcp/kensai_mcp/adapters/journey.py` to the process's standard input and output. It builds
  the adapters, and no other module imports one. Its header gives the lines that add the server to a
  session.
- `core/mcp/kensai_mcp/entrypoints/kensaiapp/server_move_descriptions.py` — `[create]` — the
  description of each move tool, kept by the move's skill name, which `server.py` reads when it
  lists the move tools. It holds the words and no logic. `server.py` imports it.
- `core/mcp/conftest.py` — `[create]` — the bootstrap of every pytest run under `core/mcp/`. It puts
  `core/mcp/` and `core/mcp/tests/` first on Python's import path and appends `core/tools/`. It then
  applies, by name, what `core/tools/conftest.py` applies to every test: the guardrail fixtures and
  hooks of `core/tools/testing/pytest_guardrails.py`, the hang-limit guard's collection hook from
  `core/tools/hang_limit_guard.py`, and the session pin and the notifier net from
  `core/tools/testing/suite_fixtures.py`. A run of `core/mcp/` reads its time limit from
  `core/pytest.ini`.
- `core/mcp/tests/` — `[create]` — the journey server's tests, filed by test layer in three folders.
  A test is filed by what it touches while it runs. No test file under it shares a basename with
  another tracked test file, because two test files of one name stop a run with a collection error
  (`core/launchers/test_hang_limit_in_launchers.py`, "two test files of one name stop a run"). Where
  one subject's tests fall in more than one layer, the file in the lowest layer is named
  `test_<subject>.py`, and a file in a higher layer is named `test_<subject>_integration.py` or
  `test_<subject>_e2e.py`.
- `core/mcp/tests/server_test_support.py` — `[create]` — what the server's test files share: every
  path a test needs, derived once from the package's and this module's own place, and every helper
  and fixture more than one test file uses. A helper only one test file uses stays in that file. It
  holds no test.
- `core/mcp/tests/server_path_check_support.py` — `[create]` — what the server's path check needs:
  what a path is in a passage of the server's header and files, and where it is looked for, so that
  each path they name is found in the tree, made at run time, or dead. It holds no test, and the
  tests of the path check import it.
- `core/mcp/tests/unit/` — `[create]` — layer 1: the tests that touch nothing real, as
  `core/doctrine/engineering/testing_doctrine.md` § *A unit test hands its unit fakes and touches
  nothing real* states it. `uv run --locked pytest core/mcp/tests/unit/` runs this layer alone.
- `core/mcp/tests/integration/` — `[create]` — layer 2: the tests that touch something real, the
  repository's own files and git among them, without starting the server as its own process.
- `core/mcp/tests/e2e/` — `[create]` — layer 5: the tests whose subject is the server started from
  its start file as its own process and spoken to over stdio. Among them, one test runs each of the
  four add lines of the server's header as written, and each start answers `initialize` and lists
  the tools.
- `core/mcp/CHANGELOG.md` — `[create]` — what changed in `core/mcp/` for a user of a fresh clone,
  in the shape `core/templates/product-templates/changelog_template.md` fixes (§ 3 Product, *The
  changelog — one file per product path records what changed for a user of a fresh clone*).

### Owner-run launcher folder — `core/launchers/`, sibling of `core/tools/`

`[create]` — a per-launcher folder for an owner-run launcher that carries its own nested test file.
**This is the destination for every owner-run launcher but one**; the flat `core/tools/launch-*.sh`
set above is the not-yet-migrated remainder, moving here incrementally, one launcher at a time
(owner decision, 2026-07-27). The one owner-run launcher that left this folder is the
product-skeleton launcher, now `core/tools/kensai/entrypoints/product-skeleton/launcher.sh`
(§ Shared-tools layer), which moved by rule 1 of `core/tools/unmoved_modules.md`. Sibling of
`core/tools/`, not nested inside it: `core/tools/` is system-called machinery (a kensaiapp element
calls it), while a launcher here is owner-run (the owner invokes it directly) — the two are
separate homes under `core/`. Audit enumerates these paths; Init auto-creation follows the same
later-increment posture as the `.claude/` layer.

Each folder is `core/launchers/<identity>/` holding `launcher.sh` (the script itself is named for its
role, the folder carries the identity). Its contract-test suite is filed in its layer's folder under
`core/launchers/tests/` (the Python packet's `layout.md` § *Two trees*), and a suite still beside its
launcher moves there as that section says.

**The folder name is the bare identity — no `launch-` prefix** (owner decision, 2026-07-28). The parent
folder already says these are launchers, so the prefix only restates it: `core/launchers/cold-read/`, not
`core/launchers/launch-cold-read/`. This is **forward-only**. The two folders that still predate the
decision — `launch-eval-fix/` and `launch-skill-evals/` — keep their names until someone chooses to
rename them; the inconsistency on disk is a migration in progress, not a mistake to copy. A new or
relocated launcher takes the bare form.

**Test-file names must be globally unique, which the role-naming rule cannot give them.** `test_launcher.py`
works for exactly one folder: pytest imports test modules by basename, so a second `test_launcher.py`
anywhere under `core/launchers/` aborts the whole run with `import file mismatch` before a single test
executes (measured 2026-07-28, adding a second one). There is no pytest config in this repo to change that,
so the test file is named for its identity — `test_ratify.py` — while the launcher is named for its role.
The generic name is now unused, and it stays unused: whichever folder took it would silently forbid it
to every other, so each suite is named for its identity instead.

A launcher reaches shared machinery through `CORE_DIR` — resolved from the launcher's own location (a
prefix strip at the `/launchers/` boundary, not a fixed number of parent steps), so the same expression
reaches `<CORE>/tools/watch_agent.py` correctly from `core/launchers/<identity>/` and from any depth
below `core/launchers/`. A move between depths changes no path at all —
the failure mode this used to name (a wrong default leaving the watcher unspawned while the launch still
succeeds, so only the absent completion notification shows it) is what the depth-independent resolution
exists to close. `core/launchers/tests/e2e/test_core_resolution.py` pins it as a cross-launcher contract; each
launcher's own suite additionally pins its own default with a test that unsets the watcher env override
on purpose.

**Every launcher enters the pin first, through `<CORE>/tools/pin_run.sh`.** Right after resolving
`CORE_DIR`, before reading any other argument, a launcher sources that library and calls one of its
two entries. Every launcher but `build-idea` calls `pin_enter`. It either finds itself already inside
a pin, inherits one from `KENSAIAPP_PIN` (when that pin's own source is this host), or makes a fresh
one of the host as it stands (`core/tools/pin.py`) — then, if the running script is not already the
pin's own copy, re-execs into it. `build-idea` alone calls `pin_enter_renewing`, which follows the
same rules except at the two points where `pin_enter` would inherit a pin. There it first asks `core/tools/pin_host_changed.py` whether the pin's source host has changed, and
when that host's `core/`, `.claude/` or `skills/` trees, or the `.python-version`, `pyproject.toml`
or `uv.lock` at its root, differ from the pin's copies — "differ" as that file defines it — it takes a
new pin of the host instead. A run started either way keeps the version it started on: a live edit to
those trees or those three files made after the launch has already copied them cannot reach it. A launcher the run itself starts through `pin_enter` inherits the run's pin rather than making its
own; a `build-idea` it starts takes a new pin when the host has changed.
Once the pin is decided, both entries run the start-of-run list, `pin_start_checks` in the same file, once per launch: in the pin's own copy after a re-exec, or in the host's copy on a `--dry-run` return that makes no pin. The list runs before the launcher reads its other arguments, so a stop leaves through the `|| exit $?` on the launcher's own entry call before any agent starts or anything is written into a product. Its one check today is the Behave check. For a launch that names a project, the check reads the `**Behave:**` line of that project's card and never writes to the card. A card that has not made the call stops the launch with status `1` and a message naming the Principal Architect's `product-architecture` run. A `behave` card over a product folder that holds nothing named `.behave` installs the Behave starter there and commits it on `main`, and one over a `.behave` holding a path its work tree has not committed, or a commit git refuses, stops the launch with status `1` (§ *Templates layer*). A `product-card`, `product-docs` or `prd-and-finish-line` launch is never checked, because the call is made in those runs (the owner's ruling, 2026-11-10). Nor is a `companion-self-answer` or `product-skeleton` launch for the project that such a launch named, which takes the exemption through `KENSAIAPP_DEFINITION_RUN`. The header of `core/tools/pin_run.sh` owns which launches name a project, the check's other cases and the launches it skips, and `core/tools/tests/integration/test_start_checks.py` holds that list of launches to every launcher's own usage. The Claude adapter
(`core/tools/agent_run.py`) then carries that pin into the `claude` process it builds — a plugin
linking the flat skills, the instance's own skills and every workflow, plus only the skill groups
the run is granted, and merged settings whose hooks point into the pin. A launcher grants the skill
it starts (`--grant-skill`), and the grant follows each granted skill's `depends-on:` into the
groups that names, so a Claude run needs no group `--add-dir` to see its skill and sees no other
group's. Every other Codex run still reaches a grouped skill's group with its own `--add-dir`, read
off where the skill lives. The change chain's plan step is the one exception on both paths: its run
is given `development-plan` and `ad-hoc-plan` from the copy the agent runner fetched from the
journey server, on Claude through a plugin of the run's own that links every other skill the grant's
plugin links, and on Codex as the selected `SKILL.md` with no group `--add-dir` (§ Shared-tools
layer, the `<CORE>/tools/agent_run.py` entry).

A launcher that reads anything else under `<CORE>` — a prompt, a lens, a doctrine file — has a **second**
path to rewrite, and that one is *not* silent: it is guarded and dies loudly on the first invocation. The
watcher path is the one a migration can get wrong without noticing; both still have to be walked.

- `core/launchers/tests/e2e/test_core_resolution.py` — `[create]` — the cross-launcher contract suite, at the
  root of `core/launchers/` beside `conftest.py` rather than inside a launcher folder, because it
  asserts a property of the *set* — every `launcher.sh` in either launcher home,
  `core/launchers/` and `core/tools/kensai/entrypoints/`, and the `CORE_DIR` resolution mechanism
  itself over a synthetic tree — never the behaviour of one launcher. Pins: no file under
  `core/launchers` or under a launcher folder outside it reaches `core/tools/` by counting folders;
  every `launcher.sh` derives `CORE_DIR` by the one sanctioned expression of its home, which strips
  at `/launchers/` in the first and at `/tools/kensai/` in the second; a launcher nested a level
  below its siblings resolves the same `<CORE>` a flat one does and spawns the real watcher with
  its override unset; every launcher refuses, before it reads `<CORE>`, when its home's boundary
  gave none, and one with no `launchers/` ancestor at all refuses loudly rather than guessing. Its
  basename is globally unique, per the naming rule below.
- `core/launchers/cold-read/launcher.sh` — `[create]` — one command opens the blind cold reads over a
  skill's producing stack, and stops: reads the skill's `stack.json` through
  `<CORE>/tools/coldread/manifest.py` and builds N+1 FIXED `claude --bg` prompts
  (`--agent kensaiapp-auditor`) — one blind reader per substance file plus, when there is more than
  one, a seam reader over the whole set — then detaches one completion watcher per run through the
  shared home (`<CORE>/tools/detach_watcher.sh`, called once per reader; the watcher it spawns is
  `<CORE>/tools/watch_agent.py`, and both are reached via `CORE_DIR`, resolved from this folder's own
  location). It is the
  fan-out caller that home's contract is written for: it collects each spawn's published identity
  pair and runs **one** keep-awake poller over the set, so it passes no `--keep-awake` of its own. Carries the
  bare-identity folder name per the 2026-07-28 decision; no fixing, no loop, no `--outcome`/`--wait`,
  because it is the whole of move 1 in `<CORE>/doctrine/kaizen/skills.md` § Running the cold-read and
  the fixing there is the owner's. Same
  core-shared contract as its neighbours (`--instance-root` defaults to `$PWD`, `KENSAIAPP_NOTIFIER`
  for the notifier); invoked `<CORE>/launchers/cold-read/launcher.sh <skill> --project <project>` from
  the instance root.
- `core/launchers/tests/e2e/test_cold_read_*.py` — `[create]` — its contract-test suite, in the launchers' layer folder, four files, with the stubs, helpers and `run` fixture they share in `test_cold_read_support.py` beside them. Named for the identity rather than `test_launcher.py`, per the uniqueness rule above.
- `core/launchers/launch-eval-fix/launcher.sh` · `core/launchers/launch-skill-evals/launcher.sh` —
  `[create]` — the eval-fix and skill-evals run launchers. Both carry the `launch-` prefix and are the
  two predating folders named above.
- `core/launchers/companion-self-answer/launcher.sh` — `[create]` — the run launcher for the
  **posture-neutral** `companion-self-answer` skill. **Built, deleted, rebuilt**: a first
  version took a bare `<target>` and addressed it like `experience-visual` — an instance rather
  than a product — and could not reach a satellite living elsewhere, could not take this
  instance's own `<satellite>/<project>` addressing, and could not name which companion to
  answer at all; the owner deleted it whole (`b68d56de`). This version takes
  **`<project> <document>`** instead — `product-fdr`'s own address shape, not
  `experience-visual`'s — resolving the project card and its `Product path:` exactly as every
  `product-*` sibling does, and deriving the pair from `<document>` with **no list of documents
  anywhere in the file**: `<document>` is matched case-insensitively against a **directory entry**
  in one of the project's two document homes — the product's `docs/` and
  `system/projects/<project>/`, where the finish line lives — and used at the case that **file** carries —
  `document` = the matched `<home>/*.md`, `companion` = `<that stem>_open_issues.md` beside it. The
  home is whichever holds the document or its companion; a name found in both is refused rather than
  guessed. The case is read and never
  composed, because six of the seven documents are upper-case on disk and the FDR alone is lower
  (`skills/principal-pm/.claude/skills/product-fdr/SKILL.md`, "The three names are lowercase"), so no casing rule is right for all
  seven and any that tried would need the list this file may not hold.
  Only a name with neither the document nor its companion, in either home, is refused; a companion
  standing alone and a missing companion both launch, and the skill's own Step 1 is what a missing
  companion means for its run.
  Unlike every launcher above, it builds no FIXED `--agent` — **the seat is resolved per run,
  from the companion the run will answer**, never mapped from a table. It reads that companion's
  `re-run \`<skill>\`` line, and reads THAT skill's own launcher's `--agent` value — its
  bare-identity folder first, then the fixed prompt-literal grep the skill's own Step 6 names for
  a folder that does not carry the bare name. No companion, no re-run line, no launcher for the
  named skill, or a seat whose agent file is not on disk — all four fall back to a seatless session
  rather than a halt; the fourth also
  tells the run, in its own fixed prompt, which seat it could not take. **The run's model is the
  producer's:** the `**Model:**` of the `intelligence/<provider>.md` of the skill that `re-run` line
  names, resolved through `run_intelligence.py` and passed as `--model` on every provider, at `--effort high`
  whatever that file's effort says. A producer that cannot be derived, or has no `intelligence/`
  folder, launches with no `--model`; a folder with no file for the provider is refused naming the
  path. No run is ever given a fallback model. Two env overrides
  beyond the usual watcher/notifier pair — `LAUNCH_COMPANION_SELF_ANSWER_LAUNCHERS_DIR` /
  `LAUNCH_COMPANION_SELF_ANSWER_AGENT_GROUPS_DIR` — make seat resolution provable on a fixture tree, never the live
  `core/launchers/` or the host's skill groups. Passes **`--reporter companion-self-answer`**, which
  reads the run's own report file — the highest-numbered `*_self_answer_<N>.md` beside the
  companion, in `self_answer_report_template.md`'s shape — and **`--artifact-path` set to the root
  the reporter globs document homes under** — the resolved product path for a document in its
  `docs/`, the instance root for one in `system/projects/<project>/` — never the companion's own
  file. Provider selection is `--provider claude|codex|gemini|hf|ollama`, then `KENSAIAPP_AGENT_PROVIDER`, else the launcher's `launchers.companion-self-answer` entry in the instance's `.providers.toml`, else a refusal. Every provider's run goes through `core/tools/agent_run.py` and `core/tools/detach_process_watcher.sh`. Claude is launched as a detached `claude --print` run under the resolved seat's `--agent`, and Codex with explicit agent/skill instructions. Every run carries the reporter, document stem, artifact root, completion hook and keep-awake binding. An `hf` run is that same Claude run, aimed at Hugging Face's router, and it is refused before anything spawns when `~/.env` holds no non-empty `HF_TOKEN`. An `ollama` run is that same Claude run, aimed at the local Ollama server, and it is refused before anything spawns when that server does not answer. Same core-shared contract as its neighbours
  (`--instance-root` overrides the instance root, `KENSAIAPP_NOTIFIER` for the notifier);
  invoked `<CORE>/launchers/companion-self-answer/launcher.sh <project> <document>` from the
  instance root. Rebuilt 2026-08-30 under the same bare-identity name v1 held before its
  deletion — no relocation, so no provenance sentence.
- `core/launchers/tests/e2e/test_companion_self_answer.py` — `[create]` — its
  contract-test suite in the end-to-end layer. Named for the identity rather than
  `test_launcher.py`, per the uniqueness rule above. Pins the `<project> <document>` resolution
  (both positionals required, an unknown flag / trailing prose refused, the `Product path:` line
  read through its trailing HTML comment, external-vs-internal `--add-dir`, the document
  resolved at the case the file carries in both directions — an upper-case argument against the
  lower-case FDR and a lower-case one against an upper-case `PRD.md` — with the derivation
  proven on a name the fixture invents, a missing document refused and a missing companion only
  reported) and `--instance-root`, the fixed prompt on a
  real launch (never paired only with `--dry-run`), the `--reporter` value asserted against the
  real `REGISTRY` in `core/tools/reporters.py`, `--artifact-path` equal to the resolved product
  path, the watcher's CORE_DIR-resolved default-path with the override deliberately
  unset, and all four seat-resolution outcomes — plus a seat grep that does not misread an
  `--agent` mentioned only in a comment — on a fixture tree.
- `core/launchers/product-docs/launcher.sh` — `[create]` — the entry command for a product's whole
  document chain: the spine literal `"PRD,FINISH_LINE,SRS,UXD,DESIGN,CONTENT,SDD,FDR,ADR,NFDR"` — both
  tiers, so a companion opened on either is swept by one walk — and the name literal `"product"`;
  every producer runs through `core/launchers/skill/launcher.sh` (the owner's ruling,
  2026-09-17), which is the engine's rule, not a flag this launcher passes. It resolves `<project>` and
  its `Product path:`, resolves `KENSAIAPP_NOTIFIER` here and passes it to the engine as a parameter,
  and hands `--keep-awake` down to every launcher the walk runs rather than holding a caffeinate of its
  own. `--provider claude|codex|gemini|hf|ollama`, or an exported `KENSAIAPP_AGENT_PROVIDER`, **forces** every
  round onto one provider and is handed to the engine, which keeps it on the walk's state; with
  neither, each document runs on the provider the instance's `.providers.toml` names for it, and a start
  whose file lacks an entry is refused by name, never defaulted — the rule is
  `core/tools/providers.py`. Its state is
  `system/logs/chain-<project>-state.json`, one walk per project. It replaced
  `chain-definition` and `chain-foundation`, one spine per tier, on 2026-09-17. `--on-end <command>`
  takes the next argument as its value and is carried to the engine, which runs it when the walk
  ends; `build-idea` uses it to be told when a sweep it started is over. Same bare-identity folder
  name, invoked
  `<CORE>/launchers/product-docs/launcher.sh <project> [--provider claude|codex|gemini|hf|ollama] [--on-end <command>] [--dry-run] [--keep-awake]`
  or `<CORE>/launchers/product-docs/launcher.sh <project> --stop` from the instance root.
- `core/launchers/tests/e2e/test_product_docs.py` — `[create]` — its
  end-to-end suite. Pins the guards, the four `Product path:` forms, the `--start` invocation's
  required arguments, the notifier layering, `--dry-run` and `--keep-awake`; the spine literal
  reaching the engine as argv, committed in the script, and holding every document in `chain.py`'s
  registry, upstream first; that every skill the walk starts resolves to a
  `launcher.md` taking `<project>`; and explicit and environment-selected provider propagation.
- `core/launchers/prd-and-finish-line/launcher.sh` — `[create]` — the entry command for a walk over a
  project's PRD and then its finish line, so a freshly stamped project can be taken to its finish line without
  the walk running on into the SRS. It carries the spine literal `"PRD,FINISH_LINE"` and the chain-name
  literal `"finish-line"`. The engine builds the stop command it prints from the name a live walk
  recorded, through its table of launcher folders (`core/tools/chain.py` `LAUNCHERS`), so the
  folder and the chain name are tied there rather than by spelling. It hands the engine the state `system/logs/chain-<project>-state.json`, the
  same file `product-docs` hands it, so the two share one walk per project. Neither starts over
  the other's live walk, and either one's `--stop` ends whichever walk is live. A
  `## Launchers owed` bullet naming a document outside the spine is still walked, by the engine's
  rule. In everything else it is `product-docs/launcher.sh` with its own spine and chain name: the
  same guards, the same `Product path:` resolution, `KENSAIAPP_NOTIFIER` passed to the engine as a
  parameter, and the same `--provider`, `--on-end`, `--dry-run` and `--keep-awake`. Same
  bare-identity folder name, invoked
  `<CORE>/launchers/prd-and-finish-line/launcher.sh <project> [--provider claude|codex|gemini|hf|ollama] [--on-end <command>] [--dry-run] [--keep-awake]`
  or `<CORE>/launchers/prd-and-finish-line/launcher.sh <project> --stop` from the instance root.
- `core/launchers/tests/e2e/test_prd_and_finish_line.py` — `[create]` — its
  end-to-end suite. It drives the real `launcher.sh` against a stub engine that records its argv,
  and never starts the real engine. It pins the spine literal and the chain-name literal three ways
  each: reaching the engine as argv, committed in the script, and unchanged by an exported
  environment value. It also pins that both spine documents are ones the engine knows and that each
  one's producing skill resolves to a `launcher.md` taking `<project>`, and that the folder name and
  the chain name give the stop command the engine prints. Beyond those it pins the shared state
  path, the four start lines, every refusal, the flags in any order, `--stop` standing alone, this
  bullet pair's place in this section, and the `core/tools/chain.py` bullet naming both entry
  commands.
- `core/launchers/change/launcher.sh` — `[create]` — the entry command for the
  change pipeline, walked as a chain of step launchers. It replaced the Workflow
  (`.claude/workflows/development.js`, deleted 2026-09-18): it resolves `<project>` and its
  `Product path:` the way its chain siblings do and hands the walk to
  `core/tools/chain_development.py --start`. **It passes no spine and no chain name** — the
  pipeline is one fixed sequence with an audit fan-out inside it, so the step table is the engine's
  own literal — and keeps its own state file, `system/logs/chain-change-<project>-state.json`,
  apart from the `chain-<project>-state.json` its siblings share. It spawns no model itself: every
  step's run is started by `core/launchers/skill/launcher.sh`, which detaches that run's watcher,
  holds its `--keep-awake` and tags it, so this script carries no `caffeinate` and no
  `run_telemetry` call. `KENSAIAPP_NOTIFIER` is resolved here and passed as `--notifier`. Its
  `--dry-run` asks the engine's `--describe` first and names the change and the entry step before
  the command it would run, or fails with the reason a start would be refused, so a dry run never
  reports a walk the real start turns away. Same
  bare-identity folder name, invoked
  `<CORE>/launchers/change/launcher.sh <project> [--provider claude|codex|gemini|hf|ollama] [--dry-run] [--keep-awake]`
  or `<CORE>/launchers/change/launcher.sh <project> --stop` from the instance root.
  `--provider` is the same force `walk` takes, below; its
  `--dry-run` names the provider each step would run on.
- `core/launchers/tests/e2e/test_change.py` — `[create]` — its
  contract-test suite in the end-to-end layer, named for the identity per the uniqueness rule
  above. The engine's own suite is `core/tools/test_chain_development.py`, a different basename.
  Pins the guards, the four `Product path:` forms, every `--start` flag the engine requires with its
  resolved value, the state file being its own, no `--spine` and no `--chain-name`, the notifier
  layering with no real notifier invoked, `--dry-run` calling `--describe` and never `--start`,
  naming the change and the entry step, failing on a refused describe, and printing the exact argv,
  `--keep-awake`, and the absence of any `claude` spawn, `caffeinate` or `run_telemetry` call. The
  engine is stubbed throughout; its decisions are `core/tools/test_chain_development.py`'s.
- `core/launchers/walk/launcher.sh` — `[create]` — the entry command for a change unit's
  whole life, from the picked seed's route to the seal that lands it on `main` and the
  `shukuba-refine` run that re-reads the route after it: the same walk `change` makes,
  entered five steps earlier — the route's cut, blind review and fold (`stations-from-seed`,
  `stations-blind-review`, `stations-from-seed`), `shukuba-open` and `tobiishi-open` — which that
  command requires a caller to have run by hand. Started on a project whose last unit is sealed and not yet refined, it
  enters at the refine. It resolves `<project>` and its `Product
  path:` the way its chain siblings do and hands the walk to the **same engine**,
  `core/tools/chain_development.py --start`, naming the table with `--steps walk` — a literal
  here, like `product-docs`'s spine, so a caller reaches into no step table. A second engine would
  be a third copy of the state store, the live-walk refusal, the launch environment and the shim
  write. It keeps its own state file, `system/logs/chain-walk-<project>-state.json`, apart from
  both siblings', because one state file **is** one walk and this one has to run beside them. It
  spawns no model itself, and `KENSAIAPP_NOTIFIER` is resolved here and passed as `--notifier`,
  both as its sibling does. **Every start reads the card's `**Definition:**` line and runs the
  definition walk it names before the walk, never in its place.** `full` runs the project's
  `product-docs` walk and `prd-and-finish-line` its `prd-and-finish-line` walk, each through that sibling's own
  launcher, so each spine stays written in one place. `none` runs no definition walk, and the start
  is the walk alone, as it was before the line existed. The value is the text after the
  bold label on the card's one line beginning exactly `**Definition:**`, up to any `<!--` comment.
  No flag and no environment variable sets it, and `Type:` is never read for it. A card with no such
  line, a value other than exactly `full`, `prd-and-finish-line` or `none`, and a card carrying the line
  twice are each refused before anything starts, with one line on stderr naming the card and an
  exit code of 1. No value is ever assumed, by the owner's ruling of 2026-10-05. A start prints
  `definition=<value>` after its `product path=` line. Under `full` and `prd-and-finish-line` the sibling
  launcher is handed an `--on-end` naming this launcher's end-hook form,
  `<CORE>/launchers/walk/launcher.sh <project> --after-definition <token> --definition-ended <end>`,
  and the walk is started from there only when the definition walk ended `settled` or
  `left_for_the_owner`, the two ends of a walk that walked its whole spine. Every other end, and a
  refused definition start, starts no walk, and a refused start exits non-zero with the
  sibling's refusal on its stderr. Before the sibling launcher runs, the start writes a
  **pending-launch record**, `system/logs/chain-walk-<project>-pending.<token>`, one per launch.
  It holds the product path, the provider force, `--keep-awake`, `--context-cap` and the notifier,
  and the end hook rebuilds from it the walk the same launch would have started under
  `none`. Three things remove a record, and nothing else does: the launch when its definition start
  is refused, the end hook, which claims it once, and `--stop`, which removes every record of the
  project. `--provider` and `--keep-awake` reach the definition walk, and `--context-cap` does
  not. Its `--dry-run` asks `--describe` first and is answered by the **entry
  step**, not the key: a walk that has not reached `tobiishi-open` has none, and prints
  `change=(none yet)`. A dry run starts no definition walk. Nothing but the project is named to
  it — the station and the change are read off the disk — so starting it again after a stop
  continues rather than restarts. **Its walk's end starts `build-idea`**: the launcher always hands
  the engine an `--on-end` naming `<CORE>/launchers/build-idea/launcher.sh <project> --chain-ended`,
  each word quoted so a core path holding a space survives, and the engine appends its end value.
  `--provider claude|codex|gemini|hf|ollama`, or an exported `KENSAIAPP_AGENT_PROVIDER`, **forces** every
  step onto one provider: it is handed to the engine, kept on the walk's state, set on every step's
  run, and carried to that ending `build-idea` command. With neither, each step runs on the
  provider the instance's `.providers.toml` names for it, a start whose file lacks an entry is refused
  by name, never defaulted, and the ending command carries no provider — the rule is
  `core/tools/providers.py`. Its `--dry-run` names the provider each step would run on. A
  `--stop` is never refused over the `Definition:` line, and it does not stop a definition walk.
  Same bare-identity folder name, invoked
  `<CORE>/launchers/walk/launcher.sh <project> [--provider claude|codex|gemini|hf|ollama] [--dry-run] [--keep-awake] [--context-cap <tokens>]`
  or `<CORE>/launchers/walk/launcher.sh <project> --stop` from the instance root.
- `core/launchers/tests/e2e/test_walk.py` — `[create]` — its contract-test
  suite in the end-to-end layer, named for the identity per the uniqueness rule above. Pins the
  guards, the `Product path:` forms, every `--start` flag with
  its resolved value, the state file being neither sibling's, `--steps walk` with still no
  `--spine`, the notifier layering with no real notifier invoked, and the dry run — asking
  `--describe` and never `--start`, naming the change and the entry step, printing `(none yet)`
  where there is no key yet, refusing an exit 0 that names no entry step, and failing on a refused
  describe. It also pins the `--on-end` naming `build-idea`, including a core path with a space in
  it, plus explicit and environment-selected provider propagation. **It pins the `Definition:`
  line**: only the bold label at line start is read, and its `<!--` comment is stripped. The three
  refusals each give their exact line on a start and on a dry run, with no engine asked anything,
  and no flag or environment variable stands in for a missing line. The `definition=` line follows
  `product path=`. `none` starts the walk exactly as before. `full` and `prd-and-finish-line` start
  their sibling's walk with its spine and an `--on-end` naming the end-hook form, and the walk's
  own walk does not start at launch. `--provider` and `--keep-awake` reach the definition walk, and
  `--context-cap` does not. The end hook starts the walk, with the same argv a `none` start
  gives it, only on `settled` and `left_for_the_owner`. Every other end, including one not known
  here, starts nothing and exits 0. A refused definition start exits non-zero with the refusal on
  stderr. The suite also pins the pending-launch record's three removers, one launch's refusal
  leaving another launch's record in place, a stop during a definition walk keeping the walk
  from starting, a token holding `/` or `..` refused before any file is read, and a card built from
  `core/templates/project_template.md` being accepted. The definition launchers run for real
  against a stubbed definition engine. The change engine is stubbed throughout, except in the one
  test that drops its override to prove the default engine path answers.
- `core/launchers/build-idea/launcher.sh` — `[create]` — the owner's command for the moves a
  `shukuba-refine` report leaves owed: it reads the report's `## Next moves` table and runs it as a
  queue, each row starting when the earlier rows its After cell names have **landed** — read off the
  disk, never off a launcher's exit, because every launcher backgrounds its run and returns at once.
  The report is the sealed unit's (`contexts/CONTEXT_PM.md` names it) or the `<unit-key>` it is
  given, found as `<key>_report.md` in a seed folder; nothing edits that report, and the queue's
  progress is its own state file, `system/logs/build-idea-<project>-state.json`, one queue per
  project. It resolves `<project>` and hands the queue to `core/tools/build_idea.py --start`,
  resolving `KENSAIAPP_NOTIFIER` here and passing it as `--notifier`. It spawns no model, holds no
  caffeinate and declares no completion-watch library: every row's launcher owns its own run.
  `--provider claude|codex|gemini|hf|ollama`, or an exported `KENSAIAPP_AGENT_PROVIDER`, **forces** every
  queued row and nested chain onto one provider; with neither, a skill row runs on the provider
  the instance's `.providers.toml` names for it (a start whose file lacks an entry is refused by name,
  never defaulted) and a nested chain runs each of its steps on its own — the rule is
  `core/tools/providers.py`. Every start states the force, a resume included. Its
  `--dry-run` asks the engine's `--describe` and prints each row with its After and its command.
  `--chain-ended <end>` is what a `walk`'s end passes — `sealed` starts the queue as the
  hook's own start, anything else prints that nothing was started and exits 0. Its `--stop` contract
  is stated in `core/launchers/build-idea/launcher.sh` § USAGE.
  Same bare-identity folder name, invoked
  `<CORE>/launchers/build-idea/launcher.sh <project> [<unit-key>] [--provider claude|codex|gemini|hf|ollama] [--dry-run] [--keep-awake] [--context-cap <tokens>] [--chain-ended <end>]`
  or `<CORE>/launchers/build-idea/launcher.sh <project> --stop` from the instance root.
- `core/launchers/tests/e2e/test_build_idea_launcher.py` — `[create]` — its contract-test suite,
  in the launchers' layer folder. **Named `test_build_idea_launcher.py`, not for its identity**, on the
  uniqueness rule above: `core/tools/test_build_idea.py` already holds `test_build_idea.py`, and
  pytest imports test modules by basename. Pins the guards, the `--start` flags with their resolved
  values, an optional unit key and a second positional dying, the notifier layering with no real
  notifier invoked, `--keep-awake`, provider propagation, the dry run asking `--describe` and never `--start`,
  `--chain-ended` starting the queue only on `sealed`, `--stop` and its refusals, and the absence of
  any `claude` spawn, `caffeinate` or `run_telemetry` call. The engine is stubbed for those. The
  end-to-end tests run the real launcher and the real engine over a synthetic core whose `skill`,
  `product-docs` and `walk` launchers are stubs that record their argv: the station's six —
  After order, a retire row ending the loop, a halt ending it, a failed row ending it, a row with no
  launcher named and skipped, and the report byte-identical after a run — and the stop's two, a stop
  then a chain end starting nothing and a plain start after a stop resuming what is still owed.
- `core/launchers/product-card/launcher.sh` — `[create]` — the owner's one move after the foundation
  step settles: the **card half** (the `product-card` skill in Principal PM posture, writing the
  card's architecture-determined fields and the product's `README.md`) and then the **skeleton half**
  (`core/tools/kensai/entrypoints/product-skeleton/launcher.sh`), in that order. Takes a project name — a bare word;
  a path is refused. **It is the one launcher here that waits.** Every sibling fires `claude --bg`
  and exits in about a second behind a completion watcher; this one runs `claude -p` in the
  foreground and blocks, because `product-skeleton` reads `Languages:` and `Language roots:` off the
  card the first half writes — a backgrounded first half means the second runs against the card as
  it stood before. Two consequences follow and are the reason the divergence is cheap: it carries no
  watcher and no notifier (nothing outlives the script to report on), and its `--keep-awake` is the
  wrapper form `core/tools/test_keep_awake_binding.py` names as its one deliberate exemption, so
  neither fleet-wide guard reaches this file. The skeleton half **dry-runs first** and a dry run
  with nothing to create ends the run reported rather than re-invoked — the owner's *run the
  skeleton only where there is none*, 2026-09-05, held as a report because `product-skeleton`
  already never overwrites and leaves a built frame whole. An unknown argument is refused rather than ignored, which the siblings'
  default-less `case` does not do.
- `core/launchers/tests/e2e/test_product_card.py` — `[create]` — its end-to-end suite, named by
  § Owner-run launcher folder's naming rule. A fake `claude` on `PATH` and a
  stub skeleton launcher reached through `LAUNCH_PRODUCT_CARD_SKELETON`, both recording argv, so
  the order and the already-framed skip are asserted on invocation counts rather than on a disk that
  looks the same either way. No case pays for a model run.
- `core/launchers/skill/launcher.sh` — `[create]` — the **general** launcher: one file for every skill
  that declares an unattended launch, naming none of them. Takes `<skill> [<argument>...]`, resolves
  the skill's directory through `core/tools/skill_path.py`, and reads that directory's `launcher.md`
  (§ *Skills — vendored skill definitions*) for what differs per skill — `**Agent:**`,
  `**Arguments:**`, the fixed
  `**Prompt:**`, and the optional `**Reporter:**` with the `**Reads:**` it needs (`product`, `project` or `instance`), the optional `**Requires:**` naming the programs the run cannot do without, and the optional `**Settings:**` naming `NAME={argument}` tokens, each given to the run as an environment variable when the caller supplied its argument. Every run carries `KENSAIAPP_PHASE_LEDGER`, a file beside its run log named by the log's path with `.jsonl` replaced by `.phases.jsonl`; `launcher.sh` sources `core/tools/kensai/entrypoints/skill_launch/declaration.sh` and `render.sh` for the reading of the declaration and the rendering of the prompt and settings. The file's grammar, and what an argument
  name means (`project` resolves a project and grants its product best-effort, `*path` must exist,
  `reason` is bounded free text for a quoted prompt value, anything else is a bare word), are stated once in this launcher's header. The model and effort a run goes at are
  not in `launcher.md` — a `**Model:**` or `**Effort:**` line there is a declaration defect — but in
  the skill's `intelligence/<provider>.md`, resolved through `core/tools/run_intelligence.py`: its model is
  passed as `--model` and its effort, when declared, as `--effort`, on every provider; a skill with
  no `intelligence/` folder launches on the provider's default; a folder with no file for the
  provider is refused naming the missing path. A defect in `launcher.md`
  is refused naming that file, and a malformed call is refused, both before anything spawns. Everything
  else is the fleet's shape: `CORE_DIR` by the sanctioned expression, `run_telemetry` with
  `skill=`/`project=`, and `--dry-run`. The provider is `--provider`, else `KENSAIAPP_AGENT_PROVIDER`, else the launcher's `launchers.skill` entry in the instance's `.providers.toml`, else a refusal; on Claude the run is a detached
  `claude --print` process `agent_run.py` starts, with `--settings`, and its completion watch runs
  through `core/tools/detach_process_watcher.sh` with `KENSAIAPP_NOTIFIER` and the declared reporter handed what it
  reads as `--artifact-path` — `generic` when a declaration names none, and a best-effort fall back to
  `generic`, with a warning, when the path it reads is not there. The message's
  label is `<instance> · <project> · <skill>` — the instance being the folder name of the git
  checkout the launch runs in (for a worktree, the checkout it was cut from), else the instance
  root's folder name, and the project left out when the run takes none. A skill resolved under `skills/<group>/` has that group
  granted with `--add-dir` on the Codex path, read off where the skill lives rather than off
  `**Agent:**`, because a grouped skill is hidden from a session at startup; a flat skill gains no
  flag there either. On the Claude path a grouped skill's group reaches the run through the pin's
  plugin instead ("Every launcher enters the pin first", above), and the launcher passes no group
  `--add-dir` at all. The change chain's plan step is the exception on both paths (THE PLAN STEP'S
  SERVED SKILLS). `--provider hf` is the Claude run, aimed at Hugging Face's router, and it is refused before anything spawns when `~/.env` holds no non-empty `HF_TOKEN`. `--provider ollama` is the Claude run, aimed at the local Ollama server, and it is refused before anything spawns when that server does not answer. `--provider codex`
  is the first parallel provider path: it asks `<CORE>/tools/agent_run.py` to launch detached on the
  intelligence file's model and effort, and prepends
  explicit instructions to read the named agent and skill because Codex has no Claude-style
  `--agent` switch. Its inherited environment carries instrumentation and its lifecycle goes to a
  named JSONL log. `watch_process.py` observes that log and process through the provider-process
  detach home, carrying the declared reporter, `DETACH_WATCHER_ON_COMPLETE`, and `--keep-awake` exactly as it does for a Claude run. Opens no worktree. Invoked
  `<CORE>/launchers/skill/launcher.sh <skill> [<argument>...] [--provider claude|codex|gemini|hf|ollama] [--model-tier fable|opus|sonnet|haiku] [--dry-run]
  [--keep-awake]` from
  the instance root. Created 2026-09-15 under the bare-identity name — no relocation, so no provenance
  sentence.
- `core/launchers/tests/e2e/test_skill.py` — `[create]` — its end-to-end suite, named for the
  identity per the uniqueness rule above. Every fixture writes its own
  `launcher.md` into a `tmp_path` instance; tests read the shipped
  `skills/pm/.claude/skills/tobiishi-open/launcher.md`, `seed-pick`'s, `nemawashi-unpick`'s,
  `tobiishi-drop`'s, `shukuba-refine`'s, `shukuba-retire`'s, `project-finish-line`'s, `nemawashi-drop`'s and
  `seeds-from-product-docs`'s, and
  one holds every shipped `**Reporter:**` to the `--reporter` and path of the dedicated launcher its
  skill still has. Pins the group grant — a grouped skill's
  group, read off its location and granted beside the product, and none for a flat skill — the call's refusals and the declaration's (each
  naming the file, `--dry-run` included), the optional `[ … ]` segment, a `reason` value's bounds, a `-`-led value holding a space accepted
  only as a `reason` and a `--`-led one never, the prompt read off the spawned
  argv, the product grant and the reporter's path never refusing, `--dry-run` printing exactly the
  spawned command, the telemetry and completion-watch tails, and that the launcher's code names no
  skill. The intelligence cases pin the file's model and effort on the command of every provider, a
  missing provider file refused, a malformed one refused, and a skill with no folder launching with
  neither. The Codex cases pin explicit and environment provider selection, the agent
  and skill bootstrap prompt, detached JSONL launch, completion observation, hook forwarding and
  keep-awake binding.

> **The destination is settled; the migration is incremental.** Owner-run launchers belong in their own
> folder here — that is decided (owner, 2026-07-27), superseding both the earlier `core/tools/launchers/<name>/`
> nested layout and the reading that the flat launchers would never move. What remains a matter of pace, not
> direction, is *when* each flat launcher migrates: one at a time, as the owner calls it. Background on how
> the two homes were told apart lives in the `tools` project's own journey.

### Git-native hooks — commit-time enforcement via `core.hooksPath`

`[create]` — git-native hooks that run on every commit-creating operation, whichever surface (a human, Codex, or Claude) runs `git commit` or `git merge`: a `commit-msg` hook that presence-checks the required commit trailers and then refuses a developer task, deferral, pause or closing commit whose phase prompt the run was never handed, a `pre-commit` hook that blocks a commit whose staged content carries a written-forward violation, a test that reads the machine it runs on, a line added to a record that names the machine committing, a step back from the queue of unmoved modules, a file of the server below `core/tools/kensai/`, a touched production file or test file left over its budget and no smaller than at its base, a piece moved out of a production file while its tests stay in the old file's test file, or a seed's checklist item that breaks the item grammar or that `shukuba-open` cannot read, and a `pre-merge-commit` hook that blocks a step back from that queue, such a file of the server below `core/tools/kensai/`, such a touched file, such a moved piece, or such a checklist item, in the commit a one-step `git merge` makes. Distinct from the `.claude/hooks/` layer above: those are Claude Code harness hooks; these
are git's own. Audit enumerates these paths; Init auto-creation follows the same later-increment
posture as the `.claude/` layer.

- `core/githooks/commit-msg` — `[create]` — git-native hook shim (bash): self-locates core from its
  own directory and runs `core/tools/locked_python.sh` with the trailer checker, then with
  `core/tools/kensai/entrypoints/check_phase_commit.py`, each given git's message-file path, and the
  commit is refused when either refuses. So the checkers run on the Python that `.python-version`
  names at the root of the instance holding that `core/`, whichever repository is committing.
- `core/tools/verify_commit_msg.py` — the trailer checker the shim runs through the runner; enumerated
  in the shared-tools layer above (its home-of-record).
- `core/tools/kensai/entrypoints/check_phase_commit.py` — the phase-prompt check the shim runs after the
  trailer checker; enumerated in the shared-tools layer above (its home-of-record).
- `core/githooks/pre-commit` — `[create]` — git-native hook shim (bash), beside `commit-msg`: self-locates core the same way, resolves the committing repo separately via `--show-toplevel` (the two roots differ whenever a satellite commits), and runs `core/tools/locked_python.sh` with `written_forward.py`, then `core/tools/testing/check_test_isolation.py`, then `check_record_privacy.py`, then `core/tools/kensai/entrypoints/check_unmoved_modules.py`, then `core/tools/kensai/entrypoints/check_server_marks.py`, then `core/tools/kensai/entrypoints/check_size_guard.py`, then `core/tools/kensai/entrypoints/check_moved_tests.py`, then `core/tools/kensai/entrypoints/check_seed_items.py`, each in `--staged` mode; all eight run, and any one refusing refuses the commit. The fourth, the queue checker, holds the queue of unmoved modules, `core/tools/unmoved_modules.md`, to the commit: it refuses a module the queue misses, an entry, a count or a total that does not match the commit, more entries than the last commit's queue holds or an entry it lacks, and a listed module whose content a file the commit adds or changes carries off the queue, except the one carrier the queue's opening rules exempt. The queue checker does not refuse a listed module changed in place. The queue checker judges a commit only when the commit or the last commit holds the queue. The fifth, the server-mark check, refuses a file of the server below `core/tools/kensai/`, whether or not the commit adds or changes it; the marks it judges by are described in the entry for `core/tools/kensai/domain/server_marks.py` (§ Shared-tools layer). The sixth, the size guard, refuses a production file or a test file whose content the commit itself changes, and which differs from its base, when the commit leaves it over its budget and no smaller than at its base. On `main` the last commit is the base, so the commit that concludes a two-step merge there is judged on every file the branch changed. Its entry in § Shared-tools layer says what it reads and what the base is. The seventh, the moved-tests check, refuses a piece the commit itself moves out of a production file, when the old file's test file named the piece at the base and still names it, or when the commit creates or changes no test file of the piece's new file; its entry in § Shared-tools layer says what it counts as a moved piece and as its tests. The eighth, the seed-item check, refuses an item a commit adds to a seed's station checklist, or changes other than by ticking it, when the item breaks the item grammar or `shukuba-open` cannot read it; what it judges is described in the entry for `core/tools/kensai/entrypoints/check_seed_items.py` (§ Shared-tools layer). Git runs this hook on every commit `git commit` makes, the commit that concludes a two-step merge included, and not on the commit a one-step `git merge` makes, which meets `pre-merge-commit` instead.
- `core/tools/written_forward.py` — the written-forward checker the shim runs through the runner;
  enumerated in the shared-tools layer above (its home-of-record).
- `core/tools/testing/check_test_isolation.py` — the test-isolation checker the shim runs through the
  runner; enumerated in the shared-tools layer above (its home-of-record).
- `core/tools/check_record_privacy.py` — the record-privacy checker the shim runs through the runner; enumerated in the shared-tools layer above (its home-of-record).
- `core/githooks/pre-merge-commit` — `[create]` — git-native hook shim (bash), beside `pre-commit`: self-locates core and resolves the committing repo the same way, and runs `core/tools/locked_python.sh` with `core/tools/kensai/entrypoints/check_unmoved_modules.py`, the queue checker, then with `core/tools/kensai/entrypoints/check_server_marks.py`, the server-mark check, then with `core/tools/kensai/entrypoints/check_size_guard.py`, the size guard, then with `core/tools/kensai/entrypoints/check_moved_tests.py`, the moved-tests check, each in `--staged` mode, then with `core/tools/kensai/entrypoints/check_seed_items.py`, the seed-item check, in `--staged` mode with `--merging`. It runs none of `pre-commit`'s other three checkers and uses no `exec`: all five run whatever the others answer, and it exits 1 if any refused. The server-mark check refuses a file of the server below `core/tools/kensai/`. The size guard refuses a production file or a test file the branch changed that the merge leaves over its budget and no smaller than at its base, the base on `main` being the last commit. The moved-tests check refuses a piece the branch moved out of a production file, when the old file's test file named the piece at the base and still names it, or when the merge creates or changes no test file of the piece's new file. The seed-item check counts the commits being merged among the commits a checklist item may already stand in, so at a merge it refuses only an item the merge commit itself writes. Git runs it before the commit of every `git merge` that commits by itself, the one-step merge `core/tools/kensai/entrypoints/commit_builder/commit_builder.py merge` makes with no `--bump` among them, and not for `git merge --no-commit`. A refusal stops the merge's commit and leaves the merge in progress. The commit that concludes a two-step merge meets `pre-commit` instead. The queue checker judges a merge only when its commit or the last commit holds the queue. `commit-msg` also runs at every merge, the one-step merge and the commit that concludes a two-step merge alike, and checks the merge's trailers, in a repository that holds the queue and in one that holds none, a satellite whose `core.hooksPath` routes here included.

> **Wired by `resolve_core.py`, because the clone cannot carry it.** `core.hooksPath` is **local,
> untracked** git config, so no clone brings it and until it is set the hook is inert — a commit with no
> trailers is accepted in silence, with nothing to notice. The `resolve_core.py` SessionStart hook sets it
> to `<resolved-core>/githooks` when it is unset; resolution owns the verb because the target *is* the
> resolved core, which also means a `set_core` that repoints core is picked up on the next session.
>
> The same wiring, under the same guards, reaches every product repository a project card names
> outside the instance (`**Product path:**` an absolute path), so a commit made there by hand meets
> the hooks a pinned run's commit already meets through its environment.
>
> It declines to act on four guards, each preventing a *silent* breakage: the githooks dir must exist; the
> main working tree only (linked worktrees **share one `.git/config`**, and a worktree resolves core to its
> own copy — writing from inside one would repoint every tree at a path that dies with that worktree); never
> over an existing value; and never when `.git/hooks/` holds an active (non-`.sample`) hook, since
> `core.hooksPath` makes git ignore that directory **entirely** and would silently disable a user's own
> hooks. Fail-open — a wiring failure never breaks the session. Pinned by `.claude/tests/test_resolve_core_githooks.py`.
>
> Setting a path pointer in the project's own `.git/config` is within the harmless principle above (it is
> repo-local, not the user's global config), and it does not re-open `a7c6db6`'s retirement of
> inject-and-block: it performs no verification and rewrites no commit — it enables the git-native checker
> that retirement handed verification to.

### Role layer — split by scope (instance loaders flat under `system/`; per-project PM context under `system/projects/`; shared cross-role + globals in `core/`)

**App-level loaders** (`system/loaders/`) — `[create]`, stamped from
`templates/role-templates/overlay_template.md` for the fourteen roles that read no context, and from
`templates/role-templates/pm_overlay_template.md` for **pm** (its own template, because its
on-invocation context read is a structural difference, not a substitution). The stamped file's
**domain section is deliberately undeclared** — authored per instance when the instance has a domain to
declare, and **never copied from a sibling instance**, whose overlay names that sibling's truths.
Drift-checked against the global loader + this manifest; never overwritten after stamping.
One file per **prefix-invoked** role; filename is just `<role>.md` (no project slug, path provides scope).
A thin overlay: points at its `core/` global for posture. The **pm** overlay carries an on-invocation
context read by construction — the directed project's per-project
`system/projects/<name>/contexts/CONTEXT_PM.md` (§2), written by the change lifecycle. **An instance may
give another overlay a context read of its own**, at `system/contexts/CONTEXT_<ROLE>.md`: that file is
the instance's, hand-maintained, stamped by nothing, and its overlay says so. The one section skills
write is the Principal PM's `## Picked seeds`: `seed-pick` appends a line, and `nemawashi-unpick`,
and `nemawashi-drop` remove it. Every other overlay
carries no context read — posture from the global, live state from the project's `journey/`.
**Fifteen roles**:
- `system/loaders/cpo.md`
- `system/loaders/cto.md`
- `system/loaders/cdo.md`
- `system/loaders/architect.md`
- `system/loaders/tech_lead.md`
- `system/loaders/developer.md`
- `system/loaders/content_manager.md`
- `system/loaders/content_editor.md`
- `system/loaders/product_owner.md`
- `system/loaders/pm.md`
- `system/loaders/principal_pm.md`
- `system/loaders/principal_architect.md`
- `system/loaders/scrum_master.md`
- `system/loaders/senior_engineer.md`
- `system/loaders/qa.md`

**Contexts** — **the stamp produces one.** The only context setup creates is the **PM's**, and it is
**per-project** — `system/projects/<name>/contexts/CONTEXT_PM.md` (§2), holding one item: that project's
current change from the PM's view. The other fourteen roles are stamped with **no context** — posture from
the loader, live state from the project's `journey/`. qa is one of the fourteen. An
instance may still give an overlay a hand-maintained context of its own; where it lives, what its
overlay must say and the one section a skill writes are the app-level loaders paragraph above, and a
file there is not drift.

**Cross-role contract — two tiers** (mirrors the loader split: shared core + app-level overlay):
- `core/roles/CROSS_ROLE.md` — `[create]` — the **shared** cross-role contract (instance-agnostic,
  vendored into `core/` like the global loaders).
- `system/CROSS_ROLE.md` — `[create]`, stamped from `templates/role-templates/cross_role_template.md`
  — the **app-level** instance overlay, flat top-level under
  `system/` (sibling to `system/loaders/`, `system/michi.md`, `system/nemawashi/`).
  Carries instance-specific cross-role additions and points at the core contract.

**Global loaders — live in `core/`:** `core/roles/loaders/<role>_global.md` — the shared posture layer
each `system/loaders/<role>.md` overlay points at.

**Delegate contract — live in `core/`:** `core/roles/delegate_contract.md` — `[create]` — the body of
the `delegate` carrier (`skills/interactive/.claude/agents/delegate.md`), holding what every delegated run owes: routing,
verification, measurement, surfacing, committing and its `Role:`, its fence, and the `delegate-report.md`
every run leaves. Not a
loader and not a posture — the delegate has neither — but the same carrier→body pair, and the audit
checks the file itself, since the agent that points at it has no other instruction.

**Role lenses — live in `core/`:** `core/roles/lenses/` — `[create]` — the lens set an audit of the
**role layer** reads with, sibling of `loaders/` and enumerated as its own layer so a missing lens is a
reported gap. One file per failure shape, each versioned on its own, plus a `README.md` indexing the
set. A **second set**, not part of `core/doctrine/kaizen/lenses/`: that set judges a skill through its
output, and a role emits no artifact of its own, so its question is a different one — the arrangement
its own § *What does not live here* sanctions. Which shapes exist and how the set grows are the
`README.md`'s; this manifest owns only where the folder sits.

### Prompts layer — a skill's own `prompts/`, and the shared ones under `core/prompts/`

`[create]` — the **fat authoring prompts** the thin definition skills read on demand. **A prompt lives
beside the skill that reads it**, as that skill's `prompts/rich.md` (a thin judgment prompt beside it is
`prompts/thin.md`, as `seed-pick`'s is). **A skill's `prompts/` may instead hold one prompt per phase,
read by phase**, as `development-implementation`'s does: its `SKILL.md` states which phase prompt is
read when, and a run reads only the prompts of the phases it enters. The rule that shape meets is
`authoring_layers.md` § *The carriers*, **The skill and its prompt**.
**`core/prompts/` holds only what no single skill owns** —
a prompt more than one skill reads, or one a seat's session or a launcher reads with no skill above it.
**One exception, the owner's call of 2026-12-01: a prompt that only skills of one seat read, where the
journey server serves those skills together, lives in the skill that owns it.** Each other skill of
that seat names it by a path relative to its own folder, through the parent folder the skills share,
such as `../development-plan/prompts/plan.md` from `ad-hoc-plan`. That path resolves wherever the
seat's skills are read, because the copy the agent runner fetches from the journey server, the
repository and a pin each hold a seat's skills side by side, one folder per skill. A skill of another
seat sits in another group, so it names the prompt through `<CORE>` instead, as
`development-design`'s `prompts/design.md` and `development-implementation`'s `prompts/build.md` cite
`<CORE>/../skills/tech-lead/.claude/skills/development-plan/prompts/plan.md`. A prompt under `core/prompts/` sits in no skill
folder, so the journey server does not serve it. The Tech Lead's planning body is the prompt this
exception was made for.
The move into the skills was the owner's call, 2026-10-04. Each definition
skill is a thin orchestrator that **points at** its prompt, and the prompt **owns the authoring
doctrine** — so a content fix lands in the prompt, never in the skill (the shipped `product-prd` /
`product-srs` split; the causal chain is
`system/projects/product-definition/docs/product-prd-split/00_ROOT_CAUSE.md`). Create if missing, never
overwritten (a user may customize one). **Drift-checks:** a prompt is core-referencing material read by
the skills — it points into core **only** via `<CORE>`; a literal `core/…` or any `~/.claude/…` path is a
defect (same check as skills / loaders / agents). Audit enumerates these paths; Init auto-creation follows
the same later-increment posture as the `.claude/` layer.

**A second path check, same reason, other direction.** These files are vendored: every satellite binds
this folder and reads the same bytes, so a prompt naming a **per-instance** path must name it in a form
that resolves wherever it is read. A placeholder (`system/projects/<name>/finish_line.md`) or a glob
(`system/projects/*/doctrine/`) resolves against the reading instance and is the working form. **A
literal project name — `system/projects/product-planning/…` — is a host-only reference**, and a
satellite reading it finds nothing: a consumer satellite may hold a single project of its own, and
neither `product-planning` nor `roles` need be among its projects. Two forms are permitted and no third:

- **A placeholder or a glob**, which is what the layer already uses in most of its citations —
  `grep -rn "system/projects/" core/prompts/ skills/*/.claude/skills/*/prompts/` returns 25,
  re-measured 2026-10-04.
- **A literal host path explicitly marked as host-only provenance**, where the file also says that
  nothing in it depends on opening the path. That is for a *where this was decided* pointer, never for
  an input a run must read.

`grep -rn "system/projects/[a-z]" core/prompts/ skills/*/.claude/skills/*/prompts/` is the whole check
and returns nothing today. Stated
2026-08-26, after six citations — five of them a day old — named a project only the host carries.

- `core/prompts/codex_execution.md` — shared Codex execution-permission prompt, supplied by the native skill runner.
- `skills/cpo/.claude/skills/product-prd/prompts/rich.md` — CPO PRD-authoring lens.
- `skills/cto/.claude/skills/product-srs/prompts/rich.md` — CTO SRS-authoring lens.
- `skills/cdo/.claude/skills/product-uxd/prompts/rich.md` — CDO UXD-authoring lens.
- `skills/cdo/.claude/skills/product-design/prompts/rich.md` — CDO design-language authoring lens.
- `skills/content-manager/.claude/skills/product-content/prompts/rich.md` — Content Manager verbal-language authoring lens, read
  by `product-content`. Under the **Content Manager**'s skills, not the CDO's — `CONTENT.md` is that seat's. The one prompt here that
  states its seat's authority in full rather than pointing at a posture body for it: the split it applies
  — meaning against wording, experience against words — fires line by line while authoring, so it belongs
  in the file under the author's hands.
- `skills/cdo/.claude/skills/experience-visual/prompts/rich.md` — CDO lens for an **instance's** visual experience layer,
  read by `experience-visual`. The one prompt here whose subject is the instance rather than a product.
- `skills/content-manager/.claude/skills/experience-voice/prompts/rich.md` — Content Manager lens for an **instance's**
  verbal experience layer, read by `experience-voice`. Instance-subject like the one above it. Its seat
  is delivery-tier rather than executive, as the four PM lenses below it are.
- `core/prompts/pm_right_size.md` — the PM's **sizing test**, and only that, in two sections. § *Right-size to one
  honest merge* is read by `tobiishi-open` sizing the change that reaches an open station, by `stations-from-seed`'s
  prompt sizing a station, and by `development-specs` checking that a request is one change. § *The PM's size check*
  says what the PM does with an answer of `core/doctrine/flow/delivery_size.md`, with the comparison to sealed
  changes that settles *not shown*, and binds the first two alone. It carried the no-station proposal logic — read-first
  inputs, a short menu of candidate changes, and the stop that waited on the owner — until 2026-09-06,
  when that run stopped proposing and the sections describing it were cut rather than left to
  reinstate the stop. Renamed from `pm_next_change.md` in the same change, because a file named for
  the next change described the run that was cut out of it. **The one prompt in `core/prompts/` whose name has no
  artifact slot** — the `<role_file>_<verb>_<artifact>` form its core neighbours take would need one noun, and its
  callers size different ones (a station, a change unit); the test holds for both, so naming either
  in the filename or the section would narrow it. **No live machinery cites the old path** — the only
  occurrence outside a record is the sentence above, naming the rename. Everything else that still spells
  `pm_next_change.md` is a record of what was true when it was written, and records are not repaired:
  journey `trail/` entries, a project's `docs/`, the live journey files of the change that made the
  rename, and one retired `finish_line.md`. The homes are listed because a reader applying the path-repair
  standing rule needs to know which hits to leave; the list is what disk held at the rename and is not a
  guarantee no record elsewhere names it.
- `skills/pm/.claude/skills/stations-from-seed/prompts/rich.md` — PM seed-splitting lens, read by `stations-from-seed`: what a station
  is and is not, why the checklist a seed arrives with is a proposal, how one seed becomes 1 to N
  stations, the changes each station would take and their size, the reached-when that a fresh session can check, the six defects the loader names, the
  divergence log, what the split does not write, and the four cases it stops on. The PM's second lens,
  and the two sit at different moves — this one settles a picked seed's whole route, `pm_right_size.md`
  sizes each unit that route is walked in, and this file is one of those that read it.
- `skills/pm/.claude/skills/shukuba-refine/prompts/rich.md` — PM review lens for a sealed or halted unit, read by `shukuba-refine`: what a
  unit's records are read for, the six shapes a finding takes, the hold list, which of the six
  moves each finding owes, companion over recommendation, what the run never does, and the what / why
  / where-from every entry carries. The PM's third lens, and it sits after a unit lands, where
  `stations-from-seed`'s sits before a seed is walked.
- `skills/pm/.claude/skills/stations-blind-review/prompts/rich.md` — PM blind-read lens, read by
  `stations-blind-review`: what a fresh run reads and what it must not, the map from every ruling to
  the bar that proves it, the five findings, and the review's shape. The PM's fourth lens, and it sits
  between `stations-from-seed`'s and the first station.
- `skills/product-owner/.claude/skills/change-blind-review/prompts/rich.md` — Product Owner blind-read lens, read by `change-blind-review`: what a fresh run reads and what it must not, the map from every part of the request and every requirement a record places on the change to the spec's words that carry it, the three finding kinds every review carries, how a finding quotes, and the review's shape. It reads a change spec the way `stations-blind-review`'s lens reads a route.
- `skills/principal-architect/.claude/skills/product-architecture/prompts/rich.md` — Principal Architect recording-and-binding
  lens, read by `product-architecture`: the inputs and their authority order, the three surfaces the SDD
  surfaces a decision on, the three significance gates, the ownership test, the constraint bar and its
  two verification classes, the unsettled-input rule, the two lifecycles and the finish walk. One body
  for both records, because one run writes both. Carries the seat's **improve clause** — the executive
  half of `adding_a_role.md`'s loader-or-prompt split.
- `core/prompts/principal_pm_cut_seeds.md` — Principal PM idea-cutting lens, read by
`seeds-from-idea`, and by `seeds-from-product-docs` and `ad-hoc-plan` for its grounding pass, which is why
it stays in core: what an idea is and is not, the grounding pass and its three outcomes, the seedbed
sweep, how one idea becomes 1 to N seeds, the owning project the finish line decides, where the seed lands,
when a routing seed is earned, the trace back to the idea, and the four cases a cut stops on. **The one
prompt in `core/prompts/` whose verb slot is not `create`** — the `<role_file>_<verb>_<artifact>` form takes
the real verb, and this seat cuts rather than creating a document. It restates neither the four defects and three
seed tests of `core/roles/loaders/principal_pm_global.md` nor the seed shape of
`core/templates/journey-templates/nemawashi_template.md`; it points at both.
- `skills/principal-pm/.claude/skills/seeds-from-product-docs/prompts/rich.md` — Principal PM **document**-cutting lens, the
  sibling of the one above and the second of that seat's two cutting paths: the four documents a cut
  draws from (SDD, FDR, ADR, NFDR) against the five it only reads for faithfulness (PRD, SRS, UXD,
  `DESIGN.md`, `CONTENT.md`) and the double-cut the split prevents, the finish line as the cut's
  **filter and routing key** rather than an input, the four kinds of seed a document set yields
  (downstream, documentation, upstream through the owning document's companion, scaffold), the
  priority-and-incremental-slicing judgment the documents do not make, what the SDD's § 7 order and
  § 8 slice→seed map bind the seat to, and the three-position sweep of the product's own seedbed that
  a **re**-cut needs and a one-shot idea cut does not. It restates neither that sibling — grounding, the sweep's outcomes, the four stops,
  the no-interview rule, the re-run fold and the tone are read there — nor the file loop, which is
  `<CORE>/prompts/principal_pm_cut_seeds_run.md`'s.
- `skills/principal-pm/.claude/skills/seeds-from-idea/prompts/rich.md` — the idea cutter's own lens, read by
  `seeds-from-idea` before `core/prompts/principal_pm_cut_seeds.md`, which it extends. It tightens three things for an
  idea cut only: one seed unless the idea's own words name more, a routing seed only when the owner asks for one,
  and no input from a `drop/` folder, a revert or a dropped attempt as grounding or a proof subject. It sits
  beside the skill rather than in the shared lens because `seeds-from-product-docs` reads that lens too.
- `skills/tech-lead/.claude/skills/development-plan/prompts/plan.md` — the Tech Lead's planning body,
  read by `development-plan` and by `ad-hoc-plan`, which reads it at
  `../development-plan/prompts/plan.md`: how a `tl_instruction.md` is reviewed, cut into tasks,
  written and committed once the change's spec and design are in its worktree. The two skills differ
  in how they reach that point — the pipeline's spec and design, or stubs `ad-hoc-plan` writes from a
  brief — and in nothing they plan by. It lives in `development-plan` rather than in `core/prompts/`
  under this section's one exception, so the journey server serves it with that skill. The plan's
  shape stays `development-plan`'s `references/tl_instruction_template.md`.
- `core/prompts/senior_engineer_repair_dependencies.md` — the Senior Engineer's rules for answering a
  product's dependency advisories: the edge of a repair, the audit the NFDR names, the owner's repair
  rulings quoted word for word, the one answer each advisory takes, the exception record and its upkeep
  row, and how a forbidden move waits for the end. Read by `development-security` on a change's branch
  and by `dependency-repair` on a branch off a red `main`.
- `core/prompts/principal_pm_cut_seeds_run.md` — the run shape both cut prompts share, read by
  `seeds-from-idea` and `seeds-from-product-docs` beside their method prompt. What it carries is stated
  once, in the skills layer's cutter block above.
- `skills/qa/.claude/skills/red-behaviour/prompts/thin.md` — QA's sort: each behaviour a change's spec states, as new or changed, kept, or untouched. It chooses only, and restates none of the rules it sorts by. Read by `red-behaviour`.
- `skills/qa/.claude/skills/red-behaviour/prompts/rich.md` — QA's scenario lens: the three scenario rules, how the way in is read from the product's NFDR and the four cases in which none is recorded, and the closing message. Read by `red-behaviour`.
- `core/prompts/ratify_skill.md` — skill-ratification lens.
- `skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` — the answering lens, read by `companion-self-answer`: the
  four checks in order, with check 1 deciding where each answer goes and gating none of the others, the six verdicts each carrying its *why*, and the
  rule that a verdict the run needs and cannot name is reported rather than forced into the nearest
  word. Like `ratify_skill.md` it serves a judgment rather than a seat: its launcher resolves the
  posture per run from the companion being answered. It creates no document either: it decides, and
  the skill writes.
- `core/prompts/declare_loader_domain.md` — the lens for declaring one seat's domain in one instance,
  writing § *The domain* of `system/loaders/<role>.md`. **Role-agnostic**, and so named: the reasoning
  is identical for every seat and only the seat changes, which is why it takes a role-neutral name like
  `ratify_skill.md` above rather than the `<role_file>_create_<artifact>` form the other prompts left in
  `core/prompts/` use. It is read by no skill — the seat's own session reads it directly (step 2b of
  `setting_up_an_instance.md`).
- `skills/cto/.claude/skills/product-sdd/prompts/rich.md` — CTO SDD-authoring lens: the whole-document lens the CTO's
  `product-sdd` run reads — the shape, the seams, the conditions, the order and the
  machine-checkable bars, and how a part the CPO or the CDO decides is drafted best-effort and
  raised as a `Seat:`-tagged companion item — including how an architecture shape is weighed for
  the SDD's § 2. Listed in the skill's `stack.json`.
- `core/prompts/cto_create_domain_doctrine.md` — CTO lens for an **instance's** domain doctrine,
  `system/doctrine/kensaiapp_doctrine.md`.
- `core/prompts/cto_create_ai_responsibility.md` — CTO lens for an **instance's** AI-responsibility
  layer, `system/doctrine/ai_responsibility.md` § 1 (§ 0 is core's and § 2 starts empty).
- `core/prompts/cto_create_doctrine_structure.md` — CTO lens for an **instance's** doctrine
  meta-layer, `system/doctrine/doctrine_structure.md`, which classifies what the other two produce.

  **Four prompts here have no skill above them** — the three CTO lenses immediately above, read by the
  seat's own session at step 2a of `setting_up_an_instance.md`, and `declare_loader_domain.md` at step
  2b. `ratify_skill.md` has none either and is launcher-read
  rather than seat-read. A prompt read this
  way leaves no `Skill-Version:` on the commits it produces — a known gap, tracked as a seed in the
  `tools` project's own nemawashi.

### Templates layer — vendored stamping shapes under `core/templates/`

`[create]` — the **single-source shapes** stamped from (`project-stamp` stamps a project's files;
the definition skills stamp product docs; `spawn_satellite.py` stamps an instance's own). Referenced throughout this
manifest as "stamped from `templates/…`" — enumerated here as their own audited layer so a **missing
template is a reported gap, not a silent stamping failure**. Create if missing, never overwritten.
**Drift-checks:** templates are prose shapes with `<PLACEHOLDER>` tokens, not core-pointing plumbing —
like the tools they are **not** in the `<CORE>`-substitution set; but where a template *does* point into
core it uses `<CORE>` (a literal `core/…` is a defect — **2 today**, both in `journey-templates/`:
`nemawashi_template.md:11` and `shukuba_template.md:11`; the count read 0 until it was measured on
2026-08-29 and had been wrong for as long as those two lines have existed). The harmless principle holds: no
host-global `~/.claude/…`. Audit enumerates these paths; Init auto-creation follows the same
later-increment posture as the `.claude/` layer.

**What format a template must be in is not this manifest's rule** — it belongs to whoever adds a
template, and lives beside them:
- `core/templates/README.md` — a template's format follows its consumer. A **model**-read template
  (the `product-*` skills, `project-stamp`'s document steps) may carry frontmatter and `<!-- -->`
  guidance, because the model authors a fresh document and never copies it. A **script**-read template
  (`spawn_satellite.py`) is the file itself with `<token>` placeholders and nothing else, because
  anything it carries has to be removed by code. The README also states the manifest entry below as a
  required step when adding one.

Instance / root stamping — **stamped by `core/tools/spawn_satellite.py`** (`_stamp_instance_files`):
- `core/templates/agents_md_template.md` · `kensaiapp_md_template.md` · `claude_md_template.md` ·
  `gitignore_template.md` ·
  `claude_design_instructions_template.md` · `michi_template.md` ·
  `nemawashi_template.md` · `instance_setup_seed_template.md` · `system_shukuba_template.md` ·
  `kensaiapp_doctrine_template.md` · `ai_responsibility_template.md` ·
  `doctrine_structure_template.md`

The instance's **role layer** (`core/templates/role-templates/`) — one of seven scope folders, beside
`product-templates/`, `project-templates/`, `journey-templates/`, `experience-templates/`,
`writing-bar-templates/` and `authoring-templates/` — **stamped by
`spawn_satellite.py`**
(`_stamp_role_layer`):
- `role-templates/overlay_template.md` — `system/loaders/<role>.md` for the fourteen context-free roles
- `role-templates/pm_overlay_template.md` — `system/loaders/pm.md`
- `role-templates/cross_role_template.md` — `system/CROSS_ROLE.md`

**Those two groups together are the whole spawn-time subset** — thirteen templates, ten in the
instance/root group and three in the role group. `spawn_satellite.py`
reads no template outside them, and nothing else reads one of theirs **except
`ai_responsibility_template.md`, which is also stamped per-project** by `stamp_project.py` — the
one dual-scope template, and why it sits flat rather than in a scope folder. Every group below is
stamped on demand, by the stamper named on it.

Two more live in the same folder and are **not** spawn-time — `spawn_satellite.py` never reads
them. They are stamped when a **role is added** (`adding_a_role.md` steps 1 and 4), which is a
galaxy-wide act rather than a per-instance one, because the agent file lands in the host's group and a pinned run in any instance takes its agents from the host:
- `role-templates/global_loader_template.md` — `<CORE>/roles/loaders/<role>_global.md`
- `role-templates/agent_template.md` — `skills/<role>/.claude/agents/<role>.md`

The instance's **experience layer** (`core/templates/experience-templates/`) — **read by a model, no
stamper**: the `experience-visual` and `experience-voice` skills read these and author fresh documents
into `system/experience/` at setup steps 4a and 4b. Not spawn-time — `spawn_satellite.py` reads none of
them. Seven shapes: three per half, plus the handoff between the halves. Neither half's three bind
the other's; the seventh is neither half's and both resolve to it:
- `experience-templates/visual_restrictions_template.md` — `system/experience/visual_restrictions.md`
- `experience-templates/visual_direction_template.md` — `system/experience/visual_direction.md`, in the
  external DESIGN.md format one layer up from a product's own design language
- `experience-templates/visual_open_issues_template.md` — **both** of the visual half's companions
  (`visual_restrictions_open_issues.md`, `visual_direction_open_issues.md`); one shape rather than two
  near-identical ones, since the two documents raise the same kinds of item
- `experience-templates/voice_restrictions_template.md` — `system/experience/voice_restrictions.md`
- `experience-templates/voice_direction_template.md` — `system/experience/voice_direction.md`. Prose end
  to end: the verbal half has no vendor format and no linter, so the shape is this file's own
- `experience-templates/voice_open_issues_template.md` — **both** of the verbal half's companions
  (`voice_restrictions_open_issues.md`, `voice_direction_open_issues.md`). It is its own file rather
  than a second use of the visual shape because it carries a third bucket the visual half has no use
  for: an entry originating in words that also reaches the visual medium, which the second author can
  record but not write
- `experience-templates/visual_voice_contract_template.md` — `system/experience/visual_voice_contract.md`,
  the handoff the ordered pair turns on. `experience-visual` **creates** the file from this shape on the
  first run of the pair; both halves then read the stamped document's own header. The one shape here
  belonging to neither half, and the only one with no companion beside it: a handoff persists and its
  absence is a defect (`setting_up_an_instance.md` § The three rules, rule 1)

The instance's **writing bar** (`core/templates/writing-bar-templates/`) — **read by a model, no stamper**:
the `kensaiapp-writing-bar` skill reads these and authors fresh documents into `system/doctrine/` at
setup step 3. Not spawn-time — `spawn_satellite.py` reads neither. Two shapes, and a run lands both:
- `writing-bar-templates/writing_bar_template.md` — `system/doctrine/writing_bar.md`, the step's
  output. Every instance holds one; core states no bar to fall back on (§ Instance-shared doctrine)
- `writing-bar-templates/writing_bar_open_issues_template.md` — `system/doctrine/writing_bar_open_issues.md`.
  Its own file rather than a reuse of a sibling companion shape because its first section carries the
  whole bar for the owner to confirm in one place, which no sibling companion does

The instance's **authoring shapes** (`core/templates/authoring-templates/`) — **read by a model, no
stamper**: an author building a new stack reads these and writes a fresh file. Not spawn-time —
`spawn_satellite.py` reads none of them. Their output is **machinery** rather than a document —
which the role group's shapes are too, but those produce the role layer specifically and sit under
its scope, while a stack's three layers cut across every scope folder here. That is why these sit in
their own rather than under an existing one. What may be written in each layer they shape is
`authoring_layers.md`'s; these carry the shape it produces, measured off the stacks on disk, and
each names the divergences it did not resolve rather than picking one silently. Three shapes, one
per layer of a stack — the orchestrator, the thinking, the section shape:
- `authoring-templates/skill_template.md` — one `.claude/skills/<name>/SKILL.md`, the orchestrator
  half of a stack: the eleven-key frontmatter, the posture refusal, the file-and-loop table, the
  four-step workflow, and the register of what the six measured skills disagree about
- `authoring-templates/authoring_prompt_template.md` — one skill's own `prompts/rich.md`,
  the layer a stack's substance lives in. Alone of the three it shapes a **header and not a body**:
  across the eight `*_create_*` prompts the header block is eight of eight, while no `##` section
  below it is carried by more than four of them, so the file carries a register of the recurring
  moves with their counts in place of a section list it would have had to invent
- `authoring-templates/document_template_template.md` — a stack's **document template** and the
  `*_open_issues_template.md` companion beside it. The doubled word is the layer's naming convention
  applied honestly: it is a template whose output is a template

Per-project stamping:
- `core/templates/project_template.md` · `project_doctrine_template.md` · `context_template.md` ·
  `change_request_template.md` · `journey_nemawashi_template.md` · `journey_shukuba_template.md` ·
  `project-templates/finish_line_template.md` · `project-templates/finish_line_open_issues_template.md` ·
  `project-templates/setup_seed_template.md` · `project-templates/setup_seed_prd_and_finish_line_template.md` ·
  `ai_responsibility_template.md`

  The last is the **dual-scope** template — stamped here *and* in the instance group above, which
  is why it sits flat rather than in a scope folder.

Journey artifacts (`core/templates/journey-templates/`) — **read by a model, no stamper**. These hold
the shape of **one item**; the folder READMEs above (`journey_nemawashi_template.md`,
`journey_shukuba_template.md`, `nemawashi_template.md`, `system_shukuba_template.md`) hold the shape of
the **folder** and are copied bytes. Same names, opposite consumers — `core/templates/README.md` § the
two-consumer table is why:
- `journey-templates/nemawashi_template.md` — one 根回し Nemawashi seed, authored into
  `journey/nemawashi/unpicked/<YYYY-MM-DD>_<slug>.md` — the candidate pool, never the seedbed root,
  because lifting one to the root is the PM's pick — by the **Principal PM** cutting seeds; and into
  `system/nemawashi/…` by the Principal PM alone, which no PM can reach.
  The instance **setup seed** is the one seed no seat authors — it is stamped, from its own
  script-facing template (§1).
- `journey-templates/shukuba_template.md` — one 宿場 Shukuba station, authored into
  `journey/shukuba/<YYYY-MM-DD>_<slug>.md` by the **PM** when it opens the station
  (`<CORE>/docs/michi_agari.md` § *Who owns each step — and where the seeds come from*, the row *Open the station*). Project level only — the instance's `system/shukuba/` is a router
  and is never walked.

- `journey-templates/shukuba_refine_report_template.md` — one `shukuba-refine` report, authored into
  `journey/nemawashi/<idea>/<unit-key>_report.md` by the **PM** after a unit lands.
- `journey-templates/shukuba_refine_recommendations_template.md` — that run's recommendations to the
  Principal PM, authored into `journey/nemawashi/<idea>/<unit-key>_recommendations.md` beside it, every
  run.
  No template for a 飛び石 Tobiishi item: a change unit is opened by `tobiishi-open` and its documents
  are stamped from `change_request_template.md` and the `development-*` skills, so the gap these two
  close does not exist there.

Product decision-records (authored from, in the foundation step — not stamped at scaffold):
- `core/templates/product-templates/fdr_template.md` · `product-templates/fdr_open_issues_template.md` ·
  `product-templates/adr_record_template.md` · `product-templates/adr_index_template.md` ·
  `product-templates/nfdr_template.md` · `product-templates/architecture_open_issues_template.md`

  **The trio sits in one folder, and that was the Principal Architect's stack to settle** (2026-08-30).
  It sat in two until then, deliberately (owner, 2026-08-28): the FDR pair was in `product-templates/`
  because it carried the definition-tier stack shape — a thin skill, a fat prompt, and a document
  template with the companion that makes the loop's done signal work — while `adr_template.md` and
  `nfdr_template.md` sat flat at the templates root with no such stack behind them. `product-architecture`
  gave the ADR/NFDR pair that same shape, so the reason for the split went with it. **The move was
  earned by the stack, not by the name** — the earlier instruction not to tidy the trio together on the
  strength of its name still holds for anything else that shares it.

  **The ADR is many files, one per decision.** `adr_record_template.md` shapes one record at
  `<Product path>/docs/adr/NNNN-slug.md`; `adr_index_template.md` shapes the index over them. The log is
  append-only — a reversal supersedes, never rewrites — which is why the unit of the template is one
  record rather than one document.

Product upstream-docs (`core/templates/product-templates/`, stamped by the definition skills):
- `product-templates/prd_template.md` · `prd_open_issues_template.md` · `srs_template.md` ·
  `srs_open_issues_template.md` · `uxd_template.md` · `uxd_open_issues_template.md` ·
  `design_template.md` · `design_open_issues_template.md` · `content_template.md` ·
  `content_open_issues_template.md` · `sdd_template.md` · `sdd_open_issues_template.md`

  The content pair is the one shape in this list that follows **no external format**. Every other
  upstream-doc template either carries our own shape by default or, in `design_template.md`'s case,
  tracks a vendor's; nothing publishes a schema for a content standard, so `content_template.md`'s
  sections are ours and there is no `spec --rules` to re-read them against.

Product what-left file (`core/templates/product-templates/`, model-read — authored from, never
stamped):
- `product-templates/what_left_template.md` — the shape of `<product>/docs/what_left.md`. The rules
  for the file, including who adds an entry and who removes one, are § 3 Product's *The what-left
  file — the one place a product states what is still to build*.

Product changelog (`core/templates/product-templates/`, model-read — authored from, never stamped):
- `product-templates/changelog_template.md` — the shape of `<Product path>/CHANGELOG.md`. Where the
  file sits, what earns an entry, which project an entry names and what happens to the entries at a
  release cut are § 3 Product's *The changelog — one file per product path records what changed for
  a user of a fresh clone*.

Product threats file (`core/templates/product-templates/`, model-read — authored from, never stamped):
- `product-templates/threats_template.md` — the shape of `<product>/docs/threats.md`. Where the file
  sits, and who reads it, are § 3 Product.

Product skeleton trees (`core/templates/skeleton-templates/`) — **script-facing**, copied wholesale
(never read by a model) by `core/tools/kensai/entrypoints/product-skeleton/launcher.sh`, matching
`core/templates/README.md`'s consumer split: `__PROJECT__` is the one substitution token, and each
tree's own `README.md` documents it for a reader of this repo and is excluded from the copy. One
folder per language a project card's `Languages:` may declare — the six language answers this
manifest owes are `javascript/`, `python/`, `rust/`, `shell/`, `swift/` and `typescript/`, each a real tree.
The launcher skips a language folder holding only its own `README.md`, reporting the skip, rather than copying
it or refusing the run over it.

Code-quality support (`core/templates/code-quality/`) — **script-facing**:
- `tools.json` — the shape of a product's `code-quality-tools.json` analyzer pin manifest.
- `code-quality.json` — the default configuration: the shape of a product's `code-quality.json`,
  less its language roots, and what the `code-quality` step measures a product by when the
  product holds none. The instance root's `code-quality.json` stands in first only for the
  instance's own machinery, a product inside the instance not under `products/`.
- `instructions.md` — the product's `docs/code-quality.md` standalone-command instructions.
- `prerequisites.sh` — the explicit installation commands embedded in generated CI.
- `prerequisites-macos.sh` — the macOS (Apple silicon) installation commands the generated
  `docs/code-quality.md` gives beside the Linux ones.
- `workflow.yml` — the shape of the product's `.github/workflows/code-quality.yml` job.

Behave starter (`core/templates/behave-starter/`) — **script-facing**, one folder a product
receives whole, as `.behave` directly under the product folder, every file at the same relative path
inside it. That includes its own `README.md`, which is written for the reader of the product that
receives it and so is copied with the folder. A skeleton tree's `README.md` documents the tree for a
reader of this repo and stays behind. The starter carries no substitution token. It is one folder for
every product, with no per-language copy under `skeleton-templates/` or anywhere else in
`core/templates/`. It runs on its own locked setup: one command, `uv run --locked behave`, run inside
`.behave`, runs it the same way whatever the product's language, and leaves the product's own
`pyproject.toml` and `uv.lock` as they were. The start-of-run Behave check in `core/tools/pin_run.sh`
installs it. When a launch names a project whose card reads `**Behave:** behave`, and nothing named
`.behave` sits directly under the product folder the card's `Product path:` names, the check hands
the install to `core/tools/install_behave_starter.py`. That tool writes every file of the starter,
from the core the launch runs on, into `.behave`, and commits those files and nothing else on `main`
through `core/tools/kensai/entrypoints/commit_builder/commit_builder.py`, with `Surface: behave-check`. Every other staged entry stays
staged and is in no commit. The check stops the launch with status `1` in two cases. When `.behave`
is already there and a path in it is untracked, staged, modified, deleted or ignored in the git work
tree holding the product folder, the tool names each such path and writes nothing; what the
starter's own `.gitignore` ignores does not count, and a `.behave` committed and clean is left as it
is. When git refuses the stage or the commit, the tool removes what it wrote and quotes the refusal.
Where no commit can land on `main` for another reason, the tool leaves the product as it found it
and the launch goes on. The header of `core/tools/pin_run.sh` owns those cases. No other
tool, launcher, hook or skill installs the starter. `core/tools/test_behave_starter.py` runs
`uv run --locked behave` in a scratch copy outside the repository, once alone in an empty directory
and once inside a scratch product holding its own `pyproject.toml` and `uv.lock`, and sees it go
green on the starter's three scenarios and red, naming the scenario, when a scenario whose step fails
is added. Its files:
- `behave-starter/README.md` — the one command that runs the scenarios, the one-time browser
  install, where new scenarios, their step definitions and a product's own setup go, and the three
  ways in
- `behave-starter/pyproject.toml` — the three pins, each `==`: Behave, `httpx` and Playwright for
  Python
- `behave-starter/uv.lock` — the lock that `uv run --locked` holds those pins to
- `behave-starter/.gitignore` — the environment and caches a run creates, so that a run leaves the
  product's `git status` as it was
- `behave-starter/features/` — the three ways in, a command (Python's standard library only), a
  server (`httpx`) and a browser (Playwright for Python), and one `.feature` file per way in, each
  holding the one scenario that proves it
- `behave-starter/features/steps/` — the step definitions the three scenarios use
- `behave-starter/features/environment.py` — Behave's environment hook, where a product's own setup
  goes

User-global memory (§5) — **no stamper reads these** (verified 2026-08-04: no reference to either name
outside this manifest and the template files themselves). Recorded, not fixed — "nothing stamps it" is a
different gap from "the stamper is unnamed", and it is not `spawn_satellite.py`'s to close:
- `core/templates/user_profile_template.md` · `my_profile_template.md`

Kaizen / other:
- `core/templates/fix_packet_template.md` · `owner_answers_template.md` · `docker_sandbox_template.md`
- `core/templates/self_answer_report_template.md` — `[create]` — the shape
  `skills/companion/.claude/skills/companion-self-answer/SKILL.md` § Step 5 stamps into `<stem>_self_answer_<N>.md`
  beside the companion a self-answer run answered. Flat rather than in a scope folder, the shape the
  kaizen pair above also takes. **Its `## ` headings are a parser's contract**:
  `core/tools/reporters.py`'s `companion-self-answer` reporter composes the run's completion
  notification from this file — five required headings it checks the shape by, `## Launchers owed`
  read by its heading, and the `**Verdict:**` field read anywhere. Which one fails which way is the
  template's own note at its head, and it is the file to edit — a heading changed here without it is
  a notification that quietly stops saying what the run did.
- `core/templates/brief_template.md` — `[create]` — the common part of a brief, the checked input a
  skill takes in place of a loose idea: the quote rules, the `none` rule, and the five sections every
  brief carries. Read by a model, never alone: each skill that takes a brief has its own template,
  which names this one and adds its own sections — `seeds-from-idea`'s and `ad-hoc-plan`'s
  `templates/brief.md`. It also holds the rules a session drafts a brief by. Flat: it belongs to no one scope.

### Doctrine layer — the vendored foundation store under `core/doctrine/`

`[create]` — what every loader, skill and hook resolves `<CORE>/doctrine/…` against. Create if
missing, never overwritten. Enumerated **per subfolder**: a per-file list goes stale faster than
the drift it would catch, and Audit diffs a subfolder as readily as a file.

- `core/doctrine/README.md` — the index, by subfolder. `task_map.md`'s sibling: the same set indexed
  by **subfolder** instead of by **task**.
- `core/doctrine/task_map.md` — the task → doctrine route, naming each doctrine by bare filename.
- `core/doctrine/sandbox.md` — the autonomous-run surface, and the launcher that may enter it.
- `core/doctrine/governance/` — how the instance governs itself: commit format, single source,
  model assignment, AI responsibility, doctrine structure, versioning, system anatomy,
  written-forward, where taste appears.
- `core/doctrine/flow/` — the change pipeline: its stages, change classification, delivery size,
  folder-state handoff, and the step outcome contract each stage returns.
- `core/doctrine/engineering/` — how code is built and proven: architecture defaults, the testing
  layer model and its Python implementation, skill evidence, and the `languages/` practice family.
- `core/doctrine/setup/` — how an instance, a project and a role come to exist: this manifest, setup
  scope, authoring layers, adding a role, setting up an instance, setting up a project, shared-core
  instances.
- `core/doctrine/kaizen/` — the hardening loop: its skills, its lens set, the fix packet, ratification.

`core/docs/michi_agari.md` — the journey model (道 Michi, finish line, and the three journey parts)
— ships beside this layer and is audited with it. `core/docs/journey_move.md`, the mechanic every
skill that moves a journey item reads, sits beside it; those two are the only files under `core/docs/`.

> **See also — walking the journey.** This manifest declares *where* a journey's parts live and which
> skill moves each. The loop itself — the order of the moves, who owns each, and what a move may not do
> — is `michi_agari.md` § *How we work — walking a project's journey* and § *Who owns each step — and
> where the seeds come from*. `task_map.md`'s four journey rows route here and this pointer is the
> second hop, because the map indexes doctrine by filename and the loop's owner is a `core/docs/`
> guide. The seat's own statement of its moves is `<CORE>/roles/loaders/pm_global.md`
> § *Responsibilities*.

**Drift-checks:** doctrine is prose, **not** in the `<CORE>`-substitution set (§ Root, the closed
set) — a literal `core/…` in a doctrine file is not a defect. The harmless principle holds: no
host-global `~/.claude/…` path. Audit enumerates these paths.

### Instance-shared doctrine — `[create]`

Distinct from the layer above: this is the **instance's own** doctrine under `system/doctrine/`,
stamped from templates and layered over core's. Three files, not the vendored store.

- `system/doctrine/kensaiapp_doctrine.md` — the instance's general domain doctrine. **Fixed neutral name** (no project inference); stamped from `templates/kensaiapp_doctrine_template.md`. *(Per-project domain doctrine is separate — `system/projects/<name>/doctrine/<project>_doctrine.md`, §2.)*
- `system/doctrine/ai_responsibility.md` — stamped **verbatim** from `templates/ai_responsibility_template.md`.
- `system/doctrine/doctrine_structure.md` — stamped **verbatim** from `templates/doctrine_structure_template.md`.

**Stamped is where they start, not where they stay.** All three are **authored at step 2a of
`setting_up_an_instance.md`**, one CTO lens each, and until that step runs an instance holds three
shapes rather than three rules. Both consumer satellites ran the whole layer by hand on 2026-08-19
because no step owned it; `[create]` is what makes the authoring safe — created if missing, never
overwritten, so a re-stamp cannot undo it.

**An honest emptiness is a finished state**, and it is not the same as an unrun step: an instance whose
subject the layer below already governs says so in the file and stops. The instance that holds the
shared core is the standing case, and records it in its own `kensaiapp.md`.

An instance's own **writing bar** is `system/doctrine/writing_bar.md` — **authored rather than stamped**,
which is why it is not in the three above. Every instance holds one: core states no bar to fall back
on, so an instance without this file has nothing binding how its documents read. Writing it is step 3
of `setting_up_an_instance.md`.

**A project does not hold its own writing bar**, and there is no per-project tenant of this file — a
writing bar sits at the instance altitude and nowhere else. It is the bar kensaiapp's own documents
hold, and a product's definition documents are kensaiapp's. The words a product shows its **users**
are a different object with a different owner: `<product>/docs/CONTENT.md` (§3).

An instance may also hold **topic doctrine** — `system/doctrine/<topic>_doctrine.md` — `[user]`. One
file per instance-wide topic that several or all of its projects read, where folding it into
`kensaiapp_doctrine.md` would bury a subject projects cite on its own. It is authored rather than
stamped, so no stamper creates or touches it, and an instance with none is complete. It adds what no
other file owns: it does not restate a stamped file, the writing bar or a core rule
(`<CORE>/doctrine/governance/single_source.md`). The instance's `doctrine_structure.md` lists each one
by name, because that file owns the names and this section owns which kinds may exist.

### App-level — the solar system that drives the projects' finish lines

The instance carries three things of its own at app level — a **bearing** (`michi.md`), a
**seedbed** (`nemawashi/`) and a **router station** (`shukuba/`). All three sit **directly under
`system/`** (siblings). Once there is upkeep to hold, handed over by a project, asked for by the
owner, or owed by an exception a run records that lapses on a date, a fourth file sits beside them: the **upkeep register** (`upkeep.md`), which is not a journey
item. There is **no `system/queues/`
folder** in the canonical instance:

- `system/michi.md` — 道 Michi, the instance's **Way(s)** (MANDATORY) — `[create]`, stamped from
  `templates/michi_template.md`. A *declaration*, not a queue (a Way is declared once, never retired).
  Mirrors one level down as the per-project `finish_line.md` (§2).
- `system/nemawashi/` — 根回し Nemawashi, the instance's **seedbed** — a **folder** (one file per seed, so
  a closed seed is moved whole; never struck through in a shared queue):
  - `system/nemawashi/README.md` — the seedbed's doctrine + lifecycle — `[create]`, stamped from
    `templates/nemawashi_template.md`.
  - `system/nemawashi/<date>_instance-setup.md` — the **setup seed**: the steps that follow the
    stamp (the writing bar, then the ordered experience pair) as a station checklist, projected from
    `setting_up_an_instance.md` § The steps, in order and not restated here — `[create]`, stamped by
    `spawn_satellite.py` from `templates/instance_setup_seed_template.md`. The one idea setup
    authors, so a new instance's seedbed is never empty. A **recommendation** — the owner may edit or
    delete it, so its absence in an existing instance is not a gap. Its items are walked by running
    the skill and ticking the item. **No station is opened.** A project's setup seed (§2) opens none either. The definition chain ticks its lines from what is on disk (`setting_up_a_project.md` § Then the journey).
  - `system/nemawashi/<seed>.md` — any other seed (`<seed>` = `<YYYY-MM-DD>_<slug>`) — `[user]`.
  - `system/nemawashi/unpicked/` — the candidate pool, holding any number at any time — `[create]` (directory stub).
  - `system/nemawashi/trail/` — seeds that **ripened into work** moved here — `[create]` (directory stub).
  - `system/nemawashi/drop/` — seeds that were **killed** moved here (ruled out, superseded, or abandoned before they were ever picked) — `[create]` (directory stub). Two bins rather than one, because a killed seed filed with the walked ones claims a walk that never happened, and the commit body that says otherwise is not where a reader looks. **A seedbed stamped before this row existed does not gain the bin from a re-run** — `_write_if_missing` leaves what is there and creates only what is absent — so it is satisfied lazily by the `mkdir -p` in `<CORE>/docs/journey_move.md` § Ensure the destination exists, on the first drop.
  Sibling to `michi.md`. Nemawashi exists at both levels; each project has its own in `journey/` (§2).
  Like a project's, this seedbed has a **pick** — an occupied root holds the active idea alone, an
  empty root means none is active, and the candidate pool sits in `unpicked/` — made and undone by
  hand here, since the pick skills are project-level (§ Native `.claude/` layer).
- `system/shukuba/` — 宿場 Shukuba, the instance's **router station** — a **folder** (one file per
  station, so a finished station is moved whole):
  - `system/shukuba/README.md` — the router's doctrine + lifecycle — `[create]`, stamped from
    `templates/system_shukuba_template.md`.
  - `system/shukuba/<station>.md` — the one active router station (`<station>` = `<YYYY-MM-DD>_<slug>`)
    — `[user]`. Names the shared cross-project thing, its **cross-project reached-when**, and a
    `currently active: <project>` pointer the Principal PM maintains by hand.
  - `system/shukuba/trail/` — finished router stations moved here by hand — `[create]` (directory stub).
  Sibling to `michi.md`. Shukuba exists at both levels **as two different kinds**: a project *walks*
  its own in `journey/` (§2) — opened from a Nemawashi checklist item, crossed by 飛び石 Tobiishi — while
  this one only *coordinates* across projects and is never walked. There is no `parked/` here: a router
  station has one destination, `trail/`.
- `system/upkeep.md` — the instance's **upkeep register** — `[user]`, written the first time a project
  hands over upkeep, the owner asks for a standing task, or a run records an exception that lapses on
  a date (the security skill's advisory exceptions). It holds the recurring work that outlives a
  project's finish line: re-checks on a cadence, and corrections due when the world changes. Each task gets one
  row naming the rule it serves, its cadence, when it was last done, when it is next due, and what
  reminds the owner. None of the three above can hold this work. The Michi is a declaration, a seed is
  walked once, and a router station coordinates projects. A project that kept the work in its own
  journey would never reach its finish line. The rule a task serves stays in its own file, and the register
  says only what to do and when. A task that ends is removed, and the commit says why.

- the **acceptance records' home** — `[user]`, created by the first record a person commits. Each file
  in it is one person's acceptance of one line a security report leaves for the PM. Where the home is
  and what shape a record takes are stated in `<CORE>/tools/acceptance_records.md`.

- `system/tests/` — the instance's **own checks over its own tree** — `[user]`. A test belongs here,
  not in the tool's own suite under `core/`, when what it checks is true of this instance only: its
  journey
  records, its project set, the allowlists tuned to them, its own `system/` files. `core/` ships to
  every instance and a release, where those records are absent, so a check of them under `core/`
  fails there for a reason that is no defect of the tool. The test of the tool stays in that suite, in
  its layer's folder, on
  inputs it builds itself; the check of this instance's tree is here, importing the tool by the
  `conftest.py` beside it. A file here is named `test_instance_<subject>.py`: pytest imports a test
  module by its bare name, so one sharing a name with a tool's suite breaks collection of both. Run
  as the suite map's `system-readers` suite.

**Not at app level:** 飛び石 Tobiishi · finish line — both project-level (§2). Nothing reaches the Michi,
so the instance has no terminus and no change-pipeline of its own.

---

## 2. Per-project — `system/projects/<name>/`

One folder per **managed engagement**. `project-stamp` scaffolds the skeleton (`project.md` +
the `finish_line.md` and `journey/` placeholders — the pipeline front door is the `journey/tobiishi/`
folder, holding the active Tobiishi `journey/tobiishi/<key>/`); the change-work content is authored
by the pipeline, never by setup. The one exception is the **setup seed** in the seedbed below —
the definition chain a project starts with, stamped rather than hand-written.

- `system/projects/<name>/project.md` — the project's card — `[create]` (drift-checked for `Product path:`
  presence). Its load-bearing field is the **`Product path:` binding**; template
  `templates/project_template.md`.
- `system/projects/<name>/doctrine/` — the project's own doctrine — `[create]`:
  - `system/projects/<name>/doctrine/<project>_doctrine.md` — the project's **domain doctrine**, stamped
    from `templates/project_doctrine_template.md`.
  - `system/projects/<name>/doctrine/ai_responsibility.md` — the project's **AI-responsibility doctrine**,
    stamped from `templates/ai_responsibility_template.md`.
  *(Project-level **doctrine** home is `doctrine/`. The product's own docs are `<product>/docs/`,
  reached through `project.md`'s Product path — a different thing from the project's own
  `docs/` below, which holds working records rather than doctrine or product documents.)*
- `system/projects/<name>/docs/` — the project's **working records** — `[create]` on demand, not
  stamped: a run record, an audit, a design package — what a session produced *about* the project's
  own work, which is neither doctrine (`doctrine/`, above) nor a product document
  (`<product>/docs/`, reached through `project.md`). Six projects carry one today. Absent until a
  project has something to keep; never created empty. `docs/nemawashi-refine/<seed>_report.md` is the
  Principal PM's answer to a retired seed, written by `nemawashi-refine` — here and not in the seed,
  because the seed is in `trail/` by then.
  `docs/stations-blind-review/<seed>_review.md` is a fresh run's blind read of a picked seed's route,
  written by `stations-blind-review` — here and not in the seed, because the review may edit no journey
  file. Its first lines name the commit it read; a later review of the same seed replaces it.
  `docs/seeds-from-idea/<YYYY-MM-DD>_<slug>_brief.md` is an idea cut's input, in the shape of
  `seeds-from-idea`'s `templates/brief.md`, which extends `<CORE>/templates/brief_template.md`. It is
  committed with the seeds it produced — the owner's call, 2026-10-24, so every cut keeps its input
  on record. Its `_report.md` sits beside it, in that skill's
  `templates/report.md` shape: what the cut did with each line of the ask, read by `nemawashi-refine`
  when the cut ran inside it.
- `system/projects/<name>/contexts/CONTEXT_PM.md` — the project's **per-project PM context** — `[create]`,
  stamped from `templates/context_template.md`. Holds **one item**: this project's current change from the
  PM's view (scope / FDR-fit / product-fit) — PM memory, **not** a journey mirror. Sits below the two PM
  loader layers as a project-scoped read; kept fresh by the change lifecycle (`tobiishi-open` overwrites,
  or `ad-hoc-plan` for a change opened by hand; `tobiishi-seal` marks it done), never hand-edited. The **only** per-role context setup stamps (§1 *Role layer*) — the
  other fourteen roles are stamped with none.
- `system/projects/<name>/finish_line.md` — the project's **finish line declaration** (MANDATORY — the
  product's "done", set by CPO) — `[create]`, stamped from `templates/project-templates/finish_line_template.md`. A *declaration*,
  not a queue — it mirrors the instance's `system/michi.md` one level down (§1). **No Michi** at project
  level (a project serves the instance's Way). Setup stamps the placeholder; `project-finish-line` fills it at
  station 2 of the setup seed, off the back of the settled PRD.
- `system/projects/<name>/finish_line_open_issues.md` — the finish line's **companion**, holding what the
  `project-finish-line` round could not settle for the owner to answer inline — `[user]` (written by the skill,
  never by setup), from `templates/project-templates/finish_line_open_issues_template.md`. **Transient**: the
  closing round removes it, and its **absence is the done signal** for the finish line.
- `system/projects/<name>/trail/finish_line/cycle-<N>.md` — each answered companion, retired whole before its
  answers are folded in — `[user]`, written by `project-finish-line`. Permanent: it is where the owner's
  decisions and their reasoning stay citable once the companion is rewritten or removed.
- `system/projects/<name>/journey/` — the project's **journey**: the work in motion toward the finish line.
  It runs **根回し Nemawashi (seedbed) → 宿場 Shukuba (current station) → 飛び石 Tobiishi (change units)**
  — each a **folder** with one active item and a `trail/` of finished ones (same lifecycle throughout;
  park-don't-strike). The active idea's **dynamic checklist** names its stations — there is no separate
  plan folder.
  - `journey/nemawashi/` — the **根回し Nemawashi** seedbed (a folder; the ideas that carry the product
    toward its finish line — one **active** idea carrying a dynamic checklist of its stations, plus
    **candidates**, held in `unpicked/` at any time whether or not one is active. A pick lifts one
    candidate out of `unpicked/` to the root, alone; no other candidate moves):
    - `journey/nemawashi/README.md` — the seedbed's doctrine + lifecycle — `[create]`, stamped from
      `templates/journey_nemawashi_template.md`.
    - `journey/nemawashi/<date>_define-the-product.md` — the **setup seed**: the recommended definition
      sequence as a station checklist, projected from `setting_up_a_project.md` § The flow at a
      glance and not restated here — `[create]`, stamped by `project-stamp` from the template the
      card's `Definition:` names: `templates/project-templates/setup_seed_template.md` for `full`,
      `templates/project-templates/setup_seed_prd_and_finish_line_template.md` for `prd-and-finish-line`, and none
      for `none`, whose seedbed starts empty. The one idea setup authors. A **recommendation** — the owner may edit or delete it, so
      its absence in an existing project is not a gap.
    - `journey/nemawashi/<idea>.md` — any other idea (`<idea>` = `<YYYY-MM-DD>_<slug>`) — `[user]`
      (authored as ideas arise, never by setup).
    - `journey/nemawashi/<idea>/` — the same idea, once a `shukuba-refine` run has written into it —
      `[user]`, moved whole: `seed.md` is the idea itself (the one file ever read as the seed), plus,
      per reviewed unit — a sealed or halted 飛び石 Tobiishi, or an ad-hoc merge — `<unit-key>_report.md` and
      `<unit-key>_recommendations.md`.
      Lazy — nothing converts a `<idea>.md` seed into this shape until the first report lands.
    - `journey/nemawashi/unpicked/` — the candidate pool, holding any number at any time — `[create]`
      (directory stub).
    - `journey/nemawashi/trail/` — finished ideas moved here — `[create]` (directory stub).
    - `journey/nemawashi/drop/` — ideas that were **killed** moved here — `[create]` (directory
      stub). Same reason `parked/` exists one folder over: a record has to say which thing
      happened, and an idea ruled out was not walked to the end.
  - `journey/shukuba/` — the **宿場 Shukuba** current station (a folder; exactly **one** active station
    in full — what it is, its reached-when, its guardrail):
    - `journey/shukuba/README.md` — the station's doctrine + lifecycle — `[create]`, stamped from
      `templates/journey_shukuba_template.md`.
    - `journey/shukuba/<station>.md` — the active station (`<station>` = `<YYYY-MM-DD>_<slug>`) — `[user]`.
    - `journey/shukuba/parked/` — stations set down **unreached**, waiting to be taken up again —
      `[create]` (directory stub). It exists because an unreached station in `trail/` would make that
      record claim a walk that never happened, so a set-down needs somewhere else to go. Nothing ever
      empties it: a parked station waits until someone opens it again.
    - `journey/shukuba/trail/` — reached stations moved here — `[create]` (directory stub).
  - `journey/tobiishi/` — the **飛び石 Tobiishi** change-unit area (a **folder**, not a file):
    - `journey/tobiishi/<key>/` — the active Tobiishi (`<key>` = `<YYYY-MM-DD>_<slug>`) — `[user]`
      (pipeline-authored, never created by setup). Holds the change arc, in order:
      `change_request.md` → `change_spec.md` → `change_design.md` → `tl_instruction.md` →
      `change_text.md` → `flow_findings/` → code → `changelog-report.md` → `code-integrity-report.md` →
      `security-report.md`. A Tobiishi whose `change_design.md` reads `**Needs a plan:** no` holds the same arc less `tl_instruction.md`, because the chain passed its plan step.
      A Tobiishi on the small lane, whose `change_request.md` reads `**Lane:** small`, holds a shorter arc:
      `change_request.md` → code → `changelog-report.md` → `code-integrity-report.md` →
      `security-report.md`. A Tobiishi relabelled full keeps the small run's `changelog-report.md` and
      `code-integrity-report.md` under `small_lane/` in its folder, beside the full lane's arc. A sealed
      small Tobiishi's `trail/<key>/` also holds `files_and_lines.md`, the files and lines it touched.
      A change planned by `ad-hoc-plan` from a brief also holds `ad_hoc_plan_brief.md`, its input,
      beside `change_request.md`, and an `ad-hoc-plan` run leaves `ad_hoc_plan_report.md` there,
      save the three stops its `SKILL.md` § *The run's report* names.
      A change folder may also hold `spec-review.md`, a fresh run's blind read of its `change_spec.md`, written and committed by `change-blind-review`.
      Once `development-specs`'s fold run has folded that review, the folder's `change_spec.md` carries a `**Review folded:**` line in its head, naming the review, and a last section, `## Review fold`, with one line for each of the review's findings.
    - `journey/tobiishi/trail/` — crossed stones: sealed Tobiishi moved here on seal — `[create]`
      (directory stub).
    - `journey/tobiishi/drop/` — Tobiishi dropped **unsealed** by `tobiishi-drop`, whole and unedited.
      The folder is created on the first drop and is not stamped by setup. Its branches are kept
      unmerged, so a dropped unit's work is never lost and never reaches `main`.
  **Finish line is *not* here** — it lives in `finish_line.md` above (a declaration, not a moving part).

**The binding field in `project.md`:**

```markdown
**Product path:** products/<product>                    # relative → internal product (instance-root-relative, no leading ../)
**Product path:** /Users/you/projects/trading-system   # absolute → external product (recommended)
```

`development-specs` / `development-design` / `development-plan` resolve `fdr.md` / `adr/` / `nfdr.md` under the
product's `docs/`, located through `<CORE>/tools/development_path.py`'s contract (`product_worktree` plus the
`Product path:` below its repo), not by hand. A **relative** `Product path:` is **instance-root-relative — no leading
`../`**: it is resolved against the worktree root (a *nested* checkout, `<repo>/.worktrees/<key>`), so
a leading `../` escapes the worktree and breaks resolution. Place an in-repo product under
`products/<name>`. An **external** product uses an **absolute** path (a leading `~/` counts, expanded to
the home directory) to its own git repo — never worktree-prepended. An absolute path that lands inside the
instance's own repo is **not** external: the tool reads it as one repo, like a relative one.


### When a project stops — it moves to the galaxy archive

§ 2 above describes a project's whole life except its end. A project stops in one of two ways, and
only one of them was ever named: it **settles**, having reached its finish line, or it is **taken out of
service** — finished, superseded, or simply stopped. Every real case in this galaxy has been the
second.

**Either way the folder moves whole to the galaxy archive**, which is the producer satellite's
`system/archive/projects/<instance>/<name>/` (the host's `system/satellites.md` § Producers names it).
The producer is the side that remembers — its `kensaiapp.md`
states that the producing side forgets each kaizen round while judging has to remember them all, and a
stopped project is that same forgetting one level up. **No instance keeps an archive of its own.**

**Namespaced by source instance, because names collide across the galaxy** — `product-definition`
exists in two instances today, and it is not the first name to have.

**The move is by hand, in one commit each side, and nothing inside the folder is edited.** The card,
finish line, doctrine and journey read exactly as they did on the day it was set down, because a project's
reasoning stops being evidence once it has been tidied. Park-don't-strike, applied to a whole project.

**Every entry carries an `ORIGIN.md`, and that is not decoration.** A move between instances is not a
`git mv` — it is a removal in one repo and an addition in another, so **the commits do not travel**.
The origin record names the source instance, the path it held there, and the SHA it was taken at, so
the history stays reachable. Without it the folder arrives with its reasoning cut in half.

**What does not move:** the product repo, which the archived card still points at; and records
elsewhere naming the project, which stay as written because they record what was true then. **What
must move with it:** every *live* statement that names the project as in service.

**One thing this does not answer, deliberately.** A project so entangled that live doctrine derives a
rule from it may cost more to move than the archive is worth — the host's own `scripts` was kept in
place for exactly that reason, with a banner in its card, and its ten inbound references are why. That
is the owner's call per project, not a rule.

---

## 3. Product — pointed to by `project.md`, inside or outside the instance

The **durable deliverable**: decision records + code. Travels as a unit — which is exactly why an
external product is clean. **Mapped 1:1 to a project.**

- `<product>/docs/fdr.md`, `<product>/docs/adr/`, `<product>/docs/nfdr.md` — decision records — `[user]`.
  They **stay with the product**; **never created by the stamper.**
- `<product>/docs/trail/<doc>/` — the **answer-trail** of the document `<doc>` names — `[user]`, written
  by the producing skill, never by the stamper. Permanent. The rule that puts it there is below.
- `<product>/docs/what_left.md` — the **what-left file**, listing what the product's finish line and PRD
  want that its code does not do — `[user]`, never created by the stamper. Its shape and the rules
  for changing it are below.
- `<product>/docs/threats.md` — the **threats file**, naming the product's trust boundaries and threat
  classes, which `development-security` reads on the change's branch and `shukuba-refine` checks at the
  start of its run for whether it states both parts — `[user]`, never created by the
  stamper. Its shape is `core/templates/product-templates/threats_template.md`.
- `<product>/…` — the product's own code + tests — `[user]`.

The stamper does **not** create product folders or decision records (user- / pipeline-authored).
`project-stamp` formalizes the project→product map via `Product path:`; a `project.md` lacking
`Product path:` is drift.

### A trail is not the document's sibling — it is filed under `trail/`

**A document's answer-trail lives at `<the document's own directory>/trail/<document-slug>/`.** It is
never a `<doc>_trail/` sibling of the document. This holds at every layer, so §1's instance documents
and §2's `finish_line.md` name their own paths against this rule and do not restate it.

| the document | its trail |
|---|---|
| `<product>/docs/{PRD,SRS,UXD,SDD,DESIGN,CONTENT}.md` and `<product>/docs/fdr.md` | `<product>/docs/trail/{prd,srs,uxd,sdd,design,content,fdr}/` |
| `system/doctrine/writing_bar.md` | `system/doctrine/trail/writing_bar/` |
| `system/experience/visual_direction.md` + `visual_restrictions.md` | `system/experience/trail/visual/` |
| `system/experience/voice_direction.md` + `voice_restrictions.md` | `system/experience/trail/voice/` |
| `system/projects/<name>/finish_line.md` | `system/projects/<name>/trail/finish_line/` |

**The slug is lower-case and names the document, not its file's case.** Six of the seven product
documents are upper-case on disk and the FDR alone is lower
(`core/launchers/companion-self-answer/launcher.sh`, "six of the seven documents are upper-case on disk
and the FDR alone is lower"), so a slug read off the case would be two conventions. Where one trail
serves a **pair** — the two experience halves — the slug names the half.

**What goes in it** is everything recording how that document reached its current state:
`cycle-<N>.md`, each answered companion retired whole by the producing skill; `self_answer-<N>.md`,
each `companion-self-answer` run's own report; and, in `trail/sdd/` only, `run-<N>.md`, the record of
one retired three-seat `product-sdd` conversation, beside `run-<N>.state.json`, that run's own
working file — not a record of what happened. Both are frozen, and the paragraph below says who still
reads them. The folder is the **document's** record rather than
one skill's, which is what lets more than one skill write into it without any of them owning it.
Their filename patterns do not collide, and a reader of `trail/<doc>/` sees the document's whole
history in one listing.

**A trail holds a record while it is still being written, not only once it closes** — the owner
reaffirmed on 2026-09-02 that the SDD's conversation record moves under `trail/`; that it lands
*here*, in the SDD's own trail rather than in a `trail/sdd_conversation/` sibling, was the call of
the PM run that walked it the same day (`03fe1879`). Which folder a file belongs in turns on **what
it records**, never on whether the recording has finished. The SDD's `run-<N>.md` was the case that
made the distinction worth stating, and the only one of the three patterns above whose recording was
still open while it sat here: the retired runner appended it after every round of a live run and read
it back at the next invocation to resume one, so it was the run's own state rather than a report
about it. That was a real difference from every other file here, and it was not a reason to keep the
record out — the membership test is the subject matter, and the record's subject is the SDD.
(`trail/sdd/` also took delivery of a file mid-run: the runner copied the answered companion to
`cycle-<N>.md` before any seat touched it. That file was finished when it landed, so it settled
*when* the folder was written to and not whether a still-open record may sit in it.) **What a live
record does oblige is its reader:** a folder holding several numbered patterns cannot be read by "the
highest-numbered file", so anything looking for it matches `run-<N>.md` by name —
`core/tools/reporters.py`'s `_sdd_record_text` filters on the `run-` prefix for exactly this reason.

**The archived run record is a frozen format, and this paragraph is its one in-tree statement.** The
three-seat conversation that wrote `trail/sdd/run-<N>.md` and `run-<N>.state.json` was retired after
commit `c87cd04af`; nothing writes either file now, and the records already on disk are read, never
edited. Two readers remain. `core/tools/chain_usage.py` reads both files and the background sessions
named after them. `core/tools/reporters.py`'s `read_sdd` reads the latest `run-<N>.md`. Two shapes of
the record are what `chain_usage.py` depends on:

- the seat block of the record's head, opened by the line `Seats, and the names they answer to:`, with
  one two-space-indented line per seat in the form `  - CTO — `<session-name>``, and likewise `CPO`
  and `CDO`;
- the default session name each seat answered to, `sdd-<project>-run<N>-<cpo|cto|cdo>`, which
  `chain_usage.py` consults only as its named fallback when a record states no name.

A reader cites this paragraph for either shape; no other file states them.

**Why not a sibling per document.** A directory holding seven documents then holds seven trails, and
the documents a person opens are outnumbered by the record of how they got there — measured on a
live product at 20 entries in `docs/`, of which 9 are trails and 11 are documents. One `trail/` costs
that listing one entry instead of seven.

**Why not a dot-folder inside `docs/`**, the other candidate the owner named. A leading dot means
*machinery* in this repo — `.claude/`, `.worktrees/`, `.git/` — and the answer-trail is content: it is
the authorization record a ratification cites (`core/doctrine/engineering/skill_evidence.md`, "each
retired answer `trail/prd/cycle-N.md`"). Hiding an audit record from `ls`, from a shell `*` glob, and
from a file tree is the opposite of what the record is for. `trail/` uncrowds the listing without
concealing anything.

**Why not a sibling of `docs/`**, the owner's other candidate. `docs/` is the one directory a product
repo gives this system; a second top-level entry spends the product's own root namespace on our
record-keeping, and the product's root is its stack's. It also does not generalise — the instance
documents in §1 have no `docs/` to sit beside, so that shape would need a second rule for them.

### The what-left file — the one place a product states what is still to build

**A product's what-left file lists what the product's finish line and PRD want that its code does not
do.** It lives at `<product>/docs/what_left.md`, and a reader tests for it with
`test -f <product>/docs/what_left.md`. The finish line is the one at `system/projects/<name>/finish_line.md`, for
the project mapped to the product, and the PRD is `<product>/docs/PRD.md`. The what-left file is the
one place a product's "what is left to build" is stated. Any other file that needs a product's build
state points at it rather than restating it. `core/doctrine/governance/written_forward.md` § 2, *A
file does not carry a build-state claim*, names the what-left file as an exception to that rule.

**Its shape is `core/templates/product-templates/what_left_template.md`.** The file holds an H1
heading and one lead sentence, then either entries or the empty marker. The heading and the lead
sentence are neither an entry nor the marker, so they never change which reading below applies.

**An entry is one wanted thing, written as a list item with three labelled fields.** Its first line
begins `- **Wanted:** `, and the other two fields follow it on two indented lines.

- `**Wanted:**` — one thing the product does, or one thing that is true of it, for its user or
  reader. It is written as a want, never as a step, a task or an order of work. "Add a `Task`
  dataclass to `domain/`" is a step and is not an entry. "The operator adds tasks to a project" is a
  want.
- `**Source:**` — the document that wants it and the section that says so: `Finish line` or `PRD`, then
  ` § ` and the section heading, adding the bolded item name where the section has named items, as
  in `PRD § Core Features, **Projects**`.
- `**Missing at:**` — one short commit SHA in an inline code span. It names a commit that `main`
  carries, at which the product's code does not do the wanted thing. It is set when the entry is
  added and is never rewritten.

**An entry holds only a want that the code can be shown to miss.** The product's finish line or PRD wants
the thing, and at the entry's `Missing at` commit, `git grep` over the product or running its code
shows that the code does not do it. A want that only the owner's judgement can pass or fail is not
such a thing, and it gets no entry. An entry names no station, seed, change unit or `journey/` path.
The file is not a plan and not a task list, and it carries no step and no order of work.

**An entry is added only by whoever changes the product's finish line or PRD.** This rule governs adding
to a what-left file that exists. It does not govern writing a product's first one.

**The CPO writes a product's first what-left file, with `skills/cpo/.claude/skills/first-what-left/`,
once the project's finish line is settled** (`finish_line.md` present, no `finish_line_open_issues.md`). The run writes
only where no file exists, and that skill's `SKILL.md` owns the rest.

**A Content Editor run removes an entry, and only once the entry's whole want is built.** One run does,
and it names its evidence in the removing commit's message, in a body line, one line per removed entry:
`Merged in <commit>: <the entry's Wanted text, verbatim>`.

- **`changelog-line` removes on the change's branch.** It is the chain's step after implementation, and
  it removes an entry the change wholly completes, so the removal reaches `main` in the merge that
  carries the wanted thing. Its `<commit>` is a commit on the change's branch at which the product's
  code does the wanted thing. It exists on `main` once the change merges, and no merge commit exists
  when the run reads.

A later reader finds the commit for any removed entry with `git log -p -- <product>/docs/what_left.md`.

**Reducing the file belongs to `changelog-line` alone, and reducing is all it does to the file.**
It never adds an entry, rewords one or reorders them, and the heading and lead sentence stay as they
are. No one else removes an entry, whether or not its thing has merged.

**A reader reads the product's state from what sits at `<product>/docs/what_left.md`.** The empty
marker is the line `Nothing is left to build.`, exactly, alone on its line.

| On disk at `<product>/docs/what_left.md` | Reads as |
|---|---|
| no file | **never given**. The product was never given a what-left file, and that says nothing about what the product lacks. |
| the file, holding one or more entries and no empty marker | **still to build**. The entries are what is left. |
| the file, holding the empty marker and no entry | **done**. Nothing the finish line or PRD wants is left to build. |
| the file, holding neither an entry nor the empty marker | **malformed**. It reads as neither done nor never given. |
| the file, holding the empty marker and one or more entries | **malformed**. It reads as neither done nor never given. |

A file with no entry and no marker reads as malformed rather than done, because malformed is the
reading that never claims a product is finished.

**The run that removes a product's last entry leaves the file in place, holding the empty marker.**
It never deletes the file. A deleted file reads as never given, which would turn a finished product
into one that was never given the file.

### The changelog — one file per product path records what changed for a user of a fresh clone

**A product path's changelog records each change to what a user of a fresh clone installs, runs,
types or reads there.** It lives at `<Product path>/CHANGELOG.md`, one file at the root of each
product path, where `Product path:` is the field on `system/projects/<name>/project.md`. Projects
whose cards give the same product path share that one file. None of them keeps a changelog of its
own.

**A product's state is read from two files.** The product path's `CHANGELOG.md` records what changed,
and its `docs/what_left.md` states what is left to build, read as § *The what-left file* sets out. A
product keeps no release-notes file.

**Its shape is `core/templates/product-templates/changelog_template.md`.** The template fixes the
file's headings, its groups and the form of one entry, and this section does not restate them.

**A change earns an entry when it alters what a user of a fresh clone installs, runs, types or
reads.** A launcher whose name changes earns one, because a user types that name. A change only dev's
own readers see earns none. A commit that only adds or changes tests is such a change, and so is a
red-phase commit whose green commit is the one a user sees.

**Every entry names one project.** Where the change's commit records the project it was made under,
the entry names that project. A commit records one by naming it in its subject, or through a trailer
naming a change unit or station that one project's journey holds. Where the commit records none, the
entry names one of the projects whose `Product path:` is the file's path. A change made under one
project to files under another project's path therefore names the project it was made under.

**Changes to the root files a fresh clone gets are logged in `core/tools/CHANGELOG.md`.** Those files
sit at the root of the instance: `pyproject.toml`, `uv.lock`, `.python-version`, `AGENTS.md`,
`CLAUDE.md`, `Containerfile`, `.gitignore`, `.gitattributes`, `.env.example`,
`.providers.toml.example` and `.telemetry.env`.

**Every changelog merges by union.** Every instance holds a root `.gitattributes` with one rule,
`CHANGELOG.md merge=union`. Where a branch and `main` both add entries at the same place, a merge
then keeps both sides' entries. It does not stop on a conflict, so a seal taking `main`'s advance
does not halt there.

**A product that is its own repository holds the rule in its own `.gitattributes`.** The instance
root's file covers every product inside the instance's repository, and it reaches no further,
because git reads attributes only from the repository a file belongs to. So
`core/tools/kensai/entrypoints/product-skeleton/launcher.sh` gives the root `.gitattributes` of a
product that is the top of a repository of its own the same rule, `CHANGELOG.md merge=union`, on
every real run that it does not refuse. It keeps the product's own lines whole and first. It gives
a product inside the instance none, because the instance root's file already covers it.

**Union keeps both sides of a conflicting place, whatever they hold.** Where one side rewords or
moves an entry beside the other side's addition, both versions stay, and the entry stands twice.
Where one side removes such an entry, the entry comes back. So a change that rewords, moves or
removes entries reads its changelog after taking `main`'s advance, and deletes what union kept.

**A change a clone must act on to keep working goes under `### Upgrading`.** After such a change, the
clone has to install something, re-run something or type something differently. The entry says what
to do.

**At a release cut, the entries under `## [Unreleased]` move under the release.** They move with
their groups to a new `## [<version>] - <YYYY-MM-DD>` heading that names the release. An empty
`## [Unreleased]` heading stays at the top of the file, so the changes made after the cut collect
under it until the next one.

---

## 4. Conditional — Docker sandbox

Required when the project uses sandboxed autonomous runs. All `[hybrid]`, stamped from
`templates/docker_sandbox_template.md` (substitute `<project>` / `<image-name>` / `<network-name>`).
Detection: `system/sandbox/` directory exists, or `scripts/sandbox-launch.sh` exists.

- `system/sandbox/Dockerfile`
- `system/sandbox/run.sh`
- `system/sandbox/DOCTRINE.md`
- `scripts/sandbox-launch.sh`

---

## 5. User-global (not in the instance tree)

Stored under `~/.claude/`, checked per-project. All `[create]`:
- `~/.claude/projects/<project-slug>/memory/MEMORY.md` — index stub.
- `~/.claude/projects/<project-slug>/memory/user_profile.md` — stamped from `templates/user_profile_template.md`.
- `~/.claude/projects/<project-slug>/memory/my_profile.md` — stamped from `templates/my_profile_template.md`.

> **Privacy guard.** `user_profile.md` / `my_profile.md` are stamped **verbatim** from their neutral
> templates — placeholder bodies only. A stamper must **never** transcribe the host machine's
> actual profile (`~/.claude/rules_parked/{user,my}_profile.md`) or personal session-context details into a
> fresh instance's memory (privacy leak). A new instance starts with empty profiles.

Project slug derivation: absolute project path with `/` replaced by `-`
(e.g., `/Users/you/projects/foo` → `-Users-you-projects-foo`).

Global loaders (`<CORE>/roles/loaders/<role>_global.md` — **sixteen** on disk, one per role with a
posture body, `qa` and `teacher` included) are shared across all projects — checked once, not
per-project.

### Machine state — never `[create]`

Nothing in the per-project rules above reaches these: no stamper creates one, no audit enumerates them,
and stamping a new instance must never install one. They exist **once per machine** and serve every
instance on it.

- `~/Library/LaunchAgents/<label>.plist` — what starts a program the machine runs on the system's
  behalf. The plist, not the program, is what makes that program a singleton: it names the one port and
  the one directory that the code — vendored under `core/tools/` — takes by argument.
- `~/.kensaiapp/telemetry/` — the raw run-telemetry stream. Unbounded, machine-specific, disposable:
  losing it costs a re-measurement, not a rebuild. **Not `~/.claude/telemetry/`**, which Claude Code
  already owns: it spools its own `1p_failed_events.*.json` there (five on this machine, dated from
  2026-08-18), and it sweeps `~/.claude` on its own retention schedule. A directory the vendor writes
  and rotates is a poor home for the only copy of a measurement.
- `~/.kensaiapp/pins/<id>/` — a pin: a copy of the host's `core/`, `.claude/` and `skills/` trees, and of whichever of
  `.python-version`, `pyproject.toml` and `uv.lock` the host's root holds, as they stood at the moment a
  launch made it, through `core/tools/pin.py`. Which pin a launch runs in
  is decided by the rules in `core/tools/pin_run.sh`. A run keeps the version it started on: a live edit to those trees or files made after the launch
  cannot reach it. A `build-idea` start that a run makes
  takes a new pin when the host has changed since the run's pin was made. Nothing deletes a pin; they
  accumulate until an owner clears them by hand. `KENSAIAPP_PINS_HOME` overrides the pins home for
  tests, so a suite never writes under the real path.
- `~/.claude/settings.json`, `env` key `CLAUDE_CODE_PLUGIN_DIRS` — the line that loads the kensaiapp
  side pane: it names the host's `<CORE>/tools/kensaiapp-panel` folder. With it, every Claude Code
  session on the machine loads the mod, and the pane opens only in a session whose project root is in an
  instance. One line serves every instance that binds this core, and no stamper writes it. Without it
  the mod simply does not load, and nothing else needs it.

**No tool may require machine state to exist.** A reader over an absent stream reports nothing; it does
not fail. And a stream being machine-local does not make what is *derived* from it machine-local — a
comparison drawn from one is a document, it is evidence, and it belongs in a repo.

---

## 6. Migration map

When the audit finds a file **missing at its canonical path but present at an old path**, the Fix phase uses `git mv` instead of creating a new file. After moving, the fix updates all path references in template-owned files from old → new.

| Old path | New canonical path |
|---|---|
| `.claude/skills/project-scaffold/` | `skills/interactive-product/.claude/skills/project-stamp/` |
| `.claude/skills/shukuba-park/` | `skills/pm/.claude/skills/shukuba-park/` |
| `.claude/skills/verify-before-claim/` | `skills/developer/.claude/skills/verify-before-claim/` |
| `.claude/skills/development-audit/` | `skills/kensaiapp-auditor/.claude/skills/development-audit/` |
| `.claude/skills/companion-self-answer/` | `skills/companion/.claude/skills/companion-self-answer/` |
| `system/doctrine/roles/loaders/<role>.md` | `system/loaders/<role>.md` |
| `system/doctrine/roles/CROSS_ROLE.md` | `system/CROSS_ROLE.md` |
| `system/loaders/<role>_<project>.md` | `system/loaders/<role>.md` (drop project slug) |
| `system/contracts/CROSS_ROLE.md` | `system/CROSS_ROLE.md` |
| `system/roles/loaders/<role>.md` | `system/loaders/<role>.md` |
| `system/roles/CROSS_ROLE.md` | `system/CROSS_ROLE.md` |
| `system/doctrine/writing_bar_trail/` | `system/doctrine/trail/writing_bar/` |
| `system/experience/visual_trail/` | `system/experience/trail/visual/` |
| `system/experience/voice_trail/` | `system/experience/trail/voice/` |
| `system/projects/<name>/agari_trail/` | `system/projects/<name>/trail/finish_line/` |
| `system/projects/<name>/trail/agari/` | `system/projects/<name>/trail/finish_line/` |
| `system/projects/<name>/agari.md` | `system/projects/<name>/finish_line.md` |
| `system/projects/<name>/agari_open_issues.md` | `system/projects/<name>/finish_line_open_issues.md` |
| `skills/cpo/.claude/skills/project-agari/` | `skills/cpo/.claude/skills/project-finish-line/` |
| `system/projects/<name>/trail/dod/` | `system/projects/<name>/trail/finish_line/` |
| `system/projects/<name>/dod.md` | `system/projects/<name>/finish_line.md` |
| `system/projects/<name>/dod_open_issues.md` | `system/projects/<name>/finish_line_open_issues.md` |
| `skills/cpo/.claude/skills/project-dod/` | `skills/cpo/.claude/skills/project-finish-line/` |

*(The instance-wide `CONTEXT_<ROLE>.md` relocation rows are **removed** — setup no longer stamps a
context there. Legacy contexts are handled report-only, below.)*

> **The `CLAUDE.md` split is report-only — NOT in the auto-move table above.** An older instance
> carries one root `CLAUDE.md` holding both its routing and its identity. It does not move to one
> path: its identity sections (title, what this is about, prime directives, and anything else true
> of that instance alone) are carried by hand into `kensaiapp.md`, `AGENTS.md` is stamped from the
> template, and `CLAUDE.md` is then replaced by the template's one-line import of `AGENTS.md`
> (§1 Root).

After moving the last file out, `system/doctrine/roles/`, `system/contracts/`, and `system/roles/` become empty and are removed by git automatically. (`system/doctrine/` itself remains — it holds the instance-shared doctrine files in §1.)

> **Legacy change-work relocation is report-only — NOT in the auto-move table above.** Nothing
> auto-moves legacy change-work folders (an old shared `system/requirements/<date>_<slug>/`,
> or a per-project `requirements/`) into the new per-project `journey/tobiishi/<key>/`. Repair **reports
> the potential-to-move and Product performs the move** (non-destructive). The canonical change unit is
> the Tobiishi folder `journey/tobiishi/<key>/` (§2); intake is the Tobiishi — there is **no `inbox.md`**.

> **Legacy single-file Shukuba → folder is report-only — NOT in the auto-move table above.** An older
> instance carries `journey/shukuba.md` as a single file. The canonical shape is now a **folder**
> (`journey/shukuba/` with `README.md` + `trail/`, §2). Setup does **not** auto-move the single file into
> the folder — its content is a filled station, not the folder's README doctrine, so a blind `git mv`
> would clobber. Repair **reports** the relocation; Product moves the content into the folder's active
> `<slug>.md` and lets setup create the `README.md` + `trail/`. **Legacy 方針 Hoshin is obsolete** — the
> hoshin layer was dropped in favor of the active idea's dynamic checklist; a legacy `journey/hoshin.md`
> or `journey/hoshin/` is reported for removal, not migrated.

> **Legacy instance-wide contexts are superseded — report-only, NOT auto-moved.** A context a
> `system/loaders/` overlay reads is the instance's own (§1 *Role layer*) and is **never legacy** —
> everything below is about the files no overlay reads. The stamped context shape is now **per-project
> PM only** (§1 / §2): a legacy non-PM `CONTEXT_<ROLE>.md` no overlay reads is **obsolete** (removed, not
> migrated — like legacy Hoshin above), and a legacy instance-wide `system/contexts/CONTEXT_PM.md` has
> **no project to auto-assign to**. So the instance-wide `CONTEXT_<ROLE>` relocation rows are gone from
> the auto-move table. Repair **reports** each such file (or older `.../roles/contexts/…`): Product
> removes the obsolete non-PM ones and places the PM one under the owning `system/projects/<name>/contexts/`.

> **A product's `<doc>_trail/` → `docs/trail/<doc>/` is report-only — NOT in the auto-move table
> above.** The four rows added there are instance files, which this skill owns. A product repo is not
> its to touch — §3, "The stamper does **not** create product folders" — so the seven product trails
> (`prd`, `srs`, `uxd`, `sdd`, `design`, `content`, `fdr`) are **reported** and Product performs the
> move. **The move is one `git mv` per trail that exists, and nothing else**, because the cycle files
> keep their names and no producing skill reads a path out of them:
>
> ```bash
> cd <product> && mkdir -p docs/trail
> for d in prd srs uxd sdd design content fdr; do
>   [ -d "docs/${d}_trail" ] && git mv "docs/${d}_trail" "docs/trail/$d"
> done
> ```
>
> Each `docs/<DOC>_self_answer_<N>.md` moves in the same pass to
> `docs/trail/<doc>/self_answer-<N>.md`, keeping its `<N>`.
>
> **Until a product is moved, its next run starts a second trail** — the producing skill numbers
> cycles by listing `docs/trail/<doc>/`, finds it absent, and writes `cycle-1.md` there while the old
> folder keeps cycles 1..N. That is a split record rather than a lost one, and the `git mv` above
> still repairs it, at the cost of renumbering by hand. Move a product before its next definition run
> rather than after.

> **A product's `docs/sdd_conversation/` → `docs/trail/sdd/` is report-only — NOT in the auto-move
> table above.** Same reason as the block above it: a product repo is not this skill's to touch, so
> the relocation is **reported** and Product performs it. The SDD's conversation record records how
> the SDD reached its current state, so it joins the SDD's own trail rather than taking a slug of its
> own — § 3, *A trail is not the document's sibling*, whose slug names a document.
>
> **The move is the record files, not the directory, and the renumber comes first.** A product that
> has run `product-sdd` already has a `docs/trail/sdd/`, and `git mv <dir> <existing-dir>` nests the
> source inside the destination rather than merging into it. Two states break a straight loop, and
> this block predicts both of them itself — each reproduced in a scratch repo, 2026-09-02:
>
> - **The destination already holds a `run-<N>.md`**, which is what a window run mints there
>   (below). `git mv` will not overwrite it: `fatal: destination exists`, exit 128. **Renumber by
>   hand before the loop, never after** — once the loop has half run, nothing on disk tells the two
>   numberings apart.
> - **The record is untracked**, because a run the retired runner interrupted mid-way left its
>   files on disk uncommitted. `git mv`
>   refuses that too: `fatal: not under version control`. Staging the folder first clears it.
>
> ```bash
> ls <product>/docs/trail/sdd/run-*.md          # an <N> that also arrives → renumber by hand first
> mkdir -p <product>/docs/trail/sdd
> git -C <product> add docs/sdd_conversation    # an interrupted run's record is untracked
> for f in <product>/docs/sdd_conversation/run-*.md; do
>   n=$(basename "$f")
>   git -C <product> mv "docs/sdd_conversation/$n" "docs/trail/sdd/$n" || break
> done
> rmdir <product>/docs/sdd_conversation         # refuses while anything is left — that is the signal
> ```
>
> `git -C <product>` rather than `cd <product> && git …`, which trips the harness's *changes
> directory before running git* guard (`commit_format.md` § *Never `cd` into a repo to run git*);
> and `|| break`, so the first refusal stops the loop instead of printing one `fatal:` per file and
> leaving a half-migrated tree behind two lines of stderr.
>
> Each `run-<N>.md` keeps its `<N>` unless the renumber above moved it, and `cycle-<N>.md` /
> `self_answer-<N>.md` are already in that folder without colliding with it.
>
> **No run is live to be disturbed.** The runner that read this record as its resume surface at the
> next invocation was retired after `c87cd04af` (§ 3), so the records are frozen and the move can
> happen at any time.
>
> **Until a product is moved, its record is not read.** `core/tools/reporters.py` and
> `core/tools/chain_usage.py` read `docs/trail/sdd/` and nowhere else, so a product still holding
> `docs/sdd_conversation/` has records neither of them sees. The recipe above repairs that.

### Reference-only path migrations

These are **paths that are referenced from inside template-owned files but never moved by this skill** — global ones under `~/.claude/`, outside the project tree, skills-layer files that moved into `<CORE>`, and prompts that moved out of `<CORE>/prompts/` into the one skill that reads them. The stale-reference sweep must rewrite them wherever they appear — including in CONTEXT files and in `CROSS_ROLE.md`'s own canonical-body pointer.

| Old referenced path | New canonical path |
|---|---|
| `~/.claude/loaders/<role>_global.md` | `<CORE>/roles/loaders/<role>_global.md` |
| `<CORE>/templates/project-templates/agari_template.md` | `<CORE>/templates/project-templates/finish_line_template.md` |
| `<CORE>/templates/project-templates/agari_open_issues_template.md` | `<CORE>/templates/project-templates/finish_line_open_issues_template.md` |
| `<CORE>/templates/project-templates/dod_template.md` | `<CORE>/templates/project-templates/finish_line_template.md` |
| `<CORE>/templates/project-templates/dod_open_issues_template.md` | `<CORE>/templates/project-templates/finish_line_open_issues_template.md` |
| `~/.claude/contracts/CROSS_ROLE.md` | `<CORE>/roles/CROSS_ROLE.md` |
| `~/.claude/rules/<name>.md` | `~/.claude/rules_parked/<name>.md` |
| `.claude/skills/_shared/commit-via-builder.md` | `<CORE>/doctrine/governance/commit_via_builder.md` |
| `.claude/skills/_shared/journey-move.md` | `<CORE>/docs/journey_move.md` |
| `.claude/skills/_shared/seed-cut-run.md` | `<CORE>/prompts/principal_pm_cut_seeds_run.md` |
| `<CORE>/prompts/cdo_create_design.md` | `<CORE>/../skills/cdo/.claude/skills/product-design/prompts/rich.md` |
| `<CORE>/prompts/cdo_create_uxd.md` | `<CORE>/../skills/cdo/.claude/skills/product-uxd/prompts/rich.md` |
| `<CORE>/prompts/cdo_create_visual_experience.md` | `<CORE>/../skills/cdo/.claude/skills/experience-visual/prompts/rich.md` |
| `<CORE>/prompts/content_manager_create_content.md` | `<CORE>/../skills/content-manager/.claude/skills/product-content/prompts/rich.md` |
| `<CORE>/prompts/content_manager_create_voice_experience.md` | `<CORE>/../skills/content-manager/.claude/skills/experience-voice/prompts/rich.md` |
| `<CORE>/prompts/content_manager_create_writing_bar.md` | `<CORE>/../skills/content-manager/.claude/skills/kensaiapp-writing-bar/prompts/rich.md` |
| `<CORE>/prompts/cpo_create_prd.md` | `<CORE>/../skills/cpo/.claude/skills/product-prd/prompts/rich.md` |
| `<CORE>/prompts/cto_create_sdd.md` | `<CORE>/../skills/cto/.claude/skills/product-sdd/prompts/rich.md` |
| `<CORE>/prompts/cto_create_srs.md` | `<CORE>/../skills/cto/.claude/skills/product-srs/prompts/rich.md` |
| `<CORE>/prompts/principal_architect_create_architecture.md` | `<CORE>/../skills/principal-architect/.claude/skills/product-architecture/prompts/rich.md` |
| `<CORE>/prompts/principal_pm_create_fdr.md` | `<CORE>/../skills/principal-pm/.claude/skills/product-fdr/prompts/rich.md` |
| `<CORE>/prompts/principal_pm_set_up_product.md` | `<CORE>/../skills/interactive-product/.claude/skills/product-card/prompts/rich.md` |
| `<CORE>/prompts/pm_shukuba_refine.md` | `<CORE>/../skills/pm/.claude/skills/shukuba-refine/prompts/rich.md` |
| `<CORE>/prompts/pm_split_seed.md` | `<CORE>/../skills/pm/.claude/skills/stations-from-seed/prompts/rich.md` |
| `<CORE>/prompts/principal_pm_cut_seeds_from_docs.md` | `<CORE>/../skills/principal-pm/.claude/skills/seeds-from-product-docs/prompts/rich.md` |
| `<CORE>/prompts/decide_companion_answers.md` | `<CORE>/../skills/companion/.claude/skills/companion-self-answer/prompts/rich.md` |
| `<CORE>/launchers/product-setup/launcher.sh` | `<CORE>/launchers/product-card/launcher.sh` |
| `<CORE>/../skills/interactive-product/.claude/skills/product-setup/` | `<CORE>/../skills/interactive-product/.claude/skills/product-card/` |
| `<CORE>/../skills/interactive/.claude/skills/ad-hoc-plan/` | `<CORE>/../skills/tech-lead/.claude/skills/ad-hoc-plan/` |
| `<CORE>/launchers/chain-development/launcher.sh` | `<CORE>/launchers/change/launcher.sh` |
| `<CORE>/launchers/development/launcher.sh` | `<CORE>/launchers/change/launcher.sh` |
| `<CORE>/launchers/chain-change/launcher.sh` | `<CORE>/launchers/walk/launcher.sh` |
| `<CORE>/launchers/chain-product/launcher.sh` | `<CORE>/launchers/product-docs/launcher.sh` |
| `<CORE>/launchers/chain-agari/launcher.sh` | `<CORE>/launchers/prd-and-finish-line/launcher.sh` |
| `<CORE>/launchers/prd-and-dod/launcher.sh` | `<CORE>/launchers/prd-and-finish-line/launcher.sh` |
| `<CORE>/doctrine/engineering/testing_python.md` | `<CORE>/doctrine/engineering/languages/python/testing.md` |
