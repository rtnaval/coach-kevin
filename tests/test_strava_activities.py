"""
Tests for strava.activities._parse_activity.
"""

from strava.activities import _parse_activity


def test_parse_activity_full_record():
    raw = {
        "id": 12345,
        "name": "Morning Ride",
        "type": "Ride",
        "sport_type": "MountainBikeRide",
        "start_date_local": "2026-04-10T07:30:00Z",
        "distance": 45000,
        "moving_time": 5400,
        "elapsed_time": 5700,
        "total_elevation_gain": 350,
        "average_heartrate": 142.5,
        "max_heartrate": 168,
        "suffer_score": 75,
        "perceived_exertion": 6,
    }
    parsed = _parse_activity(raw)

    assert parsed["id"] == 12345
    assert parsed["name"] == "Morning Ride"
    assert parsed["sport_type"] == "MountainBikeRide"
    assert parsed["distance_km"] == 45.0
    assert parsed["moving_time_min"] == 90.0
    assert parsed["elevation_m"] == 350
    assert parsed["avg_hr"] == 142.5
    assert parsed["max_hr"] == 168
    assert parsed["relative_effort"] == 75
    assert parsed["perceived_exertion"] == 6
    assert parsed["date"] == "2026-04-10T07:30:00Z"


def test_parse_activity_missing_optional_fields():
    """Activities without HR or suffer_score should not crash."""
    raw = {
        "id": 1,
        "name": "Easy spin",
        "type": "Ride",
        "sport_type": "Ride",
        "start_date_local": "2026-04-10T09:00:00Z",
        "distance": 20000,
        "moving_time": 3600,
        "elapsed_time": 3700,
        "total_elevation_gain": 50,
    }
    parsed = _parse_activity(raw)

    assert parsed["avg_hr"] is None
    assert parsed["max_hr"] is None
    assert parsed["relative_effort"] is None
    assert parsed["distance_km"] == 20.0
    assert parsed["moving_time_min"] == 60.0


def test_parse_activity_zero_distance():
    raw = {
        "id": 2,
        "name": "Stationary",
        "type": "VirtualRide",
        "sport_type": "VirtualRide",
        "start_date_local": "2026-04-10T18:00:00Z",
        "distance": 0,
        "moving_time": 1800,
        "elapsed_time": 1800,
        "total_elevation_gain": 0,
    }
    parsed = _parse_activity(raw)
    assert parsed["distance_km"] == 0.0
    assert parsed["distance_m"] == 0
