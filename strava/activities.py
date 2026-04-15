"""
Fetch and parse recent Strava activities.
"""

import logging

import requests

import config  # noqa: F401 — ensures .env loaded and logging configured
from strava.auth import get_access_token
from strava._session import get_session

logger = logging.getLogger(__name__)

BASE_URL = "https://www.strava.com/api/v3"


def get_recent_activities(n: int = 20) -> list[dict]:
    """
    Fetch the most recent N activities from Strava.

    Args:
        n: Number of activities to return (default 20, max 200 per page).

    Returns:
        List of activity dicts with keys: id, name, type, sport_type,
        start_date_local, distance, moving_time, elapsed_time,
        total_elevation_gain, average_heartrate, max_heartrate,
        suffer_score (Relative Effort).
    """
    token = get_access_token()
    logger.debug("Fetching %d recent activities from Strava", n)
    session = get_session()
    response = session.get(
        f"{BASE_URL}/athlete/activities",
        headers={"Authorization": f"Bearer {token}"},
        params={"per_page": n, "page": 1},
    )
    response.raise_for_status()

    activities = response.json()
    logger.debug("Fetched %d activities", len(activities))
    return [_parse_activity(a) for a in activities]


def _parse_activity(raw: dict) -> dict:
    """Extract relevant fields from a raw Strava activity object."""
    return {
        "id": raw.get("id"),
        "name": raw.get("name"),
        "type": raw.get("type"),
        "sport_type": raw.get("sport_type"),
        "date": raw.get("start_date_local"),
        "distance_m": raw.get("distance", 0),
        "distance_km": round(raw.get("distance", 0) / 1000, 2),
        "moving_time_s": raw.get("moving_time", 0),
        "moving_time_min": round(raw.get("moving_time", 0) / 60, 1),
        "elevation_m": raw.get("total_elevation_gain", 0),
        "avg_hr": raw.get("average_heartrate"),
        "max_hr": raw.get("max_heartrate"),
        "relative_effort": raw.get("suffer_score"),  # Strava Premium: Relative Effort
        "perceived_exertion": raw.get("perceived_exertion"),
    }
