# How to

Each entry is one line, then how to do it in a session, then from the terminal. Every command runs
from the instance root. In a satellite, read every `core/` path as `$CORE`, as
[How to create an instance](#how-to-create-an-instance) shows. The README says what
KensaiApp is; the [architecture overview](architecture.md) says how it is organised.

In a session, a skill needs its group first, `/add-dir skills/<group>`. A launcher gives its run the
group itself.

## How to install what KensaiApp uses

Run the setup script from the clone's root. On a Mac it checks the machine and the clone, and asks
before each change. For CI, or on Linux, add `--unattended`: it asks nothing and installs nothing.

```bash
/bin/bash onboarding/setup.sh
/bin/bash onboarding/setup.sh --unattended
/bin/bash onboarding/doctor.sh             # only reports which tools the machine has
```

### What the setup script installs, and where

Each change is asked about first, and a no leaves it out. Most of them are outside the clone:

| What | Where |
|---|---|
| `.providers.toml` | The clone's root |
| KensaiApp's commit hooks | The clone's own git settings, `.git/config`: `core.hooksPath` points at `core/githooks` |
| Homebrew, when it is missing | `/opt/homebrew` on Apple silicon, `/usr/local` on Intel. Its startup line goes in `~/.zprofile`, or `~/.bash_profile` for bash |
| uv, git, Claude Code, Podman, Tart, the three scanners, Node, scc and ShellCheck | Homebrew's folder, for every user of the Mac |
| Chromium, for a project whose scenarios open a browser | `~/Library/Caches/ms-playwright`, in your home folder |
| The journey server, for this clone | Claude Code keeps it in `~/.claude.json`, under this clone's path. Codex has no per-clone setting: it goes in `~/.codex/config.toml`, for every session |
| The journey server, for every session | `~/.claude.json` for Claude Code (user scope), `~/.codex/config.toml` for Codex |
| ka-telemetry 0.4.1 | `~/.kensaiapp/venv`, in your home folder |

It never writes over a file that is already there. The unattended form installs nothing: it writes
only `.providers.toml`, when the clone has none, and the hooks setting.

### What it needs first

It needs uv, git, and Claude Code or Codex. KensaiApp runs its Python, and its own tests, through uv.
The first run downloads the Python `.python-version` names, 3.14, when your machine lacks it, so it
needs the network. Without uv, a launcher stops and says how to install it.

Some parts need more. The setup script offers the scanners and Node, and Podman, Tart or Chromium where a
project in the clone needs it:

| To use | You need |
|---|---|
| The security step's scanners | `osv-scanner`, Semgrep and `gitleaks`. Without one, its report says that scanner did not run |
| KensaiApp's own tests, or a JavaScript or TypeScript product's tests | Node 22.7.0 or later |
| A walk's code-quality step | scc 4.1.0, Lizard 1.26.1, jscpd 5.4.3 with Node 18 or later, rust-code-analysis-cli 0.0.25, which `cargo` builds and so needs Rust, and ShellCheck 0.12.0, each at exactly that version. The setup script offers scc and ShellCheck, and names the install of the other three. `/bin/bash onboarding/doctor.sh --help` gives each install command. Without one, or at another version, the walk halts at that step, unless it runs with `--gate-owners-mac` |
| The panel, or installing telemetry by hand | A `python3` of 3.13 or later first on your `PATH` |
| Tests in a container, for a product whose CI runs on Linux | Podman, with its machine running on a Mac: `podman machine start` |
| Tests in a macOS guest, for a product whose CI runs on macOS or that holds Swift | Tart, and the guest `core/doctrine/engineering/languages/swift/environment.md` sets up |
| The `codex` provider | The `codex` command |
| The `gemini` provider | The `agy` command |
| The `ollama` provider | An Ollama server, at `http://localhost:11434` or at `KENSAIAPP_OLLAMA_URL` |
| The `hf` provider | A line `HF_TOKEN=<your token>` in `~/.env` |

A product's own tests run its card's `Test command:`, not KensaiApp's.

## How to run KensaiApp's own tests

Run the core's suite from the instance root. It needs uv, git, Node, `ps` (on Debian, the `procps`
package) and Chromium, which the Behave starter's browser scenario opens. `/bin/bash
onboarding/doctor.sh` says whether Chromium is there. Install it once on each machine, from inside a
`.behave` folder, such as tracker17's:

```bash
cd products/tracker17/.behave
uv run --locked playwright install chromium
```

On a bare Linux machine, Chromium also needs system libraries. Install them once, as root, from the
same folder, with `uv run --locked playwright install-deps chromium`. On Debian, install the
`libatomic1` package first: Playwright itself needs it to start.

```text
Run KensaiApp's own tests.
```

```bash
uv run --locked pytest core/tools/ core/launchers/
uv run --locked pytest core/mcp/
uv run --locked pytest -c core/pytest.ini onboarding/
```

The first runs the tools and the launchers, the second the journey server, the third the setup
script and the doctor. Only the first run needs the network, to fetch the Python, the locked test
tools and the Behave starter's packages. The tests themselves run with none. Expect about seventeen
thousand tests, most of them in the first suite.

In a container, start it with an init process: `podman run --init` or `docker run --init`. Without
one, a process that has ended is never cleared, and the tests that wait for one to end fail.

## How to ask a role for help

Start your message with the role's prefix.

```text
> pm: what should be done next on my-app?
```

Every prefix is in the [Loader map](../AGENTS.md#loader-map) of your `AGENTS.md`.

## How to give a session a group of skills

A session sees only the skills you give it, one group per folder under `skills/`.

```text
/add-dir skills/interactive
```

```bash
claude --permission-mode acceptEdits --add-dir <host-path>/skills/interactive
```

A role's own skills sit in a group of its name, such as `skills/tech-lead`. The PM's, the Principal
PM's and the Scrum Master's need no group: a session started at the root reaches them, and runs their
moves when you ask. Two groups are not a role's:

| Group | Skill | What it does |
|---|---|---|
| `interactive` | `agent-invoke` | Hands work to an agent in the background ([How to hand work to an agent](#how-to-hand-work-to-an-agent)) |
| | `companion-answer` | Walks a document's open questions with you, one at a time, and writes your answers in |
| | `session-close` | Moves what a session produced onto the files that keep it |
| | `skill-creator` | Creates or changes a skill |
| | `skill-evals-creator`, `skill-evals-trigger` | Write a skill's evals, and tune when it triggers |
| `experimental` | `kaizen-audit` | Audits a pipeline skill through something it produced, with blind auditors |
| | `skill-evals` | Runs a skill's evals |

## How to set up a project

One conversation writes the project's card, then starts the run that writes as much as you chose:
the whole definition under *everything*, the PRD and the finish line under *just what it is and when
it's done*, and no run under *nothing*.

```text
/add-dir skills/interactive-product
/project-setup
```

If that run stops, or leaves something for you, answer it and start the same launcher again. It
carries on from where it stopped:

```bash
core/launchers/product-docs/launcher.sh <project>          # everything
core/launchers/prd-and-finish-line/launcher.sh <project>   # just what it is and when it's done
```

Once the finish line is settled, start the product's list of what is left to build, once:

```bash
core/launchers/skill/launcher.sh first-what-left <project>
```

The card's `Type:` says what the product is, `software` or `no-code`, and its `Definition:` how much
is written before the code. Change either on the card.

## How to walk a project's journey

Start the walk, and run it again to carry on from what is on disk.

```text
> build idea for my-app
```

```bash
core/launchers/build-idea/launcher.sh <project>
core/launchers/walk/launcher.sh <project>
```

`build-idea` runs the next moves the route's last review left, as a queue. `walk` takes one change
from its station to its seal. The moves and who makes each are in the architecture overview's
[From requirements to a product](architecture.md#from-requirements-to-a-product).

## How to stop a walk, and start it again

Each launcher takes `--stop`. Running it again with no flag carries on; a stopped step starts over.

```text
> stop the walk on my-app
```

```bash
core/launchers/walk/launcher.sh <project> --stop
core/launchers/build-idea/launcher.sh <project> --stop
```

`walk --stop` stops every run in flight and keeps the state. `build-idea --stop` stops its queue,
and a change it already started walks on to its end.

## How to run one skill on its own

Any skill with a `launcher.md` beside its `SKILL.md` runs on its own.

```text
> refine the route for my-app
```

A journey move needs no group: the session starts the role that owns it, and then tells you which
role did what.

```bash
core/launchers/skill/launcher.sh shukuba-refine <project>
core/launchers/skill/launcher.sh seed-pick <project>
core/launchers/skill/launcher.sh seeds-from-product-docs <project>
```

`--dry-run` prints what the launch would run and starts nothing.

## How to hand work to an agent

Ask the session to hand research, a plan or a bounded change to a background agent.

```text
/add-dir skills/interactive
> hand the research on X to an agent
```

The agent picks its model, commits what it produces and writes `delegate-report.md`. Not for work a
launcher already does. More: the README's [Hand work to an agent](../README.md#hand-work-to-an-agent-agent-invoke).

> [!TIP]
> **Work with one session, and let it delegate.** Ask it to hand research, a plan or a bounded change
> to a background agent. It picks a model for the work, and the agent commits what it produces.

## How to see where things stand

Open the panel.

```text
/kensaiapp-panel
```

```bash
python3 core/tools/journey_status.py --repo .
```

The second writes a page of every journey to `system/logs/journey_status.html`, with every place it
has drifted from the model. It only reads. The panel itself is in the README's
[See the walk](../README.md#see-the-walk).

## How to add the journey server

The setup script offers to add it, for this clone or for every session. To add it yourself, run one
line from the instance root, in Claude Code or in Codex:

```bash
claude mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py
codex mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py
```

To have it in every session, wherever it starts, add it with absolute paths, and in Claude Code with
`--scope user`:

```bash
claude mcp add --scope user kensaiapp -- <instance-root>/core/tools/locked_python.sh <instance-root>/core/mcp/kensaiapp_server.py
```

Put the instance root's absolute path in place of `<instance-root>`. To give one seat only its own
moves, end the line with `--role pm`, `--role principal-pm` or `--role scrum-master`. Then ask the
session where a project stands, or for the move you want.

Added with no role, it also serves the Tech Lead's skills, which a new session shows as
`kensaiapp:development-plan` and `kensaiapp:ad-hoc-plan`. Claude Code asks you to approve each one
the first time, unless you run in auto mode.

If you added it before as `kensaiapp-journey`, it no longer starts. Remove it, with the `--scope` you
added it at, and add it again under its new name:

```bash
claude mcp remove kensaiapp-journey
codex mcp remove kensaiapp-journey
```

## How to collect telemetry

Install [ka-telemetry](https://github.com/eyalgo/ka-telemetry) once, start its receiver, and every
launched run sends what it costs. The setup script offers to install it, ka-telemetry 0.4.1, in
`~/.kensaiapp/venv`. To install it by hand instead, run the first two lines below.

```bash
python3 -m venv ~/.kensaiapp/venv
~/.kensaiapp/venv/bin/pip install ka-telemetry==0.4.1
mkdir -p ~/.claude/tools/otel-receiver
~/.kensaiapp/venv/bin/ka-telemetry receive --port 4318 --dir ~/.kensaiapp/telemetry \
  --publish-endpoint ~/.claude/tools/otel-receiver/endpoint
