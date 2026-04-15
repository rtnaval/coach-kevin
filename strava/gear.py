"""
Fetch athlete gear (bikes) from the Strava API.
"""

import logging

import config  # noqa: F401 — ensures .env loaded and logging configured
from strava.auth import get_access_token
from strava._session import get_session

logger = logging.getLogger(__name__)

BASE_URL = "https://www.strava.com/api/v3"

# Default maintenance components and intervals (km) by bike type.
# Seeded automatically the first time a bike is viewed.
BIKE_TYPE_DEFAULTS = {
    "mtb": [
        ("Chain", 1500),
        ("Cassette", 5000),
        ("Chainring", 10000),
        ("Brake pads", 2000),
        ("Tires (tubeless)", 4000),
        ("Fork lowers service", 1000),
        ("Fork full service", 4000),
        ("Rear shock service", 4000),
        ("Dropper post service", 1500),
        ("Bottom bracket", 5000),
    ],
    "gravel": [
        ("Chain", 2500),
        ("Cassette", 7000),
        ("Chainring", 14000),
        ("Brake pads", 3000),
        ("Tires", 5000),
        ("Bottom bracket", 8000),
    ],
    "road": [
        ("Chain", 2500),
        ("Cassette", 7000),
        ("Chainring", 14000),
        ("Brake pads", 3000),
        ("Tires", 4000),
        ("Bottom bracket", 8000),
    ],
    "commuter": [
        ("Chain", 2000),
        ("Cassette", 6000),
        ("Brake pads", 3000),
        ("Tires", 6000),
    ],
}


def get_athlete_bikes() -> list[dict]:
    """
    Fetch all bikes for the authenticated athlete.

    Returns:
        List of SummaryGear dicts with id, name, primary, distance_km.
    """
    token = get_access_token()
    logger.debug("Fetching athlete bikes from Strava")
    session = get_session()
    response = session.get(
        f"{BASE_URL}/athlete",
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    bikes = [_parse_summary_gear(b) for b in response.json().get("bikes", [])]
    logger.debug("Found %d bikes", len(bikes))
    return bikes


def get_gear_detail(gear_id: str) -> dict:
    """
    Fetch detailed info for a specific piece of gear.

    Args:
        gear_id: Strava gear ID string (e.g. "b12345678").

    Returns:
        DetailedGear dict with id, name, distance_km, brand_name, model_name,
        frame_type, description.
    """
    token = get_access_token()
    logger.debug("Fetching gear detail for gear_id=%s", gear_id)
    session = get_session()
    response = session.get(
        f"{BASE_URL}/gear/{gear_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    response.raise_for_status()
    return _parse_detail_gear(response.json())


def detect_bike_type(gear: dict) -> str:
    """
    Infer bike type from Strava gear detail to select default components.
    Returns one of: "mtb", "gravel", "road", "commuter".

    Checks frame_type first, then falls back to name keyword matching.
    Strava frame_type: 1=Road, 2=Mountain, 3=Cross, 4=TT, 5=Track, 6=Gravel
    """
    frame_type = gear.get("frame_type")
    name = (gear.get("name") or "").lower()

    if frame_type == 2:
        return "mtb"
    if frame_type in (3, 6):
        return "gravel"

    # Name-based fallback
    if any(w in name for w in ("commut", "cargo", "city", "urban")):
        return "commuter"
    if any(
        w in name
        for w in (
            "mountain",
            "mtb",
            "trail",
            "enduro",
            "xc",
            "hardtail",
            "full",
            "chisel",
            "stumpy",
            "stumpjumper",
            "hightower",
            "ripmo",
            "ripley",
            "tallboy",
            "jeffsy",
            "scout",
            "roscoe",
            "marlin",
            "evo",
        )
    ):
        return "mtb"
    if any(w in name for w in ("gravel", "cx", "cross", "adventure", "allroad")):
        return "gravel"

    return "road"


def _parse_summary_gear(raw: dict) -> dict:
    return {
        "id": raw.get("id"),
        "name": raw.get("name"),
        "primary": raw.get("primary", False),
        "distance_km": round(raw.get("distance", 0) / 1000, 1),
    }


def _parse_detail_gear(raw: dict) -> dict:
    return {
        "id": raw.get("id"),
        "name": raw.get("name"),
        "primary": raw.get("primary", False),
        "distance_km": round(raw.get("distance", 0) / 1000, 1),
        "brand_name": raw.get("brand_name"),
        "model_name": raw.get("model_name"),
        "frame_type": raw.get("frame_type"),
        "description": raw.get("description"),
    }
