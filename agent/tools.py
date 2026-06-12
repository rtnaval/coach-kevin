"""
Tool definitions and handlers for the training agent.
Each tool is defined as an Anthropic tool spec + a corresponding handler function.
"""

import json
import logging

import config  # noqa: F401 — ensures .env loaded and logging configured
from calendar_api.reader import get_free_windows
from calendar_api.writer import push_weekly_plan
from db.database import (
    check_compliance,
    create_event_plan,
    delete_event_plan,
    delete_goal,
    get_event_plan,
    get_event_plans,
    get_goals,
    get_gym_sessions,
    get_last_plan,
    get_maintenance_summary,
    save_planned_workouts,
    save_weekly_plan,
    set_goal,
    upsert_activities,
    upsert_gym_sessions,
)
from strava.activities import get_gym_session_details, get_recent_activities
from strava.fitness import estimate_training_load, get_athlete_stats, get_hr_zones
from strava.gear import get_athlete_bikes
from weather.forecast import get_forecast, summarize_ride_days

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tool specs (passed to Claude API)
# ---------------------------------------------------------------------------

TOOL_SPECS = [
    {
        "name": "get_strava_summary",
        "description": (
            "Fetch the athlete's recent Strava activities, HR zones, athlete stats, "
            "and estimated training load. Use this before generating any plan."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "num_activities": {
                    "type": "integer",
                    "description": "Number of recent activities to fetch (default 20).",
                    "default": 20,
                }
            },
            "required": [],
        },
    },
    {
        "name": "get_calendar_availability",
        "description": (
            "Fetch free time windows from the athlete's Google Calendar for the next N days. "
            "Use this to understand when training sessions can be scheduled."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "days_ahead": {
                    "type": "integer",
                    "description": "How many days ahead to check (default 7).",
                    "default": 7,
                },
                "min_duration_hours": {
                    "type": "number",
                    "description": "Minimum free block size in hours to return (default 1.0).",
                    "default": 1.0,
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_weather_forecast",
        "description": (
            "Fetch a 7-day weather forecast for the athlete's location. "
            "Use this when planning the week to identify good vs bad riding days."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "days": {
                    "type": "integer",
                    "description": "Number of days to forecast (default 7).",
                    "default": 7,
                }
            },
            "required": [],
        },
    },
    {
        "name": "push_to_calendar",
        "description": (
            "Push a list of workout events to the athlete's Training calendar in Google Calendar. "
            "Also saves the plan locally for compliance tracking."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "workouts": {
                    "type": "array",
                    "description": "List of workout events to create.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string", "description": "Event title."},
                            "description": {
                                "type": "string",
                                "description": "Workout detail and HR targets.",
                            },
                            "date": {
                                "type": "string",
                                "description": "Date in YYYY-MM-DD format.",
                            },
                            "start_time": {
                                "type": "string",
                                "description": "Start time in HH:MM (24hr) format.",
                            },
                            "duration_minutes": {
                                "type": "integer",
                                "description": "Duration in minutes.",
                            },
                        },
                        "required": [
                            "title",
                            "description",
                            "date",
                            "start_time",
                            "duration_minutes",
                        ],
                    },
                }
            },
            "required": ["workouts"],
        },
    },
    {
        "name": "check_compliance",
        "description": (
            "Check how well the athlete followed last week's training plan by comparing "
            "planned workouts against actual Strava activities. Use this when the athlete "
            "asks how they did, whether they stuck to the plan, or before planning a new week."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "start_date": {
                    "type": "string",
                    "description": "Start date in YYYY-MM-DD format (default: 7 days ago).",
                },
                "end_date": {
                    "type": "string",
                    "description": "End date in YYYY-MM-DD format (default: yesterday).",
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_last_plan",
        "description": (
            "Retrieve the most recently pushed training plan and its compliance summary. "
            "Call this at the start of a new planning session to understand what was "
            "recommended last time and how well the athlete followed it."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "set_goal",
        "description": (
            "Save or update a training goal so it persists across sessions. "
            "Use this whenever the athlete states a goal, target, or objective — "
            "e.g. weekly distance, event date, training phase, annual mileage. "
            "Call get_goals at the start of planning sessions to recall them."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Short identifier for the goal, e.g. 'weekly_distance_km', 'event_date', 'training_phase'.",
                },
                "value": {
                    "type": "string",
                    "description": "The goal value as a string, e.g. '150', '2026-06-15', 'base building'.",
                },
                "notes": {
                    "type": "string",
                    "description": "Optional context, e.g. 'gravel race, 80km route'.",
                },
            },
            "required": ["name", "value"],
        },
    },
    {
        "name": "get_goals",
        "description": (
            "Retrieve all saved training goals. Call this at the start of any planning "
            "session or when the athlete asks about their goals."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
    {
        "name": "delete_goal",
        "description": "Remove a saved goal by name when the athlete says a goal is no longer relevant.",
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "The goal name to delete.",
                },
            },
            "required": ["name"],
        },
    },
    {
        "name": "create_event_plan",
        "description": (
            "Create a multi-week event training plan. Call this when the athlete names a target "
            "event — a race, gran fondo, bikepacking trip, or any date-anchored goal. "
            "Generate the full week skeleton (week_number, week_start, phase, focus) "
            "from start_date to event_date, then save it. Phases are typically: "
            "base → build → peak → taper. Week count is derived from the dates — no cap."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Plan name, e.g. 'Levi GranFondo 2026'.",
                },
                "event_date": {
                    "type": "string",
                    "description": "Event date in YYYY-MM-DD format.",
                },
                "start_date": {
                    "type": "string",
                    "description": "First Monday of training in YYYY-MM-DD format.",
                },
                "notes": {
                    "type": "string",
                    "description": "Optional context about the event.",
                },
                "weeks": {
                    "type": "array",
                    "description": "One entry per week from start to event.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "week_number": {
                                "type": "integer",
                                "description": "1-indexed week number.",
                            },
                            "week_start": {
                                "type": "string",
                                "description": "Monday date for this week YYYY-MM-DD.",
                            },
                            "phase": {
                                "type": "string",
                                "description": "base, build, peak, or taper.",
                            },
                            "focus": {
                                "type": "string",
                                "description": "One-line training focus for the week.",
                            },
                        },
                        "required": ["week_number", "week_start", "phase"],
                    },
                },
            },
            "required": ["name", "event_date", "start_date", "weeks"],
        },
    },
    {
        "name": "get_event_plans",
        "description": (
            "Retrieve all active event training plans. Use this at the start of any "
            "planning session to see upcoming events and where the athlete is in each plan."
        ),
        "input_schema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_event_plan",
        "description": (
            "Retrieve a single event plan with its full week-by-week breakdown. "
            "Use this when generating the current week's workout — it tells you "
            "the phase and focus for this specific week."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "plan_id": {
                    "type": "integer",
                    "description": "The event plan ID from get_event_plans.",
                },
            },
            "required": ["plan_id"],
        },
    },
    {
        "name": "delete_event_plan",
        "description": "Soft-delete an event plan when the athlete cancels or completes the event.",
        "input_schema": {
            "type": "object",
            "properties": {
                "plan_id": {
                    "type": "integer",
                    "description": "The event plan ID to delete.",
                },
            },
            "required": ["plan_id"],
        },
    },
    {
        "name": "get_recent_gym_sessions",
        "description": (
            "Fetch recent gym and climbing sessions (WeightTraining, RockClimbing) "
            "from the local cache, including the athlete's private notes from Strava. "
            "Use this when planning to know what was actually trained in the gym — "
            "lifts, sets/reps, climbs projected, soreness, etc. Defaults to the last "
            "30 days; widen lookback_days only when the athlete asks about older work."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "lookback_days": {
                    "type": "integer",
                    "description": "How many days back to scan (default 30, max 365).",
                    "default": 30,
                },
            },
            "required": [],
        },
    },
    {
        "name": "get_maintenance_status",
        "description": (
            "Fetch maintenance status for all the athlete's bikes. "
            "Returns which components are overdue or coming due soon. "
            "Use this proactively when planning rides — if a chain or fork service is overdue "
            "on the bike the athlete plans to use, flag it before they head out."
        ),
        "input_schema": {
            "type": "object",
            "properties": {},
            "required": [],
        },
    },
]


