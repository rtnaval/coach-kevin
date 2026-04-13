"""
Read events from Google Calendar to determine availability.
"""

from datetime import datetime, timezone
from googleapiclient.discovery import build
from calendar_api.auth import get_credentials


def get_busy_slots(days_ahead: int = 7) -> list[dict]:
    """
    Return busy time blocks from the user's primary calendar for the next N days.
    Uses the freebusy query endpoint for efficiency.

    Args:
        days_ahead: How many days to look ahead (default 7).

    Returns:
        List of dicts: [{"start": datetime, "end": datetime}, ...]
    """
    creds = get_credentials()
    service = build("calendar", "v3", credentials=creds)

    now = datetime.now(timezone.utc)
    time_min = now.isoformat()
    time_max = now.replace(day=now.day + days_ahead).isoformat()

    body = {
        "timeMin": time_min,
        "timeMax": time_max,
        "items": [{"id": "primary"}],
    }

    result = service.freebusy().query(body=body).execute()
    busy_raw = result["calendars"]["primary"]["busy"]

    return [
        {
            "start": datetime.fromisoformat(slot["start"]),
            "end": datetime.fromisoformat(slot["end"]),
        }
        for slot in busy_raw
    ]


def get_free_windows(days_ahead: int = 7, min_duration_hours: float = 1.0) -> list[dict]:
    """
    Return free windows of at least min_duration_hours within training hours (6am–9pm).

    Args:
        days_ahead: Days to scan ahead.
        min_duration_hours: Minimum free block size to return.

    Returns:
        List of dicts: [{"date": str (YYYY-MM-DD), "start": datetime, "end": datetime, "hours": float}, ...]
    """
    from datetime import timedelta

    busy = get_busy_slots(days_ahead)
    windows = []

    now = datetime.now(timezone.utc)
    training_start_hour = 6
    training_end_hour = 21

    for day_offset in range(days_ahead):
        day = now.date() + timedelta(days=day_offset)
        day_start = datetime(day.year, day.month, day.day, training_start_hour, 0, tzinfo=timezone.utc)
        day_end = datetime(day.year, day.month, day.day, training_end_hour, 0, tzinfo=timezone.utc)

        day_busy = sorted(
            [b for b in busy if b["start"].date() == day],
            key=lambda x: x["start"],
        )

        cursor = day_start
        for block in day_busy:
            if block["start"] > cursor:
                duration_h = (block["start"] - cursor).seconds / 3600
                if duration_h >= min_duration_hours:
                    windows.append({
                        "date": str(day),
                        "start": cursor,
                        "end": block["start"],
                        "hours": round(duration_h, 2),
                    })
            cursor = max(cursor, block["end"])

        if cursor < day_end:
            duration_h = (day_end - cursor).seconds / 3600
            if duration_h >= min_duration_hours:
                windows.append({
                    "date": str(day),
                    "start": cursor,
                    "end": day_end,
                    "hours": round(duration_h, 2),
                })

    return windows
