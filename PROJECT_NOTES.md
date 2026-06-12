# Training Scheduler — Project Notes

> Living doc. Updated as build progresses.

---

## Project Overview

A dynamic training agent that pulls from Strava and Google Calendar to generate personalized cycling and strength training plans. Chat-based interface via Streamlit.

**Goal**: Base-building fitness for cycling (road, MTB, gravel) + supplemental climbing/strength training.

---

## Stack

| Layer | Tool |
|---|---|
| Language | Python 3.11+ |
| Agent | Claude API (claude-sonnet-4-6) |
| GUI | Streamlit (browser-based chat) |
| Fitness data | Strava API (OAuth2, Premium) |
| Scheduling | Google Calendar API (OAuth2) |
| Local storage | SQLite (activity cache, plans) |
| Config | `.env` (API keys, never committed) |
| Version control | GitHub |

---

## User Profile

- **Ride types**: Road, mountain bike, gravel
- **Gym access**: Climbing gym (bouldering + top rope autobelays + weights)
- **Weekly availability**: 3–5 days/week
  - Weekdays: max 2 hours
  - Weekends: 3–4 hour ride
- **Training goal**: Base building → open-ended aerobic fitness
- **Metrics**: HR + GPS (no power meter yet); Strava Premium
- **Training philosophy**: ~80% Zone 2, ~20% Zone 3 tempo

---

## Weekly Structure (default template)

```
Mon  — Rest or Climbing (bouldering / top rope + weights)
Tue  — Weekday ride (1–2hr, Zone 2)
Wed  — Climbing or rest
Thu  — Weekday ride (1–2hr, Zone 2 or light tempo)
Fri  — Flex (rest, short spin, or climbing)
Sat  — Long ride (3–4hr, Zone 2 — road/gravel/MTB)
Sun  — Recovery or climbing
```

Agent adjusts dynamically based on Strava load + Google Calendar availability.

---

## Build Phases

### Phase 1 — Scaffold
- [x] Initialize repo structure
- [x] `.env` + `requirements.txt`
- [x] Basic Streamlit shell

### Phase 2 — Strava Integration
- [ ] OAuth2 flow (token + refresh)
- [ ] Pull recent activities
- [ ] Pull Fitness & Freshness (CTL/ATL/TSB)
- [ ] Pull HR zones
- [ ] Pull Relative Effort
- [ ] Cache to SQLite

### Phase 3 — Google Calendar Integration
- [ ] OAuth2 flow
- [ ] Read upcoming events (busy/free)
- [ ] Create dedicated "Training" calendar
- [ ] Write workout events

### Phase 4 — Agent Core
- [ ] Claude API integration
- [ ] System prompt (training philosophy, user profile)
- [ ] Tool: get_strava_summary
- [ ] Tool: get_calendar_availability
- [ ] Tool: generate_weekly_plan
- [ ] Tool: push_workouts_to_calendar
- [ ] Tool: get_workout_detail (specific session)

### Phase 5 — Streamlit UI
- [x] Chat interface (st.chat_message / st.chat_input)
- [x] Sidebar: 7-day weather strip with ride ratings
- [x] Sidebar: zip code override input
- [x] Sidebar: quick action buttons
- [x] Session state management
- [ ] Sidebar: current fitness load display

### Phase 6 — Polish
- [x] Error handling (token expiry, API limits, connection errors)
- [x] Load warnings (overtraining flags — warning >20%, danger >40% above avg)
- [x] Agent infinite loop guard (MAX_TOOL_ROUNDS = 10)
- [x] Friendly error messages in UI for all failure modes
- [ ] Workout history view

---

## Functions Index

> Populated as functions are written.

### `strava/`
| Function | File | Description | Status |
|---|---|---|---|
| `get_oauth_token()` | `strava/auth.py` | OAuth2 flow, saves token | — |
| `refresh_token()` | `strava/auth.py` | Refresh expired access token | — |
| `get_recent_activities()` | `strava/activities.py` | Fetch last N activities | — |
| `get_activity_detail()` | `strava/activities.py` | Fetch DetailedActivity for one activity — includes `private_note`/`description` | — |
| `get_gym_session_details()` | `strava/activities.py` | Filter activities to gym/climb sport_types and enrich via detail endpoint | — |
| `get_fitness_freshness()` | `strava/fitness.py` | CTL, ATL, TSB from premium endpoint | — |
| `get_hr_zones()` | `strava/fitness.py` | HR zones from athlete profile | — |

### `weather/`
| Function | File | Description | Status |
|---|---|---|---|
| `get_forecast()` | `weather/forecast.py` | 7-day daily forecast via Open-Meteo (free, no key) | — |
| `summarize_ride_days()` | `weather/forecast.py` | Compact text summary for agent context | — |
| `_rate_riding_conditions()` | `weather/forecast.py` | Good/Marginal/Bad rating logic | — |

### `calendar/`
| Function | File | Description | Status |
|---|---|---|---|
| `get_oauth_token()` | `calendar/auth.py` | Google OAuth2 flow | — |
| `get_busy_slots()` | `calendar/reader.py` | Read existing events as busy blocks | — |
| `create_training_calendar()` | `calendar/writer.py` | Create dedicated Training calendar | — |
| `push_workout_event()` | `calendar/writer.py` | Write a workout as a calendar event | — |

### `agent/`
| Function | File | Description | Status |
|---|---|---|---|
| `build_system_prompt()` | `agent/prompts.py` | Assembles system prompt with user profile | — |
| `run_agent()` | `agent/core.py` | Main agent loop (Claude API) | — |
| `tool_get_strava_summary()` | `agent/tools.py` | Agent tool: fetch Strava data | — |
| `tool_get_availability()` | `agent/tools.py` | Agent tool: fetch calendar gaps | — |
| `tool_generate_plan()` | `agent/tools.py` | Agent tool: build weekly plan | — |
| `tool_push_to_calendar()` | `agent/tools.py` | Agent tool: write plan to Google Cal | — |

