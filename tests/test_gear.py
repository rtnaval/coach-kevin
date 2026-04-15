"""
Tests for strava.gear — parsing and bike type detection.
"""

from strava.gear import (
    _parse_summary_gear,
    _parse_detail_gear,
    detect_bike_type,
    BIKE_TYPE_DEFAULTS,
)


def test_parse_summary_gear():
    raw = {"id": "b123", "name": "My Road Bike", "primary": True, "distance": 15000}
    parsed = _parse_summary_gear(raw)
    assert parsed["id"] == "b123"
    assert parsed["name"] == "My Road Bike"
    assert parsed["primary"] is True
    assert parsed["distance_km"] == 15.0


def test_parse_summary_gear_zero_distance():
    raw = {"id": "b456", "name": "New Bike", "primary": False}
    parsed = _parse_summary_gear(raw)
    assert parsed["distance_km"] == 0.0


def test_parse_detail_gear():
    raw = {
        "id": "b789",
        "name": "Trail Ripper",
        "primary": False,
        "distance": 8000,
        "brand_name": "Trek",
        "model_name": "Marlin 7",
        "frame_type": 2,
        "description": "Great trail bike",
    }
    parsed = _parse_detail_gear(raw)
    assert parsed["brand_name"] == "Trek"
    assert parsed["model_name"] == "Marlin 7"
    assert parsed["frame_type"] == 2
    assert parsed["distance_km"] == 8.0


def test_detect_bike_type_from_frame_type():
    assert detect_bike_type({"frame_type": 2, "name": ""}) == "mtb"
    assert detect_bike_type({"frame_type": 3, "name": ""}) == "gravel"
    assert detect_bike_type({"frame_type": 6, "name": ""}) == "gravel"
    assert detect_bike_type({"frame_type": 1, "name": "Road Bike"}) == "road"


def test_detect_bike_type_from_name_keywords():
    assert detect_bike_type({"frame_type": None, "name": "Stumpjumper EVO"}) == "mtb"
    assert detect_bike_type({"frame_type": None, "name": "Gravel King"}) == "gravel"
    assert (
        detect_bike_type({"frame_type": None, "name": "City Cruiser commuter"})
        == "commuter"
    )
    assert detect_bike_type({"frame_type": None, "name": "Unknown Bike"}) == "road"


def test_bike_type_defaults_have_required_keys():
    for bike_type, components in BIKE_TYPE_DEFAULTS.items():
        for name, interval in components:
            assert isinstance(name, str) and name
            assert isinstance(interval, (int, float)) and interval > 0
