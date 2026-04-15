"""
Strava OAuth2 authentication.
Handles token exchange and refresh using client credentials + refresh token flow.
Persists rotated refresh tokens to data/strava_token.json so they're never lost.
"""

import json
import logging
import os

import config  # noqa: F401 — ensures .env is loaded and logging is configured
from strava._session import get_session

logger = logging.getLogger(__name__)

TOKEN_URL = "https://www.strava.com/oauth/token"
# Sidecar file for persisting rotated refresh tokens (gitignored via data/)
_TOKEN_CACHE = os.path.join(
    os.path.dirname(__file__), "..", "data", "strava_token.json"
)


def get_access_token() -> str:
    """
    Exchange the stored refresh token for a fresh access token.
    Strava access tokens expire after 6 hours; this always fetches a current one.
    When Strava rotates the refresh token, the new one is persisted to
    data/strava_token.json so subsequent calls don't fail.

    Returns:
        str: Valid access token.

    Raises:
        ValueError: If required env vars are missing.
        requests.HTTPError: If the token request fails.
    """
    client_id = os.getenv("STRAVA_CLIENT_ID")
    client_secret = os.getenv("STRAVA_CLIENT_SECRET")
    # Prefer persisted token (may be newer than .env after rotation)
    refresh_token = _load_refresh_token() or os.getenv("STRAVA_REFRESH_TOKEN")

    if not all([client_id, client_secret, refresh_token]):
        raise ValueError(
            "Missing Strava credentials in .env (CLIENT_ID, CLIENT_SECRET, REFRESH_TOKEN)"
        )

    session = get_session()
    response = session.post(
        TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
    )
    response.raise_for_status()

    data = response.json()
    new_refresh = data.get("refresh_token")
    # FIX: was silently discarded — now persisted so auth doesn't break after rotation
    if new_refresh and new_refresh != refresh_token:
        logger.info("Strava refresh token rotated — persisting new token")
        _save_refresh_token(new_refresh)

    logger.debug("Strava access token obtained")
    return data["access_token"]


def _load_refresh_token() -> str | None:
    """Load a previously persisted refresh token, if any."""
    if os.path.exists(_TOKEN_CACHE):
        try:
            with open(_TOKEN_CACHE) as f:
                return json.load(f).get("refresh_token")
        except (json.JSONDecodeError, KeyError, OSError) as exc:
            logger.warning("Could not read cached refresh token: %s", exc)
            return None
    return None


def _save_refresh_token(token: str) -> None:
    """Persist a rotated refresh token to the sidecar cache file."""
    os.makedirs(os.path.dirname(_TOKEN_CACHE), exist_ok=True)
    with open(_TOKEN_CACHE, "w") as f:
        json.dump({"refresh_token": token}, f)