```

Leave the receiver running in its own terminal. For your own sessions to send theirs too, run once,
while it runs (`--remove` undoes it):

```bash
~/.kensaiapp/venv/bin/ka-telemetry turn-on --settings-file ~/.claude/settings.json
```

The same install feeds the developer's [context cap](glossary.md#context-cap). What is collected:
[Telemetry](under-the-hood.md#telemetry) under the hood.

## How to tell why a run stopped, and what to do

Ask the session. It reads the stop and tells you what to do.

```text
> why did the walk on my-app stop?
```

When the panel names an act owed by you, do it, then tell the session in your own words:

<p align="center"><img src="images/reply-with-the-owners-act.png" alt="A Claude Code prompt reading: push ka-reader, wait for success, then read reached-when 3 with QC-25's command on that run. after that, resume build-idea on ka-reader." width="100%"></p>
<p align="center"><sub>A reply to an act owed. From a real instance, 2026-10-14.</sub></p>

Then settle the cause and run the same launcher again. The usual stops:

| It stopped because | What to do |
|---|---|
| A change wrote a `halt_report.md` | Make the numbered decision in the document it belongs to, then run `walk` again. To drop the change instead: `core/launchers/skill/launcher.sh shukuba-refine <project>` |
| The security step stopped (`security-stopped`) | Its `security-report.md` says which fix it needs and which record forbids it. Make the call there, then run `walk` again |
| `build-idea` stopped at an act owed by you | Do what the row asks, then run `build-idea` again |
| A station's bar changed twice | Not done: run `build-idea` again. Done: ask the session to close the station on my-app, then run `build-idea` |
| A document's questions could not be settled | Read its trail, and write the fault down as a finding |
| A developer run hit its context limit twice on one task | Run `walk` again with a larger `--context-cap <tokens>` (default 250000) |
| The provider did: a limit, an overload | Wait, or choose another provider, then run the launcher again |
| The change's whole suite failed at the close (`close-suite-red`) | The stop names the tests that failed, and the full output is in `system/logs/`. Settle the cause, then run `walk` again |
| `main`'s own scenarios fail before the change (`qa-main-red`) | The walk has already run `dependency-repair` once. Fix the product's `main`. For a new advisory, `core/launchers/skill/launcher.sh dependency-repair <project>` |
| `environment-not-ready` | Fix the install the product's CI describes |
| `environment-decision-owed` | Record where the gates run in the product's `docs/nfdr.md` § 8, or run again with `--gate-owners-mac` |
| KensaiApp itself broke (`machinery`) | Read the run's log under `system/logs/`, and write it down as a finding |

Every end and stop is listed in the opening comments of `core/tools/chain.py` and in
`core/doctrine/flow/step_outcome_contract.md`.

## How to choose the provider

Name it in `.providers.toml`, or force one for a run.

```bash
core/launchers/walk/launcher.sh <project> --provider codex
```

`KENSAIAPP_AGENT_PROVIDER` forces one the same way, and the flag wins. With no entry for what you
launch, the launch is refused. `cold-read`, `launch-eval-fix`, `launch-skill-evals`, `product-card`
and the kaizen scripts run on Claude only. More: [Models and providers](under-the-hood.md#models-and-providers) under the
hood.

## How to set a skill's intelligence

Each skill's model and effort are set per provider, in its `intelligence/<provider>.md`. A skill with
no file for the provider you launch on is refused. More: [Models and providers](under-the-hood.md#models-and-providers)
under the hood.

## Advanced

### How to answer what a run left open

What a run could not settle sits beside its document, in a file like `PRD_open_issues.md`. Answer it
one item at a time:

```text
/add-dir skills/interactive
/companion-answer
```

It writes and commits each answer, and names the launcher to run again.

### How to set the instance's experience

Two skills write what every product may look like and sound like, the visual half first.

```text
/add-dir skills/cdo
> cdo: /experience-visual

