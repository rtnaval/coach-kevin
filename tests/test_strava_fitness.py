"""
Tests for strava.fitness.estimate_training_load.
"""

from strava.fitness import (
    TREND_BUILDING_THRESHOLD,
    TREND_DECLINING_THRESHOLD,
    estimate_training_load,
)


def test_empty_activities_returns_zero_loads():
    result = estimate_training_load([])
    assert result["weekly_load"] == 0
    assert result["four_week_load"] == 0
    assert result["avg_weekly_load"] == 0.0
    assert result["load_trend"] == "maintaining"


def test_activities_within_7_days_count_as_weekly(sample_activities):
    result = estimate_training_load(sample_activities)
    # Days 1, 3, 5 are within 7 days — RE: 80 + 60 + 70 = 210
    assert result["weekly_load"] == 210


def test_four_week_load_sums_28_days(sample_activities):
    result = estimate_training_load(sample_activities)
    # Days 1,3,5,8,10,15,20,25 are all within 28 days — RE: 80+60+70+75+65+80+70+60 = 560
    assert result["four_week_load"] == 560


def test_avg_weekly_load_is_four_week_divided_by_4(sample_activities):
    result = estimate_training_load(sample_activities)
    assert result["avg_weekly_load"] == round(result["four_week_load"] / 4, 1)


def test_missing_relative_effort_is_skipped():
    """Activities without relative_effort should not crash or add to load."""
    from datetime import datetime, timezone

    activities = [
        {
            "id": 1,
            "name": "No RE ride",
            "sport_type": "Ride",
            "date": datetime.now(timezone.utc).isoformat(),
            "distance_km": 30,
            "distance_m": 30000,
            "elevation_m": 0,
            "relative_effort": None,
            "avg_hr": None,
            "max_hr": None,
        }
    ]
    result = estimate_training_load(activities)
    assert result["weekly_load"] == 0


def test_building_trend_detected():
    """More load in recent 2 weeks vs older 2 weeks → building."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)

    activities = []
    # Weeks 1-2 (recent): high load
    for days_ago in [1, 3, 5, 7, 9, 11, 13]:
        activities.append(
            {
                "id": days_ago,
                "date": (now - timedelta(days=days_ago)).isoformat(),
                "distance_km": 50,
                "elevation_m": 100,
                "relative_effort": 100,
            }
        )
    # Weeks 3-4 (older): low load
    for days_ago in [15, 17, 19, 21, 23, 25, 27]:
        activities.append(
            {
                "id": days_ago,
                "date": (now - timedelta(days=days_ago)).isoformat(),
                "distance_km": 30,
                "elevation_m": 50,
                "relative_effort": 50,
            }
        )

    result = estimate_training_load(activities)
    assert result["load_trend"] == "building"


def test_declining_trend_detected():
    """Less load in recent 2 weeks vs older 2 weeks → declining."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)

    activities = []
    # Weeks 1-2 (recent): low load
    for days_ago in [1, 3, 5, 7, 9, 11, 13]:
        activities.append(
            {
                "id": days_ago,
                "date": (now - timedelta(days=days_ago)).isoformat(),
                "distance_km": 20,
                "elevation_m": 50,
                "relative_effort": 40,
            }
        )
    # Weeks 3-4 (older): high load
    for days_ago in [15, 17, 19, 21, 23, 25, 27]:
        activities.append(
            {
                "id": days_ago,
                "date": (now - timedelta(days=days_ago)).isoformat(),
                "distance_km": 60,
                "elevation_m": 200,
                "relative_effort": 120,
            }
        )

    result = estimate_training_load(activities)
    assert result["load_trend"] == "declining"


def test_trend_thresholds_are_symmetric():
    """Verify the constants represent a 10% band."""
    assert TREND_BUILDING_THRESHOLD == 1.1
    assert TREND_DECLINING_THRESHOLD == 0.9


def test_malformed_date_is_skipped():
    """Activity with unparseable date should not raise."""
    activities = [
        {
            "id": 99,
            "date": "not-a-date",
            "distance_km": 50,
            "elevation_m": 100,
            "relative_effort": 80,
        }
    ]
    result = estimate_training_load(activities)
    assert result["weekly_load"] == 0
