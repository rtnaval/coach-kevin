"""
Read events from Google Calendar to determine availability.
"""

import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from googleapiclient.discovery import build

import config
from calendar_api.auth import get_credentials

logger = logging.getLogger(__name__)

LOCAL_TZ = ZoneInfo(config.TIMEZONE)
TRAINING_START_HOUR = 6
TRAINING_END_HOUR = 21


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
    # FIX: was now.replace(day=now.day + days_ahead) which crashes near month-end
    time_max = now + timedelta(days=days_ahead)

    body = {
        "timeMin": now.isoformat(),
        "timeMax": time_max.isoformat(),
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


def get_free_windows(
    days_ahead: int = 7, min_duration_hours: float = 1.0
) -> list[dict]:
    """
    Return free windows of at least min_duration_hours within training hours (6am–9pm local).

    Args:
        days_ahead: Days to scan ahead.
        min_duration_hours: Minimum free block size to return.

    Returns:
        List of dicts with keys: "date" (YYYY-MM-DD str), "start" (datetime),
        "end" (datetime), "hours" (float).
    """
    busy = get_busy_slots(days_ahead)
    windows = []

    # FIX: derive today in local time, not UTC
    today = datetime.now(LOCAL_TZ).date()

    for day_offset in range(days_ahead):
        day = today + timedelta(days=day_offset)
        # FIX: training hour boundaries in local time (was UTC — offset by 7-8 hours)
        day_start = datetime(
            day.year, day.month, day.day, TRAINING_START_HOUR, 0, tzinfo=LOCAL_TZ
        )
        day_end = datetime(
            day.year, day.month, day.day, TRAINING_END_HOUR, 0, tzinfo=LOCAL_TZ
        )

        day_busy = sorted(
            [b for b in busy if b["start"].astimezone(LOCAL_TZ).date() == day],
            key=lambda x: x["start"],
        )

        cursor = day_start
        for block in day_busy:
            block_start = block["start"].astimezone(LOCAL_TZ)
            block_end = block["end"].astimezone(LOCAL_TZ)
            if block_start > cursor:
                # FIX: was .seconds which truncates at 86399 — use .total_seconds()
                duration_h = (block_start - cursor).total_seconds() / 3600
                if duration_h >= min_duration_hours:
                    windows.append(
                        {
                            "date": str(day),
                            "start": cursor,
                            "end": block_start,
                            "hours": round(duration_h, 2),
                        }
                    )
            cursor = max(cursor, block_end)

        if cursor < day_end:
            # FIX: was .seconds
            duration_h = (day_end - cursor).total_seconds() / 3600
            if duration_h >= min_duration_hours:
                windows.append(
                    {
                        "date": str(day),
                        "start": cursor,
                        "end": day_end,
                        "hours": round(duration_h, 2),
                    }
                )

    return windows
