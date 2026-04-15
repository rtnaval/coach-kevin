"""
Shared requests Session for Strava API calls.

Configures automatic retry with exponential backoff for transient errors
(connection issues, 5xx server errors, 429 rate-limit responses).
"""

import logging

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

logger = logging.getLogger(__name__)

_RETRY_STRATEGY = Retry(
    total=4,
    backoff_factor=2,           # waits: 2s, 4s, 8s, 16s
    status_forcelist=[429, 500, 502, 503, 504],
    allowed_methods=["GET", "POST"],
    raise_on_status=False,      # let caller call response.raise_for_status()
)

_HEADERS = {"User-Agent": "CoachKevin/1.0 (training-scheduler)"}


def get_session() -> requests.Session:
    """Return a requests Session pre-configured with retry logic."""
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=_RETRY_STRATEGY)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update(_HEADERS)
    return session
