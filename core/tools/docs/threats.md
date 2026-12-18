# Threats — tools

The tools product's trust boundaries and threat classes: the one place they live, read by
`development-security`. The tools product has no NFDR.

The owner's answer of 2026-12-09, carried word for word from item 3.9 of the deleted
`core/tools/docs/architecture_open_issues.md` (`git show 1575e9ff2:core/tools/docs/architecture_open_issues.md`,
line 155), split at its own labels into the two parts.

## Trust boundaries

Trust boundaries — (1) text people or models wrote (project cards, seeds, reports, change requests) becomes command arguments and shell lines the launchers and the chain run; (2) the coding-agent runs the chain starts act with the owner's access, and the owner's credentials must not reach them; (3) outside packages and images (the lock file's packages, the npm analyzers, the container base images) enter the build; (4) any client connected to the journey server can ask it to start, stop or run a launcher.

Added on the owner's word: (5) the tools' own records and copies — the telemetry receiver takes records from any local program, so a run's recorded cost or result can be forged, and a tampered pinned copy of the tools would run in place of `main`; (6) what leaves the machine — Telegram notifications and the weekly push to GitHub carry project names, paths and run results, and a secret pasted into a report would leave with them; (7) the test containers — the checkout is mounted writable and git inside trusts every folder, so a hostile test could change the checkout; (8) satellites — other instances run on this `core/`, so a bad change here spreads to every satellite, and a satellite's files and other sessions' messages come in as text an agent reads; (9) runaway runs — an agent run looping, or steered into a loop, spends the owner's money and time (denial of service against the budget). (owner's answer)

## Threat classes

Threat classes to resist — command or argument injection; path traversal out of the instance; secrets leaking to child runs, logs or commits; supply-chain compromise; prompt injection, where text an agent reads steers what it does; tampering with the record, such as a commit that hides its role or skips the hooks.
