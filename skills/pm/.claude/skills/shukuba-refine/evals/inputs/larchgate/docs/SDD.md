# SDD — larchgate

**Status:** Settled · **Version:** 3

## 1. Overview

larchgate is a small service with one store of bookings and one outbound mail channel.

## 2. Principles

- A part owns one concern, and no other part decides it.

## 3. Parts

| Part | Owns | Must not own | Lives in |
|---|---|---|---|
| `bookings` | what a booking is, and whether a table is free for it | sending any message | `src/larchgate/bookings/` |
| `staff_view` | the day list staff read | changing a booking | `src/larchgate/staff_view/` |
