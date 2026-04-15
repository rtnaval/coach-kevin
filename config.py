"""
Centralized configuration for Coach Kevin.

Loads .env once at import time, validates required variables,
and exposes typed constants used across all modules.

All other modules should import from here instead of calling
load_dotenv() or os.getenv() directly for core settings.
"""

import logging
import os

from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# API credentials
# ---------------------------------------------------------------------------

ANTHROPIC_API_KEY: str | None = os.getenv("ANTHROPIC_API_KEY")
STRAVA_CLIENT_ID: str | None = os.getenv("STRAVA_CLIENT_ID")
STRAVA_CLIENT_SECRET: str | None = os.getenv("STRAVA_CLIENT_SECRET")
STRAVA_REFRESH_TOKEN: str | None = os.getenv("STRAVA_REFRESH_TOKEN")

# ---------------------------------------------------------------------------
# Google Calendar
# ---------------------------------------------------------------------------

GOOGLE_CREDENTIALS_PATH: str = os.getenv("GOOGLE_CREDENTIALS_PATH", "credentials.json")
GOOGLE_TOKEN_PATH: str = os.getenv("GOOGLE_TOKEN_PATH", "token.json")

# ---------------------------------------------------------------------------
# Weather
# ---------------------------------------------------------------------------

WEATHER_LAT: str | None = os.getenv("WEATHER_LAT")
WEATHER_LON: str | None = os.getenv("WEATHER_LON")
ZIP_CODE: str | None = os.getenv("ZIP_CODE")

# ---------------------------------------------------------------------------
# Timezone
# ---------------------------------------------------------------------------

TIMEZONE: str = os.getenv("TIMEZONE", "America/Los_Angeles")

# ---------------------------------------------------------------------------
# Startup validation
# ---------------------------------------------------------------------------

_REQUIRED: list[tuple[str, str | None]] = [
    ("ANTHROPIC_API_KEY", ANTHROPIC_API_KEY),
    ("STRAVA_CLIENT_ID", STRAVA_CLIENT_ID),
    ("STRAVA_CLIENT_SECRET", STRAVA_CLIENT_SECRET),
    ("STRAVA_REFRESH_TOKEN", STRAVA_REFRESH_TOKEN),
]

_missing = [name for name, val in _REQUIRED if not val]
if _missing:
    logger.warning(
        "Missing required environment variables: %s  —  "
        "copy .env.example to .env and fill in values.",
        ", ".join(_missing),
    )
