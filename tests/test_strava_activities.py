"""
Tests for strava.activities._parse_activity.
"""

import strava.activities as activities_mod
from strava.activities import _parse_activity, get_gym_session_details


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


def test_get_gym_session_details_filters_by_sport_type(monkeypatch):
    """Only WeightTraining/RockClimbing should trigger a detail fetch."""
    calls = []

    def fake_detail(activity_id):
        calls.append(activity_id)
        return {
            "id": activity_id,
            "name": "stub",
            "sport_type": "WeightTraining",
            "date": "2026-06-10",
            "duration_min": 45.0,
            "private_note": "stub note",
            "description": None,
        }

    monkeypatch.setattr(activities_mod, "get_activity_detail", fake_detail)

    activities = [
        {"id": 1, "sport_type": "Ride"},
        {"id": 2, "sport_type": "WeightTraining"},
        {"id": 3, "sport_type": "VirtualRide"},
        {"id": 4, "sport_type": "RockClimbing"},
    ]
    sessions = get_gym_session_details(activities)

    assert calls == [2, 4]
    assert len(sessions) == 2


def test_get_gym_session_details_skips_empty_notes(monkeypatch):
    """Sessions with null/empty private_note (e.g. token scope too narrow) are dropped."""

    def detail_by_id(activity_id):
        notes = {
            10: "Bench 3x5 @ 185",
            11: None,
            12: "   ",  # whitespace-only also counts as empty
            13: "",
        }
        return {
            "id": activity_id,
            "name": "x",
            "sport_type": "WeightTraining",
            "date": "2026-06-10",
            "duration_min": 40.0,
            "private_note": notes[activity_id],
            "description": None,
        }

    monkeypatch.setattr(activities_mod, "get_activity_detail", detail_by_id)

    sessions = get_gym_session_details(
        [{"id": i, "sport_type": "WeightTraining"} for i in (10, 11, 12, 13)]
    )
    assert [s["id"] for s in sessions] == [10]


def test_get_gym_session_details_skips_failed_fetches(monkeypatch):
    """One bad activity shouldn't abort the whole sync."""

    def flaky_detail(activity_id):
        if activity_id == 2:
            raise RuntimeError("boom")
        return {
            "id": activity_id,
            "name": "ok",
            "sport_type": "WeightTraining",
            "date": "2026-06-10",
            "duration_min": 30.0,
            "private_note": "ok",
            "description": None,
        }

    monkeypatch.setattr(activities_mod, "get_activity_detail", flaky_detail)

    sessions = get_gym_session_details(
        [
            {"id": 1, "sport_type": "WeightTraining"},
            {"id": 2, "sport_type": "WeightTraining"},
            {"id": 3, "sport_type": "WeightTraining"},
        ]
    )
    assert {s["id"] for s in sessions} == {1, 3}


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
