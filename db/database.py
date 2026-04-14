"""
SQLite database setup and helpers for caching activities and plans.
"""

import sqlite3
import os
import json
from contextlib import contextmanager
from datetime import date, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "training.db")


@contextmanager
def get_connection():
    """Context manager for SQLite connections."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """
    Create database tables if they don't exist.
    Call once at app startup.
    """
    with get_connection() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS activities (
                id                INTEGER PRIMARY KEY,
                name              TEXT,
                sport_type        TEXT,
                date              TEXT,
                distance_km       REAL,
                moving_time_min   REAL,
                elevation_m       REAL,
                avg_hr            REAL,
                max_hr            REAL,
                relative_effort   INTEGER,
                synced_at         TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS weekly_plans (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                week_start  TEXT,
                plan_json   TEXT,
                created_at  TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS planned_workouts (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                date                TEXT NOT NULL,
                title               TEXT,
                workout_type        TEXT,
                duration_minutes    INTEGER,
                calendar_event_id   TEXT,
                completed           INTEGER DEFAULT 0,
                created_at          TEXT DEFAULT (datetime('now'))
            );
        """)


def upsert_activities(activities: list[dict]):
    """
    Insert or replace a list of parsed activity dicts into the activities table.

    Args:
        activities: List of dicts from strava.activities.get_recent_activities().
    """
    # FIX: normalize date to YYYY-MM-DD so compliance date queries work correctly.
    # Strava returns start_date_local as a full ISO datetime string; we only need the date.
    rows = []
    for act in activities:
        row = dict(act)
        if row.get("date"):
            row["date"] = row["date"][:10]
        rows.append(row)

    with get_connection() as conn:
        conn.executemany("""
            INSERT OR REPLACE INTO activities
                (id, name, sport_type, date, distance_km, moving_time_min,
                 elevation_m, avg_hr, max_hr, relative_effort)
            VALUES
                (:id, :name, :sport_type, :date, :distance_km, :moving_time_min,
                 :elevation_m, :avg_hr, :max_hr, :relative_effort)
        """, rows)


def save_planned_workouts(workouts: list[dict], calendar_events: list[dict]):
    """
    Save pushed workouts to planned_workouts table for later compliance checking.

    Args:
        workouts: List of workout dicts (title, date, duration_minutes, etc.)
        calendar_events: Corresponding Google Calendar event objects (for event IDs).
    """
    rows = []
    for i, w in enumerate(workouts):
        event_id = calendar_events[i].get("id") if i < len(calendar_events) else None
        workout_type = _infer_workout_type(w.get("title", ""))
        rows.append({
            "date": w["date"],
            "title": w["title"],
            "workout_type": workout_type,
            "duration_minutes": w.get("duration_minutes"),
            "calendar_event_id": event_id,
        })

    with get_connection() as conn:
        conn.executemany("""
            INSERT INTO planned_workouts (date, title, workout_type, duration_minutes, calendar_event_id)
            VALUES (:date, :title, :workout_type, :duration_minutes, :calendar_event_id)
        """, rows)


def get_planned_workouts(start_date: str, end_date: str) -> list[dict]:
    """
    Fetch planned workouts between two dates (inclusive).

    Args:
        start_date: "YYYY-MM-DD"
        end_date:   "YYYY-MM-DD"

    Returns:
        List of planned workout dicts.
    """
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT * FROM planned_workouts
            WHERE date BETWEEN ? AND ?
            ORDER BY date
        """, (start_date, end_date)).fetchall()
    return [dict(r) for r in rows]


def check_compliance(start_date: str = None, end_date: str = None) -> dict:
    """
    Compare planned workouts against actual Strava activities for a date range.
    Defaults to last 7 days if no dates provided.

    Args:
        start_date: "YYYY-MM-DD" (default: 7 days ago)
        end_date:   "YYYY-MM-DD" (default: yesterday)

    Returns:
        Dict with:
            - period: {start, end}
            - planned: list of planned workouts
            - completed: list of matching Strava activities
            - missed: planned workouts with no matching activity
            - unplanned: Strava activities with no matching plan
            - compliance_pct: percentage of planned workouts completed
            - summary: human-readable summary string
    """
    today = date.today()
    if not end_date:
        end_date = str(today - timedelta(days=1))
    if not start_date:
        start_date = str(today - timedelta(days=7))

    planned = get_planned_workouts(start_date, end_date)

    # FIX: activities.date is stored as YYYY-MM-DD; query with plain date strings.
    # Previously used "T00:00:00Z" / "T23:59:59Z" suffixes which never matched.
    with get_connection() as conn:
        actual_rows = conn.execute("""
            SELECT * FROM activities
            WHERE date BETWEEN ? AND ?
            ORDER BY date
        """, (start_date, end_date)).fetchall()

    actual = [dict(r) for r in actual_rows]

    # Match planned to actual by date (same calendar day)
    actual_dates = {a["date"][:10] for a in actual}

    completed = []
    missed = []
    for plan in planned:
        if plan["workout_type"] == "rest":
            continue  # rest days don't need a match
        if plan["date"] in actual_dates:
            completed.append(plan)
        else:
            missed.append(plan)

    planned_dates = {p["date"] for p in planned if p["workout_type"] != "rest"}
    unplanned = [a for a in actual if a["date"][:10] not in planned_dates]

    total = len(planned) - sum(1 for p in planned if p["workout_type"] == "rest")
    compliance_pct = round(len(completed) / total * 100) if total > 0 else 0

    summary_lines = [f"Period: {start_date} to {end_date}"]
    summary_lines.append(f"Planned sessions: {total} | Completed: {len(completed)} | Missed: {len(missed)}")
    summary_lines.append(f"Compliance: {compliance_pct}%")
    if missed:
        summary_lines.append("Missed: " + ", ".join(f"{m['date']} {m['title']}" for m in missed))
    if unplanned:
        summary_lines.append("Bonus rides: " + ", ".join(f"{a['date'][:10]} {a['sport_type']}" for a in unplanned))

    return {
        "period": {"start": start_date, "end": end_date},
        "planned": planned,
        "completed": completed,
        "missed": missed,
        "unplanned": unplanned,
        "compliance_pct": compliance_pct,
        "summary": "\n".join(summary_lines),
    }


def save_weekly_plan(week_start: str, plan_json: str):
    """Persist a generated weekly plan as a JSON blob."""
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO weekly_plans (week_start, plan_json) VALUES (?, ?)",
            (week_start, plan_json),
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _infer_workout_type(title: str) -> str:
    """Infer workout type from event title for compliance matching."""
    title_lower = title.lower()
    if any(w in title_lower for w in ["ride", "road", "mtb", "gravel", "mountain", "cycling"]):
        return "ride"
    if any(w in title_lower for w in ["climb", "boulder", "gym", "strength", "weights"]):
        return "climbing"
    if "rest" in title_lower:
        return "rest"
    return "other"
