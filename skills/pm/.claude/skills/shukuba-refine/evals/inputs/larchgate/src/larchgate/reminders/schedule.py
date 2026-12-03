"""When a reminder is sent."""

from datetime import datetime, timedelta

LEAD = timedelta(hours=24)


def send_time(booking_start: datetime) -> datetime:
    return booking_start - LEAD
