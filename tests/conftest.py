"""
Shared test fixtures for Coach Kevin.
"""

import os
import sys
from unittest.mock import MagicMock
import pytest

# Ensure dummy env vars are set before any module imports config.py
os.environ.setdefault("ANTHROPIC_API_KEY", "test-anthropic-key")
os.environ.setdefault("STRAVA_CLIENT_ID", "test-strava-id")
os.environ.setdefault("STRAVA_CLIENT_SECRET", "test-strava-secret")
os.environ.setdefault("STRAVA_REFRESH_TOKEN", "test-strava-refresh")
os.environ.setdefault("WEATHER_LAT", "37.7749")
os.environ.setdefault("WEATHER_LON", "-122.4194")

# ---------------------------------------------------------------------------
# Stub out Google API client libraries if they can't be imported
# (the cryptography/cffi stack may be broken in some environments).
# ---------------------------------------------------------------------------


def _try_import(name: str) -> bool:
    try:
        __import__(name)
        return True
    except BaseException:
        return False


if not _try_import("googleapiclient.discovery"):
    for mod in [
        "googleapiclient",
        "googleapiclient.discovery",
        "google.oauth2",
        "google.oauth2.credentials",
        "google.oauth2.service_account",
        "google.auth",
        "google.auth.transport",
        "google.auth.transport.requests",
        "google_auth_oauthlib",
        "google_auth_oauthlib.flow",
    ]:
        if mod not in sys.modules:
            sys.modules[mod] = MagicMock()


@pytest.fixture
def sample_activities():
    """A small list of parsed activity dicts matching the strava.activities output shape."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)

    def _act(
        days_ago: int, re: int, distance_km: float, elevation_m: float = 100
    ) -> dict:
        dt = now - timedelta(days=days_ago)
        return {
            "id": days_ago,
            "name": f"Ride {days_ago}d ago",
            "type": "Ride",
            "sport_type": "Ride",
            "date": dt.isoformat(),
            "distance_m": distance_km * 1000,
            "distance_km": distance_km,
            "moving_time_s": 3600,
            "moving_time_min": 60.0,
            "elevation_m": elevation_m,
            "avg_hr": 140,
            "max_hr": 165,
            "relative_effort": re,
            "perceived_exertion": None,
        }

    return [
        _act(1, re=80, distance_km=50),
        _act(3, re=60, distance_km=40),
        _act(5, re=70, distance_km=45),
        _act(8, re=75, distance_km=55),
        _act(10, re=65, distance_km=42),
        _act(15, re=80, distance_km=50),
        _act(20, re=70, distance_km=48),
        _act(25, re=60, distance_km=38),
    ]


@pytest.fixture
def tmp_db(tmp_path, monkeypatch):
    """Provide a fresh temporary SQLite database for each test."""
    db_file = str(tmp_path / "test.db")
    monkeypatch.setattr("db.database.DB_PATH", db_file)
    from db.database import init_db

    init_db()
    return db_file
