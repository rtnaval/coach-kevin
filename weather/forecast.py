"""
Weather forecast via Open-Meteo (free, no API key required).
Default location is read from .env — never hardcoded.
Optional lat/lon override supported for zip code lookups.
"""

import logging

import requests

import config

logger = logging.getLogger(__name__)

OPEN_METEO_URL = "https://api.open-meteo.com/v1/forecast"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"


def get_forecast(days: int = 7, lat: float = None, lon: float = None) -> list[dict]:
    """
    Fetch a daily weather forecast for the configured location.

    Args:
        days: Number of days to forecast (1–16).
        lat: Optional latitude override. If omitted, reads WEATHER_LAT from .env.
        lon: Optional longitude override. If omitted, reads WEATHER_LON from .env.

    Returns:
        List of daily forecast dicts, one per day:
        {
            "date": "YYYY-MM-DD",
            "temp_max_c": float,
            "temp_min_c": float,
            "temp_max_f": float,
            "temp_min_f": float,
            "precip_mm": float,
            "precip_probability": int,   # percent
            "wind_speed_kph": float,
            "wind_gusts_kph": float,
            "wind_direction": str,        # e.g. "NW"
            "ride_rating": str,           # "Good", "Marginal", "Bad"
            "ride_notes": str,            # human-readable reason
        }
    """
    if lat is None or lon is None:
        lat = config.WEATHER_LAT
        lon = config.WEATHER_LON
        if not lat or not lon:
            raise ValueError("WEATHER_LAT and WEATHER_LON must be set in .env")

    params = {
        "latitude": lat,
        "longitude": lon,
        "daily": [
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "precipitation_probability_max",
            "wind_speed_10m_max",
            "wind_gusts_10m_max",
            "wind_direction_10m_dominant",
            "sunset",
        ],
        "temperature_unit": "celsius",
        "wind_speed_unit": "kmh",
        "precipitation_unit": "mm",
        "forecast_days": days,
        "timezone": config.TIMEZONE,
    }

    logger.debug("Fetching %d-day forecast for lat=%s lon=%s", days, lat, lon)
    response = requests.get(
        OPEN_METEO_URL, params=params, headers={"User-Agent": "CoachKevin/1.0"}
    )
    response.raise_for_status()
    data = response.json()["daily"]

    forecasts = []
    for i, date in enumerate(data["time"]):
        temp_max = data["temperature_2m_max"][i]
        temp_min = data["temperature_2m_min"][i]
        precip = data["precipitation_sum"][i] or 0
        precip_prob = data["precipitation_probability_max"][i] or 0
        wind = data["wind_speed_10m_max"][i] or 0
        gusts = data["wind_gusts_10m_max"][i] or 0
        wind_dir_deg = data["wind_direction_10m_dominant"][i] or 0
        sunset_raw = data.get("sunset", [None] * (i + 1))[i]
        sunset_time = sunset_raw.split("T")[1] if sunset_raw else None

        rating, notes = _rate_riding_conditions(
            precip_mm=precip,
            precip_prob=precip_prob,
            wind_kph=wind,
            temp_c=temp_max,
        )

        forecasts.append(
            {
                "date": date,
                "temp_max_c": temp_max,
                "temp_min_c": temp_min,
                "temp_max_f": (
                    round(temp_max * 9 / 5 + 32, 1) if temp_max is not None else None
                ),
                "temp_min_f": (
                    round(temp_min * 9 / 5 + 32, 1) if temp_min is not None else None
                ),
                "precip_mm": precip,
                "precip_probability": precip_prob,
                "wind_speed_kph": wind,
                "wind_gusts_kph": gusts,
                "wind_direction": _degrees_to_cardinal(wind_dir_deg),
                "sunset": sunset_time,
                "ride_rating": rating,
                "ride_notes": notes,
            }
        )

    return forecasts


def geocode_zip(zip_code: str) -> tuple[float, float]:
    """
    Convert a US ZIP code to (lat, lon) via Nominatim (free, no API key).

    Args:
        zip_code: US postal code string (e.g. "98101").

    Returns:
        Tuple of (latitude, longitude) as floats.

    Raises:
        ValueError: If the ZIP code is not found.
        requests.HTTPError: On network errors.
    """
    response = requests.get(
        NOMINATIM_URL,
        params={
            "postalcode": zip_code,
            "countrycodes": "us",
            "format": "json",
            "limit": 1,
        },
        headers={"User-Agent": "CoachKevin/1.0 (training-scheduler)"},
        timeout=5,
    )
    response.raise_for_status()
    results = response.json()
    if not results:
        raise ValueError(f"Could not find location for ZIP code: {zip_code}")
    return float(results[0]["lat"]), float(results[0]["lon"])


def summarize_ride_days(forecast: list[dict]) -> str:
    """
    Return a compact text summary of the week's riding conditions.
    Used in the agent's context window.

    Args:
        forecast: Output of get_forecast().

    Returns:
        Multi-line string, one line per day.
    """
    lines = []
    for day in forecast:
        lines.append(
            f"{day['date']}  {day['ride_rating']:8}  "
            f"{day['temp_max_f']}°F  "
            f"Rain {day['precip_probability']}%  "
            f"Wind {day['wind_speed_kph']}kph {day['wind_direction']}  "
            f"— {day['ride_notes']}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _rate_riding_conditions(
    precip_mm: float,
    precip_prob: int,
    wind_kph: float,
    temp_c: float,
) -> tuple[str, str]:
    """Rate a day as Good / Marginal / Bad for outdoor riding."""
    reasons = []

    if precip_mm > 5 or precip_prob > 70:
        return "Bad", "Heavy rain expected — consider gym or trainer"
    if precip_mm > 1 or precip_prob > 40:
        reasons.append(f"rain {precip_prob}%")

    if wind_kph > 50:
        return "Bad", f"Dangerous winds {wind_kph}kph — skip outdoor ride"
    if wind_kph > 30:
        reasons.append(f"strong winds {wind_kph}kph")

    if temp_c is not None:
        if temp_c > 38:
            return "Bad", f"Extreme heat {round(temp_c*9/5+32)}°F — ride early or skip"
        if temp_c < 0:
            return "Bad", f"Freezing temps {round(temp_c*9/5+32)}°F — indoor day"
        if temp_c > 33:
            reasons.append(f"hot {round(temp_c*9/5+32)}°F")
        if temp_c < 5:
            reasons.append(f"cold {round(temp_c*9/5+32)}°F")

    if reasons:
        return "Marginal", "Manageable but watch: " + ", ".join(reasons)

    return "Good", "Good conditions for riding"


def _degrees_to_cardinal(degrees: float) -> str:
    """Convert wind direction degrees to cardinal direction string."""
    directions = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    idx = round(degrees / 45) % 8
    return directions[idx]