/add-dir skills/content-manager
> content-manager: /experience-voice
```

```bash
core/launchers/skill/launcher.sh experience-visual
core/launchers/skill/launcher.sh experience-voice
```

Run them again, in the same order, to revise it. `experience-visual` needs `npx` and `node`.

### How to create an instance

A script stands up a satellite, an instance that reads its host's core, and files a seed in it with
the steps that follow. Ask a session in plain words, or run the script from the host:

```text
> I'd like to create a new kensaiapp instance
```

```bash
python3 core/tools/spawn_satellite.py --name kensaiapp-<name> --location <parent-dir> --host <host-path>
```

`--help` lists its other options. The host keeps a list of its satellites; add the new one by hand.
No skill or launcher wraps the script yet.

<p align="center"><img src="images/ask-for-a-satellite.png" alt="A Claude Code prompt reading: while it's working, I'd like to create a new kensaiapp instance. Claude replies that the new instance will share this one's core rules and tools instead of carrying its own copy, and asks two questions: what it should be called, and where it should go. It then offers one more choice, recommending that the new instance use this instance's skills, and keep its own copy only for skill tests." width="100%"></p>
<p align="center"><sub>A real session.</sub></p>

Then, in the new instance: `kensaiapp-michi` (group `interactive-product`) settles what it is, then
`experience-visual` and `experience-voice`.

A satellite has no `core/` folder. To launch from its shell, load its `.env` first; its `CORE` line
points at the host's core:

```bash
cd <satellite-path>
set -a; . ./.env; set +a
"$CORE/launchers/walk/launcher.sh" my-app
```

### How to get a message when a run finishes

Set `KENSAIAPP_NOTIFIER` to a script that sends its first argument wherever you want it.

```bash
export KENSAIAPP_NOTIFIER=/full/path/to/notify.sh     # in your shell's profile
```

For Telegram: make a bot with @BotFather, find your chat's `id` with the Bot API's `getUpdates`, and
have the script post its argument to `https://api.telegram.org/bot<token>/sendMessage`. Keep the
token in your keychain or environment, never in a repository, and exit non-zero when Telegram
rejects the message. KensaiApp ships no Telegram script.

