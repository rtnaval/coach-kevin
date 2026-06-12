"""
Tests for agent.tools — verifies dispatch table and handler behavior.
"""

import json
from unittest.mock import patch


def test_dispatch_table_covers_all_specs():
    """Every tool in TOOL_SPECS must have a handler in _TOOL_HANDLERS."""
    from agent.tools import TOOL_SPECS, _TOOL_HANDLERS

    spec_names = {spec["name"] for spec in TOOL_SPECS}
    handler_names = set(_TOOL_HANDLERS.keys())
    missing = spec_names - handler_names
    assert not missing, f"No handler for tools: {missing}"


def test_unknown_tool_returns_error_json():
    from agent.tools import handle_tool_call

    result = json.loads(handle_tool_call("does_not_exist", {}))
    assert "error" in result
    assert "does_not_exist" in result["error"]


def test_handle_get_goals_returns_list(tmp_db):
    from agent.tools import handle_tool_call
    from db.database import set_goal

    set_goal("weekly_distance_km", "150")
    result = json.loads(handle_tool_call("get_goals", {}))
    assert "goals" in result
    assert any(g["name"] == "weekly_distance_km" for g in result["goals"])


def test_handle_set_goal_persists(tmp_db):
    from agent.tools import handle_tool_call
    from db.database import get_goals

    handle_tool_call("set_goal", {"name": "event_date", "value": "2026-09-01"})
    goals = get_goals()
    assert any(g["name"] == "event_date" and g["value"] == "2026-09-01" for g in goals)


def test_handle_delete_goal(tmp_db):
    from agent.tools import handle_tool_call
    from db.database import set_goal, get_goals

    set_goal("to_delete", "yes")
    handle_tool_call("delete_goal", {"name": "to_delete"})
    goals = get_goals()
    assert not any(g["name"] == "to_delete" for g in goals)


def test_handle_get_last_plan_no_data(tmp_db):
    from agent.tools import handle_tool_call

    result = json.loads(handle_tool_call("get_last_plan", {}))
    assert result["plan"] is None


def test_handle_get_recent_gym_sessions_uses_lookback(tmp_db):
    """Default lookback is 30 days; older sessions must be excluded."""
    from datetime import date, timedelta
    from agent.tools import handle_tool_call
    from db.database import upsert_gym_sessions

    today = date.today()
    upsert_gym_sessions(
        [
            {
                "id": 1,
                "date": str(today - timedelta(days=5)),
                "sport_type": "WeightTraining",
                "name": "Recent push",
                "duration_min": 50.0,
                "private_note": "Bench 3x5 @ 185",
                "description": None,
            },
            {
                "id": 2,
                "date": str(today - timedelta(days=90)),
                "sport_type": "WeightTraining",
                "name": "Old session",
                "duration_min": 45.0,
                "private_note": "Out of window",
                "description": None,
            },
        ]
    )

    result = json.loads(handle_tool_call("get_recent_gym_sessions", {}))
    assert result["period"]["lookback_days"] == 30
    assert result["count"] == 1
    assert result["sessions"][0]["id"] == 1


def test_handle_get_recent_gym_sessions_respects_custom_window(tmp_db):
    from datetime import date, timedelta
    from agent.tools import handle_tool_call
    from db.database import upsert_gym_sessions

    today = date.today()
    upsert_gym_sessions(
        [
            {
                "id": 7,
                "date": str(today - timedelta(days=90)),
                "sport_type": "RockClimbing",
                "name": "Old climb",
                "duration_min": 90.0,
                "private_note": "Topped V4",
                "description": None,
            }
        ]
    )

    result = json.loads(
        handle_tool_call("get_recent_gym_sessions", {"lookback_days": 120})
    )
    assert result["period"]["lookback_days"] == 120
    assert result["count"] == 1


def test_handle_get_recent_gym_sessions_clamps_lookback(tmp_db):
    """Out-of-range lookback_days should be clamped to [1, 365]."""
    from agent.tools import handle_tool_call

    over = json.loads(
        handle_tool_call("get_recent_gym_sessions", {"lookback_days": 99999})
    )
    assert over["period"]["lookback_days"] == 365

    under = json.loads(
        handle_tool_call("get_recent_gym_sessions", {"lookback_days": 0})
    )
    assert under["period"]["lookback_days"] == 1


def test_handle_check_compliance_returns_structure(tmp_db):
    from agent.tools import handle_tool_call

    result = json.loads(handle_tool_call("check_compliance", {}))
    for key in ("period", "planned", "completed", "missed", "compliance_pct"):
        assert key in result


@patch("agent.tools.get_forecast")
@patch("agent.tools.summarize_ride_days")
def test_handle_get_weather_forecast(mock_summary, mock_forecast):
    mock_forecast.return_value = [{"date": "2026-04-14", "ride_rating": "Good"}]
    mock_summary.return_value = "2026-04-14  Good"

    from agent.tools import handle_tool_call

    result = json.loads(handle_tool_call("get_weather_forecast", {"days": 1}))

    assert "forecast" in result
    assert "summary" in result
    mock_forecast.assert_called_once_with(days=1)


@patch("agent.tools.get_free_windows")
def test_handle_get_calendar_availability(mock_windows):
    mock_windows.return_value = [{"date": "2026-04-14", "hours": 2.0}]

    from agent.tools import handle_tool_call

    result = json.loads(
        handle_tool_call("get_calendar_availability", {"days_ahead": 7})
    )

    assert "free_windows" in result
    mock_windows.assert_called_once_with(days_ahead=7, min_duration_hours=1.0)


def test_handle_create_and_get_event_plans(tmp_db):
    from agent.tools import handle_tool_call

    handle_tool_call(
        "create_event_plan",
        {
            "name": "Gran Fondo",
            "event_date": "2026-09-01",
            "start_date": "2026-06-01",
            "weeks": [
                {
                    "week_number": 1,
                    "week_start": "2026-06-01",
                    "phase": "base",
                    "focus": "Aerobic",
                },
            ],
        },
    )

    result = json.loads(handle_tool_call("get_event_plans", {}))
    assert any(p["name"] == "Gran Fondo" for p in result["event_plans"])


def test_handle_delete_event_plan(tmp_db):
    from agent.tools import handle_tool_call

    create_result = json.loads(
        handle_tool_call(
            "create_event_plan",
            {
                "name": "Cancelled Event",
                "event_date": "2026-10-01",
                "start_date": "2026-08-01",
                "weeks": [
                    {"week_number": 1, "week_start": "2026-08-01", "phase": "base"}
                ],
            },
        )
    )
    plan_id = create_result["plan_id"]

    handle_tool_call("delete_event_plan", {"plan_id": plan_id})

    plans = json.loads(handle_tool_call("get_event_plans", {}))["event_plans"]
    assert not any(p["id"] == plan_id for p in plans)