# ---------------------------------------------------------------------------
# Tool handlers
# ---------------------------------------------------------------------------

_TOOL_HANDLERS: dict = {}  # populated after handler definitions below


def handle_tool_call(tool_name: str, tool_input: dict) -> str:
    """
    Dispatch a tool call from the agent and return the result as a JSON string.
    """
    handler = _TOOL_HANDLERS.get(tool_name)
    if handler is None:
        logger.error("Unknown tool requested: %s", tool_name)
        return json.dumps({"error": f"Unknown tool: {tool_name}"})
    logger.debug("Dispatching tool: %s", tool_name)
    return handler(tool_input)


def _handle_get_strava_summary(inputs: dict) -> str:
    n = inputs.get("num_activities", 20)
    activities = get_recent_activities(n)

    # Cache activities to SQLite for compliance checking
    upsert_activities(activities)
    upsert_gym_sessions(get_gym_session_details(activities))

    hr_zones = get_hr_zones()
    stats = get_athlete_stats()
    load = estimate_training_load(activities)

    return json.dumps(
        {
            "recent_activities": activities,
            "hr_zones": hr_zones,
            "athlete_stats": stats,
            "training_load": load,
        },
        default=str,
    )


def _handle_get_calendar_availability(inputs: dict) -> str:
    days = inputs.get("days_ahead", 7)
    min_hrs = inputs.get("min_duration_hours", 1.0)
    windows = get_free_windows(days_ahead=days, min_duration_hours=min_hrs)
    return json.dumps({"free_windows": windows}, default=str)


