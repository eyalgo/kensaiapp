# Change Design — reminders-are-sent

**Category:** feature
**Behaviour:** changing
**Publishes text:** no
**Needs a plan:** no — one new module and one test file, and nothing has to land before anything else.

---

## 1. Change Summary

A reminder's due time is worked out in one place, `src/larchgate/reminders/schedule.py`.

## 2. Blast Radius

| Module | Status | What changes |
|---|---|---|
| `src/larchgate/reminders/schedule.py` | New | `send_time` returns a booking's start less 24 hours. |

## 5. Test Additions

| Test file | Layer | What to add |
|---|---|---|
| `tests/test_reminders.py` | 1 — Unit | `test_reminder_is_due_24_hours_before` |

---

## Records this change makes false

- `docs/SDD.md` § 3 — the parts table lists no part that owns when a reminder is sent → it should list a `reminders` part that owns when a reminder is sent and must not own the text of one.
- `docs/SRS.md` § FR-3 — a reminder's lead time → it should say a reminder goes out 24 hours before a booking.
