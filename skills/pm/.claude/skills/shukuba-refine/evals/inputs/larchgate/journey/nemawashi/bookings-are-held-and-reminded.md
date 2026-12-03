# 根回し Nemawashi seed — a booking is held and the guest is reminded

## What it is

A guest books a table and is told at once whether it is held; a reminder goes out before the booking;
staff see the day's bookings. Done: FR-1 to FR-4 hold end to end.

## Source

The SRS, FR-1 to FR-4 (`docs/SRS.md`), cut by the Principal PM.

## Stations — dynamic checklist

- [x] a-booking-is-taken — a guest books a table with a date, a time, a party size and an address
- [x] a-booking-is-confirmed — a booking is confirmed or refused at once, a refusal stating why
- [x] reminders-go-out — a reminder goes out 24 hours before a booking
- [ ] staff-see-the-day — staff see every booking for a day, earliest first
