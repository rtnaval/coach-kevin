"""
Tests for db.database — uses a temporary SQLite file via the tmp_db fixture.
"""

from datetime import date, timedelta


def test_init_db_creates_tables(tmp_db):
    import sqlite3

    conn = sqlite3.connect(tmp_db)
    tables = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    conn.close()

    expected = {
        "activities",
        "weekly_plans",
        "planned_workouts",
        "maintenance_components",
        "bike_profiles",
        "user_settings",
        "goals",
        "event_plans",
        "event_plan_weeks",
        "gym_sessions",
    }
    assert expected.issubset(tables)


def test_init_db_creates_indexes(tmp_db):
    import sqlite3

    conn = sqlite3.connect(tmp_db)
    indexes = {
        row[0]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='index'"
        ).fetchall()
    }
    conn.close()

    assert "idx_activities_date" in indexes
    assert "idx_planned_workouts_date" in indexes
    assert "idx_gym_sessions_date" in indexes


def test_upsert_activities_stores_records(tmp_db, sample_activities):
    from db.database import upsert_activities

    upsert_activities(sample_activities[:3])

    import sqlite3

    conn = sqlite3.connect(tmp_db)
    count = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
    conn.close()
    assert count == 3


def test_upsert_activities_normalizes_date(tmp_db):
    """Dates with full ISO timestamp should be truncated to YYYY-MM-DD."""
    from db.database import upsert_activities
    import sqlite3

    activities = [
        {
            "id": 999,
            "name": "Test",
            "sport_type": "Ride",
            "date": "2026-04-10T07:30:00Z",
            "distance_km": 50,
            "moving_time_min": 90,
            "elevation_m": 200,
            "avg_hr": 140,
            "max_hr": 160,
            "relative_effort": 70,
        }
    ]
    upsert_activities(activities)

    conn = sqlite3.connect(tmp_db)
    row = conn.execute("SELECT date FROM activities WHERE id = 999").fetchone()
    conn.close()

    assert row[0] == "2026-04-10"


def test_upsert_activities_replaces_on_conflict(tmp_db):
    """Re-inserting the same activity ID should update, not duplicate."""
    from db.database import upsert_activities
    import sqlite3

    act = {
        "id": 42,
        "name": "Original",
        "sport_type": "Ride",
        "date": "2026-04-10",
        "distance_km": 30,
        "moving_time_min": 60,
        "elevation_m": 100,
        "avg_hr": 135,
        "max_hr": 155,
        "relative_effort": 50,
    }
    upsert_activities([act])
    act["name"] = "Updated"
    upsert_activities([act])

    conn = sqlite3.connect(tmp_db)
    rows = conn.execute("SELECT name FROM activities WHERE id = 42").fetchall()
    conn.close()

    assert len(rows) == 1
    assert rows[0][0] == "Updated"


def test_save_and_retrieve_goal(tmp_db):
    from db.database import get_goals, set_goal

    set_goal("weekly_distance_km", "150", "Target for base phase")
    goals = get_goals()
    assert any(g["name"] == "weekly_distance_km" and g["value"] == "150" for g in goals)


def test_delete_goal_soft_deletes(tmp_db):
    from db.database import set_goal, get_goals, delete_goal
    import sqlite3

    set_goal("temp_goal", "42")
    delete_goal("temp_goal")

    # Should not appear in active goals
    goals = get_goals()
    assert not any(g["name"] == "temp_goal" for g in goals)

    # But the row should still exist with deleted_at set
    conn = sqlite3.connect(tmp_db)
    row = conn.execute(
        "SELECT deleted_at FROM goals WHERE name = 'temp_goal'"
    ).fetchone()
    conn.close()
    assert row is not None
    assert row[0] is not None


def test_check_compliance_no_data(tmp_db):
    from db.database import check_compliance

    today = date.today()
    result = check_compliance(
        start_date=str(today - timedelta(days=7)),
        end_date=str(today - timedelta(days=1)),
    )

    assert result["planned"] == []
    assert result["completed"] == []
    assert result["missed"] == []
    assert result["compliance_pct"] == 0


def test_check_compliance_defaults_to_last_7_days(tmp_db):
    from db.database import check_compliance

    result = check_compliance()
    assert "period" in result
    assert "compliance_pct" in result


def test_save_and_get_weekly_plan(tmp_db):
    from db.database import save_weekly_plan, get_last_plan
    import json

    workouts = [
        {
            "title": "Zone 2 Ride",
            "date": "2026-04-14",
            "start_time": "18:00",
            "duration_minutes": 90,
        }
    ]
    save_weekly_plan("2026-04-14", json.dumps(workouts))

    plan = get_last_plan()
    assert plan is not None
    assert plan["week_start"] == "2026-04-14"
    assert len(plan["workouts"]) == 1


