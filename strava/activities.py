"""
Fetch and parse recent Strava activities.
"""

import logging

import config  # noqa: F401 — ensures .env loaded and logging configured
from strava.auth import get_access_token
from strava._session import get_session

logger = logging.getLogger(__name__)

BASE_URL = "https://www.strava.com/api/v3"

# Strava sport_types treated as "gym sessions" for private-note enrichment.
GYM_SPORT_TYPES = {"WeightTraining", "RockClimbing"}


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


def get_activity_detail(activity_id: int) -> dict:
    """
    Fetch the DetailedActivity object for one activity, which includes
    private_note and description (omitted from the list endpoint).

    Requires the token's scope to include activity:read (or activity:read_all
    for activities marked private).

    Returns a dict ready for db.upsert_gym_sessions().
    """
    token = get_access_token()
    session = get_session()
    response = session.get(
        f"{BASE_URL}/activities/{activity_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    raw = response.json()
    return {
        "id": raw.get("id"),
        "name": raw.get("name"),
        "sport_type": raw.get("sport_type"),
        "date": (raw.get("start_date_local") or "")[:10],
        "duration_min": round((raw.get("moving_time") or 0) / 60, 1),
        "private_note": raw.get("private_note"),
        "description": raw.get("description"),
    }


def get_gym_session_details(activities: list[dict]) -> list[dict]:
    """
    Filter parsed activities to gym/climbing sport_types and fetch the detail
    object for each so private_note is included. Sessions whose private_note
    is null/empty are skipped — the activity is already in the activities
    table, so a noteless row here would just be noise. If every gym activity
    comes back empty, that's the signal to re-authorize Strava with a wider
    scope (activity:read / activity:read_all).
    """
    sessions = []
    for act in activities:
        if act.get("sport_type") not in GYM_SPORT_TYPES:
            continue
        try:
            detail = get_activity_detail(act["id"])
        except Exception as exc:  # noqa: BLE001 — non-fatal per activity
            logger.warning(
                "Could not fetch detail for activity %s: %s", act.get("id"), exc
            )
            continue
        if not (detail.get("private_note") or "").strip():
            logger.debug(
                "Skipping gym session %s — no private_note", detail.get("id")
            )
            continue
        sessions.append(detail)
    return sessions