def _handle_get_weather_forecast(inputs: dict) -> str:
    days = inputs.get("days", 7)
    forecast = get_forecast(days=days)
    summary = summarize_ride_days(forecast)
    return json.dumps({"forecast": forecast, "summary": summary}, default=str)


def _handle_push_to_calendar(inputs: dict) -> str:
    workouts = inputs.get("workouts", [])
    created = push_weekly_plan(workouts)

    # Save individual workouts for compliance tracking
    save_planned_workouts(workouts, created)

    # Save full plan to weekly_plans for session continuity
    if workouts:
        week_start = min(w["date"] for w in workouts)
        save_weekly_plan(week_start, json.dumps(workouts))

    return json.dumps(
        {
            "created_count": len(created),
            "events": [
                {
                    "id": e.get("id"),
                    "summary": e.get("summary"),
                    "start": e.get("start"),
                }
                for e in created
            ],
        }
    )


def _handle_check_compliance(inputs: dict) -> str:
    start = inputs.get("start_date")
    end = inputs.get("end_date")
    # Always refresh the local activity cache before checking compliance so we
    # don't report missed workouts that were completed but not yet synced.
    activities = get_recent_activities(30)
    upsert_activities(activities)
    upsert_gym_sessions(get_gym_session_details(activities))
    result = check_compliance(start_date=start, end_date=end)
    return json.dumps(result, default=str)


def _handle_get_last_plan(_inputs: dict) -> str:
    activities = get_recent_activities(30)
    upsert_activities(activities)
    upsert_gym_sessions(get_gym_session_details(activities))
    plan = get_last_plan()
    if not plan:
        return json.dumps({"plan": None, "message": "No saved plan found."})
    return json.dumps(plan, default=str)


def _handle_set_goal(inputs: dict) -> str:
    set_goal(inputs["name"], inputs["value"], inputs.get("notes"))
    return json.dumps({"saved": True, "name": inputs["name"], "value": inputs["value"]})


def _handle_get_goals(_inputs: dict) -> str:
    goals = get_goals()
    return json.dumps({"goals": goals}, default=str)


def _handle_delete_goal(inputs: dict) -> str:
    delete_goal(inputs["name"])
    return json.dumps({"deleted": inputs["name"]})


def _handle_create_event_plan(inputs: dict) -> str:
    plan_id = create_event_plan(
        name=inputs["name"],
        event_date=inputs["event_date"],
        start_date=inputs["start_date"],
        weeks=inputs["weeks"],
        notes=inputs.get("notes"),
    )
    return json.dumps(
        {"created": True, "plan_id": plan_id, "total_weeks": len(inputs["weeks"])}
    )


def _handle_get_event_plans(_inputs: dict) -> str:
    plans = get_event_plans()
    return json.dumps({"event_plans": plans}, default=str)


def _handle_get_event_plan(inputs: dict) -> str:
    plan = get_event_plan(inputs["plan_id"])
    if not plan:
        return json.dumps({"error": f"No event plan with id {inputs['plan_id']}"})
    return json.dumps(plan, default=str)


def _handle_delete_event_plan(inputs: dict) -> str:
    delete_event_plan(inputs["plan_id"])
    return json.dumps({"deleted": True, "plan_id": inputs["plan_id"]})


def _handle_get_maintenance_status(_inputs: dict) -> str:
    bikes = get_athlete_bikes()
    summary = get_maintenance_summary(bikes)
    return json.dumps({"bikes": summary}, default=str)


def _handle_get_recent_gym_sessions(inputs: dict) -> str:
    # Clamp lookback to [1, 365] so a stray large value can't scan the whole table.
    from datetime import date, timedelta

    raw = inputs.get("lookback_days", 30)
    if raw is None:
        raw = 30
    lookback = max(1, min(int(raw), 365))
    today = date.today()
    start = str(today - timedelta(days=lookback))
    end = str(today)
    sessions = get_gym_sessions(start, end)
    return json.dumps(
        {
            "period": {"start": start, "end": end, "lookback_days": lookback},
            "count": len(sessions),
            "sessions": sessions,
        },
        default=str,
    )


# ---------------------------------------------------------------------------
# Dispatch table  (populated here so all handler functions are already defined)
# ---------------------------------------------------------------------------

_TOOL_HANDLERS.update(
    {
        "get_strava_summary": _handle_get_strava_summary,
        "get_calendar_availability": _handle_get_calendar_availability,
        "get_weather_forecast": _handle_get_weather_forecast,
        "push_to_calendar": _handle_push_to_calendar,
        "check_compliance": _handle_check_compliance,
        "get_last_plan": _handle_get_last_plan,
        "set_goal": _handle_set_goal,
        "get_goals": _handle_get_goals,
        "delete_goal": _handle_delete_goal,
        "create_event_plan": _handle_create_event_plan,
        "get_event_plans": _handle_get_event_plans,
        "get_event_plan": _handle_get_event_plan,
        "delete_event_plan": _handle_delete_event_plan,
        "get_maintenance_status": _handle_get_maintenance_status,
        "get_recent_gym_sessions": _handle_get_recent_gym_sessions,
    }
)
