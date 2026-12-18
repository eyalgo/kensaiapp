<h1 align="center">KensaiApp</h1>

<p align="center">runs on Claude Code · lives in your git repo · <b>You set the goal. The roles walk to it.</b></p>

<p align="center">
<img alt="Runs on Claude Code" src="https://img.shields.io/badge/runs%20on-Claude%20Code-d97757?style=flat-square">
<img alt="Version 0.8.0" src="https://img.shields.io/badge/version-0.8.0-2da44e?style=flat-square">
<img alt="Runs through uv" src="https://img.shields.io/badge/runs%20through-uv-de5fe9?style=flat-square">
<img alt="Python 3.14, which uv installs" src="https://img.shields.io/badge/python-3.14%20via%20uv-3776ab?style=flat-square">
<img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-0969da?style=flat-square">
</p>

### An agile team of AI roles, walking your product to a finish line you wrote down.

1. **Finish line:** what done means for your product.
2. **Route:** the route to the finish line is not fixed. It is planned while it is walked.
3. **Pipeline:** each step is done by a different role, and checked by another.
4. **Software engineering:** the code is written to software engineering's best practices and methods.

KensaiApp is built and maintained by one contributor, [eyalgo](https://github.com/eyalgo).

KensaiApp runs a product's work the way a team of roles would: a PM, a product owner, an architect,
a tech lead, QA, a developer, a senior engineer, an auditor. Each is its own agent run, with one job and
only the context that job needs. **A program, not a model, decides what runs next**, and every step
leaves a file in git. You write the goal once. The roles take it from there, and come back to you
only for the calls that are yours.

<p align="center"><img src="about/images/panel-kensaiapp-builds-itself.png" alt="The KensaiApp pane, RUNNING NOW (2), in KensaiApp's own instance. The project product-development, its seed: a station takes a whole SDD slice, one station running, at security, one hour in, and one not opened yet. The project tools, its seed: a release cut reads what changed from each product's changelog, two stations reached, the third running, at implementation for 39 minutes, two hours in, and one not opened yet." width="600"></p>

<p align="center"><b>KensaiApp builds itself.</b> <sub>Two of its own projects walking at once, 2026-11-03. A real session.</sub></p>

---

**You bring the idea. KensaiApp develops it.** You write the product's definition and its finish line.
KensaiApp starts there. Through a pipeline of roles, each requirement is written, tested, audited and
merged. The work is proved against what was written down, not against what the code happens to do.
It walks products with no code too: a site, a CV, a stream of posts.

**Every change is sealed with its whole trail:** the request,
the spec, the design, the plan, the tests, the integrity report, the audit. Read any of it, at any
time, in git.

## What is KensaiApp?

KensaiApp is an agile team of AI roles. It runs on Claude Code, inside your git repository. You write
down what done means for your product. The roles take it from there. They write the product's
documents, plan the route, and build it change by change. Every change is written, tested, reviewed
and merged into `main`.

- **The whole lifecycle.** Requirements, design, plan, words, code, tests, security, review and
  merge. Each step is its own run, done by one role.
- **Engineering, not prompting.** Coding standards for each language, tests first, behaviour
  scenarios, and tests run in containers and virtual machines.
- **Not only code.** A site, a CV or a stream of posts is walked the same way.
- **Everything on the record.** Every step leaves a file in git. A program, not a model, decides what
  runs next.

**For the advanced:**

- **Several products, one instance.** An instance is one git repository. It holds several projects,
  and they walk at the same time.
- **The experience.** The instance sets what every product in it looks and sounds like: its design
  language and its verbal language. Set it once, and every product follows it.
- **Satellites.** An instance can read the shared core of another, so a change to the core reaches
  every satellite at once. KensaiApp itself is built that way.
- **A journey server.** An MCP server lets a Claude Code or Codex session read where a project
  stands, ask for the next move, and start or stop a walk.
- **A short lane for a small change.** The PM marks a change small when it opens it, and the walk
  skips the spec, QA's scenarios, the design, the plan and the audit. The build, the checks, the close
  and the seal stay. A change the senior engineer finds is not small walks the full lane from its start.
- **A provider for each step.** Claude Code runs every step. Codex runs them too, with some gaps
  still being closed. Each document and each step names its provider, and each role runs at its own
  model and effort.

## Why KensaiApp?

1. **It works like an agile team, not an assembly line.** You write the finish line once. After
   every change, the PM reviews what the change found and re-plans the route, much like Scrum's
   inspect-and-adapt, but aimed at a finish line instead of a sprint. The developer works much like
   XP: test first, then the code, then the refactor, and a second role goes over every change.
2. **The documents come before the code.** The product's requirements, design and words are written
   and settled first. The code is proved against them, not against what it happens to do.
3. **Each step is checked before the next one builds on it.** A mistake caught early costs less than
   one found in the code. Today the route's stations, the spec and the development are reviewed; the
   other steps come next. The senior engineer proves the change against the spec, and a failed check
   stops the work.
4. **The team improves itself.** An auditor reviews how well each step did its job, and what it
   finds goes back into the roles' own instructions. Today that loop is run by hand; making it run on
   its own is in progress.
5. **Many products, one standard.** Every product in an instance follows the same roles, the same
   rules and the same experience, and they can be built at the same time.

   <details>
   <summary>See it: three projects of one instance, walking at once</summary>
   <br>
   <p align="center"><img src="about/images/panel-three-projects-one-instance.png" alt="The KensaiApp pane, RUNNING NOW (3), in KensaiApp's own instance. The project product-development, its change at code-integrity for 40 minutes. The project tools, its seed: the tools suite passes on a stranger's machine, four stations reached, the fifth running, at implementation, task 1 of 3. The project launchers, its seed: the launchers suite passes on a stranger's machine, one station reached, the second running, at implementation for 2 hours." width="600"></p>
   <sub>Three of KensaiApp's own projects, in one instance. A real session, 2026-11-04.</sub>
   </details>

6. **It builds itself.** KensaiApp is developed with KensaiApp, and so are the products listed below.

### What each change leaves you

- **A spec, a design and a plan.** Each is written by its own role.
- **Behaviour scenarios.** QA writes them from the spec, in Behave, before the design. They must fail
  on the old code and pass on the new. Any product with code that a person uses gets them.
- **The words.** When a change publishes text, the content editor writes it, in the product's verbal
  language.
- **Tests written first.** Every task has a failing test committed before its code, and the walk
  halts when one is missing. The code follows the coding standards of the product's language:
  Python, TypeScript, JavaScript, Rust, Swift or shell.
- **Tests run where the product runs.** Each task runs the tests that reach it. Once the checks are
  done, the close runs the product's whole suite once, in a Linux container, or a macOS virtual
  machine for a Mac or Swift product, as the product's own CI calls for.
- **An integrity report.** The senior engineer adds the tests nobody wrote, fixes the code where a
  correct test fails, and states pass or fail.
- **A code-quality report, and small files.** A program measures each file's size, each function's
  complexity and the code's duplication. Every file a change touches ends within its budget, 400
  lines for code and 800 for tests, or smaller than it was.
- **A security scan.** The product's dependency audit, and three scanners: `osv-scanner` for
  dependencies, Semgrep for code and `gitleaks` for secrets. It fixes what its rules allow and
  reports the rest to the PM.
- **A CHANGELOG entry and a shorter to-do list.** Each change writes what changed for someone who
  uses the product, and takes what it built off the product's list of what is left.
- **A clean merge.** Each change is built on its own branch, and reaches `main` only when the PM
  seals it.

## How it works

**The goal is fixed. The route adapts.** Write down what done means, once.
The Principal PM cuts it into *seeds*, each a path through the product that leaves something working,
the riskiest first. The PM walks one seed at a time, station by station, and every station is built
in changes. After every change the PM reviews the route, and the route moves. The finish line does
not.

<details>
<summary>See it: one seed's route, five days apart</summary>
<br>
<table>
<tr>
<td valign="top" align="center"><sub>2026-10-28</sub><br><img src="about/images/panel-route-on-2026-10-28.png" alt="The KensaiApp pane on 2026-10-28. The project ka-telemetry, its seed: every report states its coverage, and none stops on a record it cannot read. Five stations: one reached, one running, at code-integrity for 19 minutes, and three not opened yet. Above it, ka-reader with its own seed, at code-integrity too." width="420"></td>
<td valign="top" align="center"><sub>2026-11-02</sub><br><img src="about/images/panel-route-on-2026-11-02.png" alt="The KensaiApp pane on 2026-11-02. The same ka-telemetry seed, now with nineteen stations: seventeen reached and two not opened yet, and a walk running for one minute." width="420"></td>
</tr>
</table>
<sub>One seed of ka-telemetry, a project being built with KensaiApp. Its route grew from five stations to nineteen as the PM's review after each change added the work that change left. A real session.</sub>
</details>

### Coding standards and practices

Quality and security come first: work that makes the product sounder goes ahead of the next
feature, and every change is held to the practices in
[What each change leaves you](#what-each-change-leaves-you).

### Finish line and the route

The goal is written before the code. The route is decided while it is walked.
The Principal PM reviews the seeds every time a seed is retired, when its loop is closed.
The PM refines the stations every time a *change* is finished.
**A program sequences the work; a model never chooses what runs
next.** What the model must not bend is held by code: hooks, a commit check and the launchers. When
an AI decision and a mechanical rule disagree, the rule wins.

<details>
<summary>See it: a change dropped, and the station walked again</summary>
<br>
<p align="center"><img src="about/images/panel-change-dropped-and-rewalked.png" alt="The KensaiApp pane, RUNNING NOW (2). The project ka-reader, its seed: the tree and the open file follow the disk on their own. One station reached. The second, the-tree-follows-the-disk, shows a first change dropped and a second one running, at implementation, task 9 of 20, one hour in. Four stations not opened yet. Below it, ka-telemetry, its seed's second station running, at code-integrity for 20 minutes." width="600"></p>
<sub>The first change for a station was dropped, and the station is being built again by a new one. A real session, 2026-11-05.</sub>
</details>

### The concept in a few points (vibe coding)

1. Ask KensaiApp to create a project.
2. When it is done, tell it to *build idea*, or to *walk* it.
3. First it writes the product's documents (SDD, CONTENT and more). It stops to ask you only when it must.
4. Once the product's documents are settled, it builds the product slice after slice (*seed*, *station*, *change*).
5. Each walk is made of steps, and each step is done by its own role.

### A few commands to walk the journey and reach the finish line

Ask the session to *build idea* for your project.
You can also ask it to *walk* the journey, or to make one *change*.

```text
> build idea for my-app

  build-idea started for my-app, in the background. Its queue has three rows: open the next
  station, walk its change, refine the route. The panel shows where it is. I'll tell you when
  it stops, or if it needs you.
```

<sub>An example of the shape of a session, not a transcript.</sub>

You can also run a command in the terminal.

```bash
core/launchers/build-idea/launcher.sh <project>
```

### See the walk

Your runs work in the background. You watch them in a pane beside your Claude Code session.

- **Waiting on you:** only your calls, each with the act it needs.
- **Running now:** every project's route as a tree, the step each change is on, and for how long.
- **Notifications:** a run can message you when it ends, through a notifier you set up.

<details>
<summary>See it: two projects waiting on their owner</summary>
<br>
<p align="center"><img src="about/images/panel-owner-acts-owed.png" alt="The KensaiApp pane. Under WAITING ON YOU, two projects, each with its route as a tree and a sealed walk stopped at build-idea on an act owed by the owner. For ka-reader: say whether the station to walk is done or is to be cut again, then resume build-idea. For ka-telemetry: walk that station yourself, then resume build-idea. Under RUNNING NOW, ka-reader, in the middle of a change." width="600"></p>
<sub>ka-reader and ka-telemetry are projects being built with KensaiApp. A real session, 2026-10-22.</sub>
</details>

<details>
<summary>See it: two projects walking at once</summary>
<br>
<p align="center"><img src="about/images/panel-two-walks-at-once.png" alt="The KensaiApp pane, RUNNING NOW (2). The project ka-telemetry: its seed's stations, eighteen reached, and the nineteenth running, at plan for 8 minutes, one hour in. The project ka-reader: its seed's stations, one reached, the second running, at implementation for 4 hours, task 3 of 10, five hours in, and four not opened yet." width="600"></p>
<sub>Each on its own seed, with the step and the task each change is on. A real session, 2026-11-03.</sub>
</details>

<details>
<summary>See it: on your phone</summary>
<br>
<p align="center"><img src="about/images/telegram-build-idea-queue.png" alt="KensaiApp posts in a Telegram channel. build-idea started for ka-telemetry with four rows to run: close the reached station, readme-status, sweep the product's companions and retire a seed. Between them, ka-reader's development steps report their ends, one on codex and the others on claude, and build-idea reports launching its first row." width="360"></p>
<sub>Runs reporting their ends to a Telegram channel. A real session.</sub>
</details>

### CHANGELOG, README and what is left

Every change updates the product's CHANGELOG and its list of what is left, and KensaiApp writes the
product's README once its documents settle: see the [glossary](about/glossary.md#changelog).

### One instance, several projects

One instance holds several projects that walk at once, and gives them the same roles, rules and
experience: see [The instance's experience](about/architecture.md#the-instances-experience).

### Key concepts

Seven words. Everything else is built on them.

- **Instance.** One git repository with one long-term direction. It holds several projects.
- **Satellite.** An instance with no core of its own. It reads its host's.
- **Project.** One product, in the instance or in a repository of its own, with code or without.
- **Finish line.** What done means for the product, after its PRD. It judges every move.
- **Seed.** A piece of work: a path through the product that leaves something working. Cut from the
  documents.
- **Station.** A step on a seed's route. Reached when its own done holds.
- **Change.** One fix or addition, built on its own branch in its own worktree, sealed onto `main`.

The journey's words also have Japanese names, Nemawashi, Shukuba and Tobiishi. The
[architecture overview](about/architecture.md) says why.

## Get started

You need Claude Code, git and [uv](https://docs.astral.sh/uv/getting-started/installation/). uv
brings the Python KensaiApp runs on, so you do not install Python yourself. Codex can stand in for
Claude Code, with some gaps.

**Depending on your product**, its tests may need one more:

- **[Podman](https://podman.io/)**, when the product's CI runs on Linux: its tests run in a container.
- **[Tart](https://tart.run/)**, when the CI runs on macOS or the product holds Swift: its tests run
  in a macOS virtual machine.
- **Chromium, through Playwright**, when the product's behaviour scenarios open a browser.

A product with no CI needs neither Podman nor Tart: its tests run on your Mac. Without the one a
product needs, its walk stops before any test runs and says what is missing.

**For a walk's code-quality step**, five analyzers at exact versions: scc, Lizard, jscpd,
rust-code-analysis and ShellCheck. The setup script offers scc and ShellCheck and names the install of
the other three, and without one the walk stops at that step.
[What it needs first](about/how-to.md#what-it-needs-first) gives their versions.

**Optional:** the security step's three scanners, Node, which KensaiApp's own tests and a
JavaScript or TypeScript product's tests run, the [journey server](#the-journey-server-mcp), and
[ka-telemetry](https://github.com/eyalgo/ka-telemetry), which the context cap reads.

### Installation

Clone the repository and run the setup script from its root:

```bash
git clone https://github.com/eyalgo/kensaiapp.git
cd kensaiapp
/bin/bash onboarding/setup.sh
```

On a Mac, the script checks the machine and the clone, and asks before each change, in this order:

1. The tools KensaiApp needs, through Homebrew. It offers to install Homebrew first when it is
   missing.
2. The providers file, `.providers.toml`: Claude Code for every step, Codex wherever a step can run
   on it, or a copy of the example.
3. KensaiApp's commit hooks.
4. Podman, Tart or Chromium, where a project in the clone needs it.
5. The security step's three scanners, and Node.
6. The journey server, for this clone or for every session.
7. ka-telemetry, in `~/.kensaiapp/venv`, outside the clone.

A no to a required tool stops the setup. A no to anything else leaves that part out, and the setup
goes on. It never writes over a file the clone already holds. Run it again at any time: it checks
again, and offers what is still missing.

Not everything stays in the clone. Homebrew and the tools it installs are for the whole Mac.
Chromium, ka-telemetry and the journey server's entry go in your home folder. The how-to's
[What the setup script installs, and where](about/how-to.md#what-the-setup-script-installs-and-where)
names every place.

For CI, or on Linux, run `/bin/bash onboarding/setup.sh --unattended`. It asks nothing and installs
nothing. It stops when a required tool is missing, writes `.providers.toml` from the example when the
clone has none, switches on the commit hooks when none are set, and names what it left out. To see
only which tools the machine has, run `/bin/bash onboarding/doctor.sh`.

If the clone already has hooks of its own, the script keeps them and leaves KensaiApp's off.
KensaiApp's commit check then runs only in runs a launcher starts. The security step runs without a
scanner too. Its report then says that scanner did not run.

To run KensaiApp's own tests, uv brings the test tools too, and some of them run Node. There are three suites, each run from the
clone's root. What they need and what to expect is
[How to run KensaiApp's own tests](about/how-to.md#how-to-run-kensaiapps-own-tests).

```bash
uv run --locked pytest core/tools/ core/launchers/
uv run --locked pytest core/mcp/
uv run --locked pytest -c core/pytest.ini onboarding/
```

### Set the instance experience

The experience says what every product in the instance may and may not look like and sound like: a
visual half and a voice half. KensaiApp comes with defaults, so you can start without touching it.

To make it your own, run the two skills that write it, the visual half first:

```bash
core/launchers/skill/launcher.sh experience-visual
core/launchers/skill/launcher.sh experience-voice
```

Neither asks you anything while it runs. What it cannot settle, it leaves as open questions beside
the files. To build products with a different experience, put them in another instance, such as a
satellite, with its own.

### Your first project

```
/add-dir skills/interactive-product
/project-setup
```

One plain-language conversation turns your idea into a project: its name, what kind it is, and
anything you have to start from, such as notes, documents, a design, old code and more. It then starts
the run that writes as much as you chose. Under *everything*, it writes the PRD and the finish line,
then goes straight on through the rest of the definition, to the architecture records. Under *just
what it is and when it's done*, it writes the PRD and the finish line, and stops. Under *nothing*, it
starts no run. It has worked when the documents are written, with any open questions in a companion
file beside each.

<p align="center"><a href="about/images/getting-started.mp4"><img src="about/images/getting-started.png" alt="A Claude Code session in a fresh clone, asked to follow the README's setup steps. Claude reports the tools present, the provider file made, the commit hooks switched on, the panel already set, and the first project left to start. Then /project-setup asks for the project's name and the questions about it. On the right, the kensaiapp pane: nothing waiting on you, nothing running." width="100%"></a></p>
<p align="center"><a href="about/images/getting-started.mp4"><b>▶ Watch a fresh clone set up, 48 seconds</b></a></p>

Then tell the session to start *build idea*, or to *walk* it.

You can also run it unattended from the terminal.

```bash
core/launchers/walk/launcher.sh <project>
```

#### How much is written before the code

During the setup, your answers decide how much the project writes down first: the full set of
product documents, only the PRD and the finish line, or nothing. It is the `Definition:` line on the
project's card, and you can change it there.

| Value | What is written before the code |
|---|---|
| `full` | Every product document, from the PRD and the finish line to the architecture records. For software. |
| `prd-and-finish-line` | The PRD and the finish line. For a product with no code. |
| `none` | Nothing. Each change is built from its own request. |

#### Decide the model provider for every step

Each document, each step of a change and each kind of next move can run on its own provider: Claude,
Codex, Gemini, Ollama or Hugging Face. You name them in `.providers.toml`, which the setup script
wrote: Claude Code for every step, Codex wherever a step can run on it, or a copy of the example,
which puts every one on Claude. A walk can also be forced onto one
provider with `--provider`. The details are in [Models and providers](about/under-the-hood.md#models-and-providers)
under the hood, and the steps in the how-to's [How to choose the provider](about/how-to.md#how-to-choose-the-provider).

### Human in the loop

Once the walk starts, and nothing goes wrong, the agents do their work.
The product is built slice after slice.
The walk stops only when it needs your input, or a call it cannot make on its own.

The KensaiApp panel shows what happened.

Ask the session why a walk or a change stopped. It tells you what to do.

<details>
<summary>See it: a walk waiting on its owner, with the act it needs</summary>
<br>
<p align="center"><img src="about/images/panel-owner-act-walk-it-yourself.png" alt="The KensaiApp pane, WAITING ON YOU (1). The project ka-reader, its seed: the tree and the open file follow the disk on their own. The station the-tree-follows-the-disk is sealed and stopped at build-idea, owner-owed, started one hour ago. The act owed: walk that station yourself, by running the built app's tree scene in the macOS VM and watching the tree follow, the place hold and the window stay responsive, then resume build-idea for ka-reader." width="600"></p>
<sub>The run cannot watch a window on a screen, so it names exactly what to check, and how to carry on. A real session, 2026-11-05.</sub>
</details>

#### Ask in a session

```text
> why did the walk on my-app stop?

  It stopped at build-idea, waiting on you. The fix for this step is in, but its done says a
  person must see the app's window follow the files on disk. Open the app, check that, then say
  "resume build idea for my-app".

> checked. it follows. resume build idea for my-app

  Resumed. The queue goes on from the station's close.
```

<sub>An example of the shape of a session, not a transcript.</sub>

#### Unattended runs

Every walk can also run from the terminal, with no session open. Each launcher starts its run in the
background, with a fixed prompt, and reports on the panel and to your notifier when it ends. Each
takes `--stop`, and running it again carries on from what is on disk.

| Launcher | What it runs |
|---|---|
| `prd-and-finish-line <project>` | The PRD, then the finish line. |
| `product-docs <project>` | The product's whole document chain. |
| `build-idea <project>` | The next moves the route's last review left, as a queue. |
| `walk <project>` | One change's whole life, from its station to its seal on `main`, then the route's review. |
| `change <project>` | The change pipeline alone, step by step. |
| `skill <skill> [<argument>...]` | Any one skill that declares an unattended launch. `--dry-run` shows what it would run. |

Each is `core/launchers/<name>/launcher.sh`. For example:

```bash
core/launchers/skill/launcher.sh seed-pick <project>
```

`seed-pick` is the PM's skill: it picks the next piece of work to walk. In a session, just ask. The
session starts the PM, the PM runs the skill, and the session tells you which role did what:

```text
> pick the next piece of work for my-app

  The PM ran seed-pick for my-app and picked "the tree follows the disk". Next: cut it into steps.
```

<sub>An example of the shape of a session, not a transcript.</sub>

### Interactive session

Some work is best done with you in the room.

The journey's own moves need nothing added. Cut an idea, pick the next piece of work, open or close a
step: ask in plain words, and the session starts the PM, the Principal PM or the Scrum Master to run
it, then tells you which role did what. A call that is yours stays yours: the session asks you.

For the rest, give the session a group of skills with `/add-dir`.
A session sees only the skills you give it, so its context holds what the work needs and nothing
else. [Context](about/under-the-hood.md#context) under the hood explains why.

```text
/add-dir skills/interactive        # hand work to a background agent, answer what a run left open, close the session
/add-dir skills/tech-lead          # ad-hoc-plan
```

- **`seeds-from-idea`**, the Principal PM's, needs no group. It cuts an idea, or a note such as a
  report of issues, into pieces of work the PM can pick. The session drafts a short brief from your
  own words, you confirm it, and the cut runs from it.
- **`ad-hoc-plan`** plans a change you opened yourself, in one pass: a short spec, a short design and
  a full plan for the developer. Here too, you confirm the brief first. The walk then builds it
  from implementation on. Every run leaves a report beside the brief: what it did with each line of
  your ask, and why it stopped if it did. `ad-hoc-plan` is useful for a project whose *Definition* is
  `none`. With the [journey server](#the-journey-server-mcp) added, a session has it with no group,
  as `kensaiapp:ad-hoc-plan`.

#### Hand work to an agent: `agent-invoke`

**Work with one session, and let it delegate.** With the `interactive` group added, ask in plain
words, or name the skill:

```text
/add-dir skills/interactive
> get an agent to research how other tools cap a run's context, and report back
> /agent-invoke cold-read on the branch
```

`agent-invoke` hands research, an investigation, a plan or a bounded change to an agent in the
background of your session, and you keep working.

- **It picks the model** by where the judgment in the work lives: authoring or deciding takes a top
  tier, applying a plan already decided the worker tier, a mechanical change made many times the
  cheap tier.
- **It writes the agent a brief** that holds up when read cold, and keeps your Mac awake while the
  agent runs.
- **The agent commits what it produces**, and writes a report of its run.
- **When the agent ends**, the session reads the report, checks it against the repository and tells
  you what held. Your notifier gets a message too.

It is not for work a launcher already does, such as building a change, or for work small enough to
do in the session itself.

<details>
<summary>See it: a cold read handed to an agent</summary>
<br>
<p align="center"><img src="about/images/agent-invoke-cold-read.png" alt="A Claude Code prompt reading: /agent-invoke cold-read on the branch." width="360"></p>
<p align="center"><img src="about/images/agent-invoke-reply.png" alt="Claude Code's reply to /agent-invoke cold-read, Opus medium on the branch. A delegate agent named Cold-read licence-to-MIT branch runs in the background. The reply says the cold read started on Opus at medium effort, what it checks, that its only write is one commit adding its report, that the Mac is kept awake during the run, and that the branch stays unmerged until the owner decides." width="600"></p>
<sub>A real session.</sub>
</details>

### The journey server (MCP)

`kensaiapp` is an MCP server that a Claude Code or Codex session adds in one line, from the
instance root. The setup script offers to add it for you.

```bash
claude mcp add kensaiapp -- core/tools/locked_python.sh core/mcp/kensaiapp_server.py
```

Then ask the session in plain words, such as "where does my project stand?" or "start the walk".
The server does four things:

- **It reads** a project's journey, the step its change waits on, each walk's state, and the next
  moves the latest route review names.
- **It asks for a journey move**, such as picking the next seed or opening the next station. The
  move runs on its own, under the agent of the seat that owns it.
- **It starts, stops and previews** the five launchers: walk, change, build-idea, product-docs and
  prd-and-finish-line.
- **It serves skills**, the Tech Lead's `development-plan` and `ad-hoc-plan`, which a session shows
  as `kensaiapp:development-plan` and `kensaiapp:ad-hoc-plan`. A change's plan step reads them from
  the server too, so the plan step stops when the server cannot start.

It writes no journey file itself. Added for one seat, with `--role pm` for example, it offers only
that seat's moves. [The journey server](about/under-the-hood.md#the-journey-server) has more.

### KensaiApp Panel

To watch the walks and changes, KensaiApp has a panel, built as a Claude Code *mod*.

- **The panel.** A Claude Code plugin in `core/tools/kensaiapp-panel/`. Add its absolute path to
  `CLAUDE_CODE_PLUGIN_DIRS` in your `~/.claude/settings.json`, restart, and run `/kensaiapp-panel`.
- **Telemetry.** What each run costs, in tokens and money, through
  [ka-telemetry](https://github.com/eyalgo/ka-telemetry). The how-to guide's
  [How to collect telemetry](about/how-to.md#how-to-collect-telemetry) sets it up.

Everything else works without them. Step by step: the [how-to guide](about/how-to.md).

## Under the hood

For software and AI engineers, the details: [Under the hood](about/under-the-hood.md).

## Examples

KensaiApp comes with two examples.

- **tracker17**, a simple task tracker. `Definition: full`: every product document, then the code.
  Built with KensaiApp, and used to build it. Its owner signed it off at its finish line on
  2026-11-16, the first project to get there.
- **swe-benchmark-poc**, issues from SWE-bench Verified, chosen from those KensaiApp worked on
  2026-10-10 and 2026-10-11. `Definition: none`: KensaiApp was given only
  the repository before the fix and the issue's text. Each issue keeps its patch and its trail.

### Built with KensaiApp

- [ka-telemetry](https://github.com/eyalgo/ka-telemetry): per-agent tokens, time and cost for
  Claude Code, on your own machine. On PyPI as [`ka-telemetry`](https://pypi.org/project/ka-telemetry/).
  KensaiApp's own telemetry runs on it.
- [ka-reader](https://github.com/eyalgo/ka-reader): a local, read-only reader of folders, files and
  Git repositories, for macOS 26 or later. In Rust and Swift.

KensaiApp is young. It is building more apps in private, and some will go public, as open source,
when they are ready. Below, ka-reader before its release, tested by hand in a macOS virtual machine.

<p align="center"><img src="about/images/built-with-kensaiapp-rust-and-swift-in-a-vm.png" alt="A macOS virtual machine running ka-reader, which KensaiApp built in Rust and Swift. A check script in the terminal has made a folder of files for the app to open, and the app's folder picker is on screen." width="600"></p>
<sub>ka-reader in a manual test in a macOS virtual machine, 2026-11-05.</sub>

## Purpose

KensaiApp exists to take a product from a goal written down to done, with every step on the record.
It was written for its author's own use. It may help people looking for a spec-driven, multi-agent
system that builds apps, and AI and software engineers looking for ideas.

### Limits

KensaiApp is young, and honest about it. Here is what to expect.

- **It has not been measured against a usual developer workflow, or compared with other tools.** If
  you try both, an issue telling how it went is welcome.
- **It is one person's project.** There is no support plan and no roadmap with dates, so a fix may
  take a while. Issues are welcome, and Eyal reads them.
- **Releases are numbered 0.x:** anything may change between them.
- **Pull requests are not accepted for now.** [CONTRIBUTING](CONTRIBUTING.md) says why, and the
  better ways to help.
- **Its own tests grew up on the author's Mac.** The tools and launchers suites now pass on a
  stranger's machine too. A few others may still fail on Linux, as `root` or from a shallow clone,
  because of the machine, not the code.
- **The roles run on your machine**, not inside the containers its tests run in.

### Currently working on

- **A developer run that spends less.** The developer already takes each task with only the parts of
  the design and the spec it cites. Next: it is handed a task's part only when it reaches that task,
  and never the same part twice in one run.
- **KensaiApp's own code within its budgets.** Its long files are being split into the layers, change
  by change, until every one keeps to the budget it holds a product to.
- **An index of findings.** A local tool that reads what the audits and reviews found, and will show
  related findings and the ones that recur. It joins a release once it works.

### Docs

The guides, in reading order.

- [Under the hood](about/under-the-hood.md): how it works, for software and AI engineers.
- [How-to guide](about/how-to.md): step by step, for each task this README outlines.
- [What is in it](about/what-is-in-it.md): each part, what it gives you and how it works.
- [Architecture overview](about/architecture.md): how it is organised, the journey's names, and the
  rules the system enforces.
- [Glossary](about/glossary.md): every word KensaiApp uses.
- [Agentic description](about/agentic_description.md): KensaiApp in agentic-engineering terms.
- [Background](about/background.md): where it came from, and who made it.

### Licence

KensaiApp's own work is under the [MIT licence](LICENSE). Some parts come from other people's
published work, each under its own licence; [NOTICE](NOTICE) lists them.

---

<p align="center"><b>Write the finish line. Walk away. Read the trail.</b></p>
<p align="center"><sub>Made by Eyal</sub></p>