def test_user_settings_roundtrip(tmp_db):
    from db.database import get_setting, set_setting

    assert get_setting("nonexistent_key") is None
    assert get_setting("nonexistent_key", "fallback") == "fallback"

    set_setting("my_key", "my_value")
    assert get_setting("my_key") == "my_value"

    # Update existing key
    set_setting("my_key", "updated")
    assert get_setting("my_key") == "updated"


def test_create_and_get_event_plan(tmp_db):
    from db.database import create_event_plan, get_event_plans, get_event_plan

    weeks = [
        {
            "week_number": 1,
            "week_start": "2026-04-14",
            "phase": "base",
            "focus": "Aerobic base",
        },
        {
            "week_number": 2,
            "week_start": "2026-04-21",
            "phase": "base",
            "focus": "Build volume",
        },
        {
            "week_number": 3,
            "week_start": "2026-04-28",
            "phase": "build",
            "focus": "Add tempo",
        },
    ]
    plan_id = create_event_plan(
        name="Test Race",
        event_date="2026-05-05",
        start_date="2026-04-14",
        weeks=weeks,
    )
    assert isinstance(plan_id, int)

    plans = get_event_plans()
    assert any(p["id"] == plan_id for p in plans)

    full = get_event_plan(plan_id)
    assert full["name"] == "Test Race"
    assert len(full["weeks"]) == 3


def test_upsert_gym_sessions_stores_records(tmp_db):
    from db.database import upsert_gym_sessions
    import sqlite3

    sessions = [
        {
            "id": 1001,
            "date": "2026-06-10",
            "sport_type": "WeightTraining",
            "name": "Push day",
            "duration_min": 55.0,
            "private_note": "Bench 3x5 @ 185; OHP 3x8 @ 95",
            "description": None,
        },
        {
            "id": 1002,
            "date": "2026-06-11",
            "sport_type": "RockClimbing",
            "name": "Gym climb",
            "duration_min": 90.0,
            "private_note": "Topped V4, projected V5",
            "description": None,
        },
    ]
    upsert_gym_sessions(sessions)

    conn = sqlite3.connect(tmp_db)
    rows = conn.execute(
        "SELECT id, private_note FROM gym_sessions ORDER BY id"
    ).fetchall()
    conn.close()
    assert len(rows) == 2
    assert rows[0][1].startswith("Bench")


def test_upsert_gym_sessions_replaces_on_conflict(tmp_db):
    """Re-syncing an edited note should overwrite, not duplicate."""
    from db.database import upsert_gym_sessions
    import sqlite3

    session = {
        "id": 2001,
        "date": "2026-06-10",
        "sport_type": "WeightTraining",
        "name": "Pull day",
        "duration_min": 60.0,
        "private_note": "Original note",
        "description": None,
    }
    upsert_gym_sessions([session])
    session["private_note"] = "Edited after the fact"
    upsert_gym_sessions([session])

    conn = sqlite3.connect(tmp_db)
    rows = conn.execute(
        "SELECT private_note FROM gym_sessions WHERE id = 2001"
    ).fetchall()
    conn.close()
    assert len(rows) == 1
    assert rows[0][0] == "Edited after the fact"


def test_upsert_gym_sessions_empty_list_is_noop(tmp_db):
    """Empty list (no gym activities in sync) must not error."""
    from db.database import upsert_gym_sessions

    upsert_gym_sessions([])  # should not raise


def test_get_gym_sessions_filters_by_date(tmp_db):
    from db.database import upsert_gym_sessions, get_gym_sessions

    upsert_gym_sessions(
        [
            {
                "id": i,
                "date": d,
                "sport_type": "WeightTraining",
                "name": f"Session {i}",
                "duration_min": 45.0,
                "private_note": f"Note {i}",
                "description": None,
            }
            for i, d in enumerate(
                ["2026-05-01", "2026-06-01", "2026-06-15", "2026-07-01"], start=1
            )
        ]
    )

    result = get_gym_sessions("2026-06-01", "2026-06-30")
    assert {r["id"] for r in result} == {2, 3}
    # Newest first
    assert result[0]["date"] == "2026-06-15"


def test_delete_event_plan_soft_deletes(tmp_db):
    from db.database import create_event_plan, get_event_plans, delete_event_plan

    plan_id = create_event_plan(
        name="Cancelled Race",
        event_date="2026-06-01",
        start_date="2026-05-01",
        weeks=[{"week_number": 1, "week_start": "2026-05-01", "phase": "base"}],
    )
    delete_event_plan(plan_id)

    plans = get_event_plans()  # default: exclude deleted
    assert not any(p["id"] == plan_id for p in plans)
