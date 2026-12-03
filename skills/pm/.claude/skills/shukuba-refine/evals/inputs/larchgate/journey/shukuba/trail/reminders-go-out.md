# 宿場 Shukuba — a reminder goes out before a booking

*Item 3 on the active 根回し Nemawashi `bookings-are-held-and-reminded`. Slug: `reminders-go-out`.*

## What it is

A guest is sent a reminder 24 hours before a booking (FR-3). Walked as the change unit
`reminders-are-sent`.

## Reached when

- `pytest tests/` exits 0.
- `tests/test_reminders.py::test_reminder_is_due_24_hours_before` passes.

## Guardrail

- The text of the reminder is not here.
- **Not here:** `staff-see-the-day`.