### `ui/`
| Function | File | Description | Status |
|---|---|---|---|
| `render_chat()` | `ui/app.py` | Streamlit chat interface | — |
| `render_sidebar()` | `ui/app.py` | Weekly plan + fitness load sidebar | — |

---

## Build Notes

### [2026-04-13] — Project kickoff
- Scoped project: base-building cycling agent, HR-based, no power meter
- Stack decided: Python + Streamlit + Claude API + Strava + Google Calendar
- Strava Premium available: can pull CTL/ATL/TSB, Relative Effort, HR zones
- Google Calendar: will create a dedicated "Training" calendar
- Workouts: cycling (road/MTB/gravel) + climbing gym (bouldering, top rope, weights)

### [2026-04-13] — Bug fixes (code review)
- **FIXED** `calendar_api/reader.py`: month-overflow crash (`now.replace(day=...)` → `timedelta`)
- **FIXED** `calendar_api/reader.py`: `.seconds` → `.total_seconds()` on timedelta durations
- **FIXED** `calendar_api/reader.py`: free windows now computed in Pacific time (was UTC — off by 7-8 hrs)
- **FIXED** `strava/auth.py`: rotated refresh tokens now persisted to `data/strava_token.json`
- **FIXED** `db/database.py`: activity dates normalized to `YYYY-MM-DD` on insert; compliance query updated to match
- **FIXED** `ui/app.py` + `weather/forecast.py`: zip override now geocodes via Nominatim and passes lat/lon to forecast
- **ADDED** `agent/core.py`: prompt caching on system prompt + tool definitions

### [2026-06-12] — Gym session tracking (private_note ingestion)
- **ADDED** `gym_sessions` table (id = Strava activity ID, date, sport_type, name, duration_min, private_note, description, synced_at) + `idx_gym_sessions_date`
- **ADDED** `strava.activities.get_activity_detail()` — calls `GET /activities/{id}` to fetch fields the list endpoint strips (`private_note`, `description`)
- **ADDED** `strava.activities.get_gym_session_details()` — filters to `GYM_SPORT_TYPES = {"WeightTraining", "RockClimbing"}` and enriches each; individual failures are logged and skipped so one bad ID doesn't abort the sync. Sessions with null/empty `private_note` are also skipped so the gym_sessions table only carries rows that add information beyond what's already in `activities`.
- **ADDED** `db.database.upsert_gym_sessions()` / `get_gym_sessions(start, end)`
- **ADDED** Agent tool `get_recent_gym_sessions(lookback_days=30)` — exposes the table to Claude with a bounded window (clamped to [1, 365]) so it never scans the whole history
- **WIRED** Enrich + upsert into `agent/tools.py` after every `upsert_activities()` call (`_handle_get_strava_summary`, `_handle_check_compliance`, `_handle_get_last_plan`)
- **Scope requirement**: Strava token must have `activity:read` (or `activity:read_all` for private activities). Diagnostic: if `gym_sessions` stays empty after a sync that DID write to `activities` with `sport_type IN ('WeightTraining', 'RockClimbing')`, the scope is too narrow — re-authorize.
- **Rate-limit cost**: 1 extra `GET /activities/{id}` per gym/climb activity per sync. With ~30 recent activities and a typical 2–4 gym sessions/week, well under Strava's 100/15min and 1000/day limits.
- **Tests**: 12 new tests across DB / Strava filter / agent tool — schema, upsert/replace, empty-list noop, date filter, sport-type filter, empty-note skip, per-activity failure resilience, tool default/custom/clamped lookback. All 12 passing.

### [2026-04-13] — Phase 1 complete (scaffold)
- Created full project directory structure
- `requirements.txt`, `.env.example`, `.gitignore` in place
- All packages scaffolded with real function stubs: `strava/`, `calendar_api/`, `agent/`, `ui/`, `db/`
- `main.py` entry point launches Streamlit app
- Note: named `calendar_api/` (not `calendar/`) to avoid shadowing Python's built-in `calendar` module

---

## API Notes

### Strava
- Auth endpoint: `https://www.strava.com/oauth/token`
- Scopes needed: `activity:read_all`, `profile:read_all`
- Premium endpoints: `/athlete/zones`, `/athlete/stats`, fitness data via `/segments/starred` or webhooks
- Rate limits: 100 requests/15min, 1000/day

### Google Calendar
- Scopes needed: `https://www.googleapis.com/auth/calendar`
- Freebusy query useful for availability check
- Calendar list endpoint to find or create "Training" calendar

---

## Athlete HR Zones (from Strava)

| Zone | Min BPM | Max BPM | Purpose |
|---|---|---|---|
| Z1 Recovery | 0 | 122 | Easy spins, warmup, cooldown |
| Z2 Aerobic | 122 | 152 | Base building — target for ~80% of rides |
| Z3 Tempo | 152 | 167 | Use sparingly (~20% max during base phase) |
| Z4 Threshold | 167 | 182 | Avoid during base phase |
| Z5 VO2 Max | 182 | max | Avoid during base phase |

## GUI — Planned Features
- [ ] Weather lookup by zip code (user-configurable in UI, overrides .env value)

## Open Questions / Decisions

- [ ] How to approximate TSS without power (HR-based rTSS or just use Relative Effort)?
- [ ] Workout format in calendar events — plain text description or structured?
- [ ] Store user preferences (ride type preference per day) in SQLite or `.env`?
- [ ] Long-term: add power meter support when user acquires one