What sends a message: every chain launcher, when it starts and when it ends, with the reason
(`product-card` sends none); a delegated agent, when it finishes; and a run started with
`--keep-awake`, which needs a notifier set. With the variable unset, nothing is sent.

<p align="center">
<img src="images/telegram-chain-ended.jpg" alt="A Telegram channel post from KensaiApp. A product-documents chain for ka-reader started, walking its documents from PRD to NFDR, and ended settled with every one entered. The change chain it started next refused to start, stopped at implementation with a red test suite, and the on-end hook exited 3." width="32%">
<img src="images/telegram-build-idea-queue.png" alt="KensaiApp posts in a Telegram channel. build-idea started for ka-telemetry with four rows to run: close the reached station, readme-status, sweep the product's companions and retire a seed. Between them, ka-reader's development steps report their ends, one on codex and the others on claude, and build-idea reports launching its first row." width="32%">
<img src="images/telegram-station-retired.png" alt="KensaiApp posts in a Telegram channel. shukuba-retire ended for ka-telemetry; ka-reader's implementation step ended and its change chain paused after task 3 and resumed; build-idea launched its second row, readme-status." width="32%">
</p>
<p align="center"><sub>Messages from a Telegram notifier, as runs start, pause and end. The instance's name is covered.</sub></p>

### How to check whether something can be improved

Ask the session what was written to `docs/findings/` while a seed was walked.

```text
> what findings were written while my-app's last seed was walked?
```

More: [Engineering](under-the-hood.md#engineering) under the hood.
