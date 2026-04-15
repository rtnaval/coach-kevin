"""
Tests for weather.forecast — mocks HTTP calls to avoid real API usage.
"""

import pytest
from unittest.mock import patch, MagicMock


def _mock_forecast_response(days: int = 3) -> dict:
    dates = [f"2026-04-{14 + i:02d}" for i in range(days)]
    return {
        "daily": {
            "time": dates,
            "temperature_2m_max": [22.0, 15.0, 5.0][:days],
            "temperature_2m_min": [12.0, 8.0, 1.0][:days],
            "precipitation_sum": [0.0, 2.0, 8.0][:days],
            "precipitation_probability_max": [10, 45, 80][:days],
            "wind_speed_10m_max": [15.0, 25.0, 55.0][:days],
            "wind_gusts_10m_max": [20.0, 35.0, 70.0][:days],
            "wind_direction_10m_dominant": [270.0, 180.0, 90.0][:days],
            "sunset": [f"2026-04-{14 + i:02d}T20:15" for i in range(days)],
        }
    }


@patch("weather.forecast.requests.get")
def test_get_forecast_returns_correct_number_of_days(mock_get):
    mock_resp = MagicMock()
    mock_resp.json.return_value = _mock_forecast_response(3)
    mock_resp.raise_for_status.return_value = None
    mock_get.return_value = mock_resp

    from weather.forecast import get_forecast

    result = get_forecast(days=3, lat=37.77, lon=-122.41)

    assert len(result) == 3


@patch("weather.forecast.requests.get")
def test_get_forecast_converts_celsius_to_fahrenheit(mock_get):
    mock_resp = MagicMock()
    mock_resp.json.return_value = _mock_forecast_response(1)
    mock_resp.raise_for_status.return_value = None
    mock_get.return_value = mock_resp

    from weather.forecast import get_forecast

    result = get_forecast(days=1, lat=37.77, lon=-122.41)

    day = result[0]
    # 22°C → 71.6°F
    assert abs(day["temp_max_f"] - 71.6) < 0.2


@patch("weather.forecast.requests.get")
def test_get_forecast_ride_ratings(mock_get):
    mock_resp = MagicMock()
    mock_resp.json.return_value = _mock_forecast_response(3)
    mock_resp.raise_for_status.return_value = None
    mock_get.return_value = mock_resp

    from weather.forecast import get_forecast

    result = get_forecast(days=3, lat=37.77, lon=-122.41)

    # Day 0: low rain, low wind → Good
    assert result[0]["ride_rating"] == "Good"
    # Day 1: moderate rain (45%) → Marginal
    assert result[1]["ride_rating"] == "Marginal"
    # Day 2: heavy rain (80%) → Bad
    assert result[2]["ride_rating"] == "Bad"


def test_degrees_to_cardinal():
    from weather.forecast import _degrees_to_cardinal

    assert _degrees_to_cardinal(0) == "N"
    assert _degrees_to_cardinal(45) == "NE"
    assert _degrees_to_cardinal(90) == "E"
    assert _degrees_to_cardinal(135) == "SE"
    assert _degrees_to_cardinal(180) == "S"
    assert _degrees_to_cardinal(225) == "SW"
    assert _degrees_to_cardinal(270) == "W"
    assert _degrees_to_cardinal(315) == "NW"
    assert _degrees_to_cardinal(360) == "N"


def test_get_forecast_raises_without_coordinates():
    """Should raise ValueError if no lat/lon and env vars are missing."""
    import os
    from weather.forecast import get_forecast

    orig_lat = os.environ.pop("WEATHER_LAT", None)
    orig_lon = os.environ.pop("WEATHER_LON", None)
    # Also clear config module values
    import config

    orig_cfg_lat = config.WEATHER_LAT
    orig_cfg_lon = config.WEATHER_LON
    config.WEATHER_LAT = None
    config.WEATHER_LON = None

    try:
        with pytest.raises(ValueError, match="WEATHER_LAT"):
            get_forecast()
    finally:
        config.WEATHER_LAT = orig_cfg_lat
        config.WEATHER_LON = orig_cfg_lon
        if orig_lat is not None:
            os.environ["WEATHER_LAT"] = orig_lat
        if orig_lon is not None:
            os.environ["WEATHER_LON"] = orig_lon


def test_rate_riding_conditions_extreme_heat():
    from weather.forecast import _rate_riding_conditions

    rating, note = _rate_riding_conditions(
        precip_mm=0, precip_prob=0, wind_kph=10, temp_c=40
    )
    assert rating == "Bad"
    assert "heat" in note.lower() or "extreme" in note.lower()


def test_rate_riding_conditions_freezing():
    from weather.forecast import _rate_riding_conditions

    rating, note = _rate_riding_conditions(
        precip_mm=0, precip_prob=0, wind_kph=5, temp_c=-2
    )
    assert rating == "Bad"
    assert "freez" in note.lower() or "indoor" in note.lower()


def test_rate_riding_conditions_dangerous_wind():
    from weather.forecast import _rate_riding_conditions

    rating, note = _rate_riding_conditions(
        precip_mm=0, precip_prob=0, wind_kph=55, temp_c=20
    )
    assert rating == "Bad"
    assert "wind" in note.lower()


def test_summarize_ride_days_format():
    from weather.forecast import summarize_ride_days

    forecast = [
        {
            "date": "2026-04-14",
            "ride_rating": "Good",
            "temp_max_f": 72.0,
            "precip_probability": 5,
            "wind_speed_kph": 10.0,
            "wind_direction": "NW",
            "ride_notes": "Good conditions",
        }
    ]
    summary = summarize_ride_days(forecast)
    assert "2026-04-14" in summary
    assert "Good" in summary
    assert "72.0" in summary
