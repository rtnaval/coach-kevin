"""
Strava OAuth2 authentication.
Handles token exchange and refresh using client credentials + refresh token flow.
"""

import os
import requests
from dotenv import load_dotenv

load_dotenv()

TOKEN_URL = "https://www.strava.com/oauth/token"


def get_access_token() -> str:
    """
    Exchange the stored refresh token for a fresh access token.
    Strava access tokens expire after 6 hours; this always fetches a current one.

    Returns:
        str: Valid access token.

    Raises:
        ValueError: If required env vars are missing.
        requests.HTTPError: If the token request fails.
    """
    client_id = os.getenv("STRAVA_CLIENT_ID")
    client_secret = os.getenv("STRAVA_CLIENT_SECRET")
    refresh_token = os.getenv("STRAVA_REFRESH_TOKEN")

    if not all([client_id, client_secret, refresh_token]):
        raise ValueError("Missing Strava credentials in .env (CLIENT_ID, CLIENT_SECRET, REFRESH_TOKEN)")

    response = requests.post(TOKEN_URL, data={
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    })
    response.raise_for_status()

    data = response.json()
    # Optionally persist updated refresh token if Strava rotates it
    new_refresh = data.get("refresh_token")
    if new_refresh and new_refresh != refresh_token:
        # TODO: persist updated refresh token to .env or secure store
        pass

    return data["access_token"]
