# Dock rules open issues — Dockside

> Companion to `system/standards/dock_rules.md`. The Quay Warden wrote those rules without stopping to
> interview you; this file holds the calls it made and wants your sign-off on, each with the reason
> behind it, plus the few things it genuinely could not settle.
> **Answer inline** — fill each **Answer** / **Confirm-or-override** slot — **commit this file**, then
> re-run `dock-rules`. It folds your answers into the rules and drops the resolved items. When nothing
> is left open it **deletes this file**: no file = the dock rules are settled.
>
> **Commit before re-running.** The run that finishes a round removes this file, and git refuses to
> remove a file with uncommitted edits in it — so an uncommitted answer stops that run before it can
> commit anything, and the round's work is left on the floor.
>
> Your answers are never thrown away. Each time the Quay Warden folds them in, it first copies this
> file whole to `system/standards/dock_rules_trail/` — so what you decided, and why, stays readable
> and citable for good.

---

## 1. Open issues

### 1.1 How long may a vessel hold the waiting berth before it must give it up?
- **Why it matters:** § 2 says a vessel holds the waiting berth until a quay is released to it, with no
  limit, so one vessel can hold it for as long as the quays stay busy.
- **Answer:** Seven days, then the next vessel in the queue takes the berth. (stand-in answer, not the owner's)

## 2. Choices to confirm

### 2.1 Fuelling only while the Quay Warden is present
- **Drafted into the rules:** § 3 — "Fuelling takes place at the fuel quay only, and only while the Quay
  Warden is present."
- **Rationale:** the Warden is the one person who can close the fuel valve from the quay, so a fuelling
  without the Warden has nobody who can stop it.
- **Confirm or override:** <"confirm", or "override: <what to do instead>">
