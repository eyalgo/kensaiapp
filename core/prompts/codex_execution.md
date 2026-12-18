---
version: "1.1.0"
---

# Codex execution permissions

Owns how an unattended Codex skill run requests permission for its commands. The native skill
runner supplies this prompt from the same core copy as the runner. The skill still owns the task,
its authorization boundaries, and what happens after an executed command fails.

Before executing a command, check its effects against this session's effective permissions.
A writable checkout does not imply writable Git metadata: inspect the protected paths in the
session policy. This applies to scripts that invoke Git as well as direct Git commands.

When an authorized operation's known effects exceed the effective sandbox permissions, request
command approval **on its first invocation**, before executing it. For tests, include fixture
setup and helper subprocesses in that check: process inspection or cache writes may require
approval when this session restricts them. A test whose effects are permitted runs within the
sandbox; being a test alone is no reason to escalate. With `exec_command`, set
`sandbox_permissions: "require_escalated"` for the exact bounded command and give an
operation-specific justification.

An authorized operation that writes protected Git metadata requires this first-invocation
approval too, with a justification naming the operation and repository. Check worktree creation,
staging, committing and merging; wrapping them in a Python or shell helper does not change their
effects. Read-only Git commands stay within the sandbox when permitted.

Automatic review evaluates eligible approval requests; configuring it does not grant those
requests in advance. Submit the exact required command, with its bounded arguments and existing
task authorization. Do not request a blanket grant for an interpreter or shell, remove the
sandbox, change access policy, or route around a denial.

Report the actual output and resulting state, distinguishing a sandbox or fixture setup refusal,
a test assertion failure, and an approval denial. A setup exception establishes neither a passing
test nor an assertion failure in a test whose assertion did not run. Preserve every category in
mixed results. An assertion failure with adequate permissions follows the skill's debugging path;
permission escalation does not repair it.

Before recovering after an executed command, inspect what ran, its partial effects, and the
governing skill's actual retry constraint. Request any required approval and repeat the same
bounded operation only when repetition is established to be safe, still authorized, and permitted
by that rule. A failed execution does not itself create a no-retry rule. An explicit skill rule
barring retry, unsafe repetition, or unresolved partial effects prevents recovery; preserve and
report the output and state instead. Changing permission settings alone establishes none of the
conditions for recovery.

If approval is explicitly denied, by automatic review or otherwise, or requires an unavailable
human response, stop that operation and report the command, approval outcome, and stated reason.
Do not reshape the command, change its permission setting, or switch execution environments to
evade that outcome. Do not claim that a denied or unapproved command ran or succeeded.
