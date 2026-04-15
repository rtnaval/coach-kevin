# Coach Kevin

A personal cycling and fitness training agent powered by Claude AI, Strava, and Google Calendar.

Coach Kevin analyzes your recent rides, checks your calendar for free windows, reads the weekly weather forecast, and generates a personalized training plan — then pushes it directly to your Google Calendar.

## Features

- **AI coaching** via Claude (tool use, multi-turn conversation)
- **Strava integration** — recent activities, HR zones, training load, gear maintenance
- **Google Calendar** — reads availability, writes workout events to a dedicated Training calendar
- **Weather-aware planning** via Open-Meteo (no API key required)
- **Goal tracking** — persists training goals across sessions in SQLite
- **Event plans** — multi-week phase plans (base → build → peak → taper) for races and gran fondos
- **Compliance tracking** — compares planned workouts against actual Strava activities
- **Bike maintenance** — tracks component service intervals per bike

## Quick Start

### 1. Clone and install

```bash
git clone https://github.com/rtnaval/coach-kevin.git
cd coach-kevin
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure credentials

```bash
cp .env.example .env
```

Edit `.env` with your values:

| Variable | Where to get it |
|----------|----------------|
| `STRAVA_CLIENT_ID` | [Strava API Settings](https://www.strava.com/settings/api) |
| `STRAVA_CLIENT_SECRET` | Same page |
| `STRAVA_REFRESH_TOKEN` | OAuth2 exchange (see below) |
| `ANTHROPIC_API_KEY` | [Anthropic Console](https://console.anthropic.com/) |
| `GOOGLE_CREDENTIALS_PATH` | Download from [Google Cloud Console](https://console.cloud.google.com/) |
| `WEATHER_LAT` / `WEATHER_LON` | Your home coordinates |
| `ZIP_CODE` | Your 5-digit US ZIP code |

**Strava token setup**: Use the [Strava OAuth Playground](https://developers.strava.com/playground/) or a tool like `strava-oauth` to obtain a refresh token with `activity:read_all` scope.

**Google Calendar setup**: In Google Cloud Console, create an OAuth 2.0 Desktop credential, download `credentials.json`, and place it at the path specified in `GOOGLE_CREDENTIALS_PATH`. On first run, a browser window will open for OAuth consent.

### 3. Run

```bash
python main.py
# or directly:
streamlit run ui/app.py
```

Open [http://localhost:8501](http://localhost:8501) in your browser.

## Architecture

```
coach-kevin/
├── agent/          # Claude agent loop and tool definitions
│   ├── core.py     # run_agent() — agentic loop with tool use
│   ├── prompts.py  # System prompt builder
│   └── tools.py    # 14 tool specs + handlers
├── strava/         # Strava API integration
│   ├── auth.py     # OAuth2 token management
│   ├── activities.py
│   ├── fitness.py  # HR zones, athlete stats, training load
│   ├── gear.py     # Bike gear and maintenance defaults
│   └── _session.py # Shared HTTP session with retry logic
├── calendar_api/   # Google Calendar integration
│   ├── auth.py     # OAuth2 credentials
│   ├── reader.py   # Free window detection
│   └── writer.py   # Workout event creation
├── db/             # SQLite persistence
│   └── database.py # Tables: activities, plans, goals, maintenance, settings
├── weather/        # Weather forecasts via Open-Meteo
│   └── forecast.py
├── ui/             # Streamlit UI
│   ├── app.py      # Main chat interface
│   ├── gear_panel.py
│   └── metrics_carousel.py
├── config.py       # Centralized env loading and constants
└── main.py         # Entry point
```

## Configuration

All settings are controlled via `.env`. Key optional settings:

```env
# Timezone for calendar events (default: America/Los_Angeles)
TIMEZONE=America/New_York

# Logging verbosity (default: INFO)
LOG_LEVEL=DEBUG
```

## Development

```bash
pip install -r requirements-dev.txt

# Run tests
pytest

# With coverage
pytest --cov=. --cov-report=html

# Format
black .

# Lint
flake8 .

# Type check
mypy agent/ strava/ calendar_api/ db/ weather/
```

## Known Limitations

- **Single-user only** — designed for one athlete; no multi-user support
- **Strava Premium required** for HR zones and Relative Effort
- **CTL/ATL/TSB approximated** from Relative Effort scores — not Strava's actual Fitness & Freshness chart (not available via API)
- **Timezone defaults** to `America/Los_Angeles` unless `TIMEZONE` is set in `.env`
- **Google Calendar first run** requires a browser for OAuth consent — not suitable for headless servers without modification

## Data and Privacy

The following files contain sensitive data and are excluded from version control (`.gitignore`):

- `.env` — API credentials
- `credentials.json` / `token.json` — Google OAuth
- `data/strava_token.json` — persisted Strava refresh token
- `data/training.db` — SQLite database with activity and health data
