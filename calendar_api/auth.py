"""
Google Calendar OAuth2 authentication.
Uses credentials.json (downloaded from Google Cloud Console) and saves
a reusable token to token.json after first interactive auth.
"""

import logging
import os

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

import config

logger = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar"]


def get_credentials() -> Credentials:
    """
    Return valid Google Calendar credentials.
    - On first run: opens browser for OAuth consent, saves token.json.
    - On subsequent runs: loads and refreshes token.json automatically.

    Returns:
        google.oauth2.credentials.Credentials

    Raises:
        FileNotFoundError: If credentials.json is not found at GOOGLE_CREDENTIALS_PATH.
    """
    credentials_path = config.GOOGLE_CREDENTIALS_PATH
    token_path = config.GOOGLE_TOKEN_PATH

    creds = None

    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            logger.info("Refreshing expired Google Calendar token")
            creds.refresh(Request())
        else:
            if not os.path.exists(credentials_path):
                raise FileNotFoundError(
                    f"Google credentials not found at '{credentials_path}'. "
                    "Download OAuth2 credentials from Google Cloud Console and set "
                    "GOOGLE_CREDENTIALS_PATH in .env"
                )
            flow = InstalledAppFlow.from_client_secrets_file(credentials_path, SCOPES)
            creds = flow.run_local_server(port=0)

        with open(token_path, "w") as f:
            f.write(creds.to_json())

    return creds
