"""
Pull fitness & freshness data and HR zones from Strava Premium endpoints.
"""

import logging

import config  # noqa: F401 — ensures .env loaded and logging configured
from strava.auth import get_access_token
from strava._session import get_session

logger = logging.getLogger(__name__)

BASE_URL = "https://www.strava.com/api/v3"

# Load trend thresholds: second two-week block vs first two-week block
TREND_BUILDING_THRESHOLD = 1.1  # >10% growth → building
TREND_DECLINING_THRESHOLD = 0.9  # <10% of prior → declining


def get_hr_zones() -> dict:
    """
    Fetch heart rate zones from the athlete's Strava profile.
    Requires Strava Premium.

    Returns:
        Dict with 'heart_rate' key containing zone definitions:
        {
            "heart_rate": {
                "custom_zones": bool,
                "zones": [{"min": int, "max": int}, ...]  # 5 zones
            }
        }
    """
    token = get_access_token()
    logger.debug("Fetching HR zones from Strava")
    session = get_session()
    response = session.get(
        f"{BASE_URL}/athlete/zones",
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    return response.json()


def get_athlete_stats() -> dict:
    """
    Fetch lifetime and recent stats for the authenticated athlete.
    Includes recent ride totals, ytd ride totals, all-time totals.

    Returns:
        Dict with recent_ride_totals, ytd_ride_totals, all_ride_totals.
        Each contains: count, distance, moving_time, elapsed_time, elevation_gain.
    """
    token = get_access_token()
    session = get_session()

    # First get athlete ID
    logger.debug("Fetching athlete profile from Strava")
    athlete_resp = session.get(
        f"{BASE_URL}/athlete",
        headers={"Authorization": f"Bearer {token}"},
    )
    athlete_resp.raise_for_status()
    athlete_id = athlete_resp.json()["id"]

    logger.debug("Fetching athlete stats for athlete_id=%s", athlete_id)
    stats_resp = session.get(
        f"{BASE_URL}/athletes/{athlete_id}/stats",
        headers={"Authorization": f"Bearer {token}"},
    )
    stats_resp.raise_for_status()
    return stats_resp.json()


def estimate_training_load(activities: list[dict]) -> dict:
    """
    Estimate training load from recent activities using Relative Effort (suffer_score).
    Strava's Fitness & Freshness (CTL/ATL/TSB) is not exposed via API directly,
    so we approximate using Relative Effort scores and recency weighting.

    Args:
        activities: List of parsed activity dicts from activities.get_recent_activities().

    Returns:
        Dict with:
            - weekly_load: Relative Effort sum for the last 7 days
            - four_week_load: Relative Effort sum for the last 28 days
            - avg_weekly_load: four_week_load / 4
            - load_trend: "building", "maintaining", or "declining"
    """
    from datetime import date, datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    week_ago = now - timedelta(days=7)
    four_weeks_ago = now - timedelta(days=28)
    two_weeks_ago = now - timedelta(days=14)

    # Calendar week (Mon–Sun) using local activity dates so Sunday evening rides
    # aren't cut off by UTC midnight rolling into Monday.
    today_local = date.today()
    week_start_date = today_local - timedelta(days=today_local.weekday())  # Monday
    week_end_date = week_start_date + timedelta(days=6)  # Sunday (inclusive)

    weekly_load = 0
    weekly_distance_km = 0.0
    weekly_elevation_m = 0.0
    four_week_load = 0
    first_two_weeks_load = 0  # weeks 3-4 ago
    second_two_weeks_load = 0  # weeks 1-2 ago

    for act in activities:
        try:
            act_date = datetime.fromisoformat(act["date"].replace("Z", "+00:00"))
        except (ValueError, AttributeError):
            continue

        re = act.get("relative_effort") or 0

        # Distance and elevation: compare local activity date against Mon–Sun window.
        # start_date_local from Strava is local time, so strip tzinfo before taking .date().
        act_local_date = act_date.replace(tzinfo=None).date()
        if week_start_date <= act_local_date <= week_end_date:
            weekly_distance_km += act.get("distance_km", 0) or 0
            weekly_elevation_m += act.get("elevation_m", 0) or 0

        if re == 0:
            continue

        if act_date >= four_weeks_ago:
            four_week_load += re
            if act_date < two_weeks_ago:
                first_two_weeks_load += re
            else:
                second_two_weeks_load += re
        if act_date >= week_ago:
            weekly_load += re

    avg_weekly_load = round(four_week_load / 4, 1)

    if second_two_weeks_load > first_two_weeks_load * TREND_BUILDING_THRESHOLD:
        trend = "building"
    elif second_two_weeks_load < first_two_weeks_load * TREND_DECLINING_THRESHOLD:
        trend = "declining"
    else:
        trend = "maintaining"

    logger.debug(
        "Training load — weekly: %d, 4wk: %d, avg: %.1f, trend: %s",
        weekly_load,
        four_week_load,
        avg_weekly_load,
        trend,
    )

    return {
        "weekly_load": weekly_load,
        "weekly_distance_km": round(weekly_distance_km, 1),
        "weekly_elevation_m": round(weekly_elevation_m),
        "four_week_load": four_week_load,
        "avg_weekly_load": avg_weekly_load,
        "load_trend": trend,
    }
