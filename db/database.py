"""
SQLite database setup and helpers for caching activities and plans.
"""

import json
import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import date, timedelta

import config  # noqa: F401 — ensures .env loaded and logging configured

logger = logging.getLogger(__name__)

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "training.db")


@contextmanager
def get_connection():
    """Context manager for SQLite connections with WAL mode and busy timeout."""
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    # WAL mode allows concurrent reads without blocking writes
    conn.execute("PRAGMA journal_mode=WAL")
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

            CREATE TABLE IF NOT EXISTS maintenance_components (
                id                  INTEGER PRIMARY KEY AUTOINCREMENT,
                gear_id             TEXT NOT NULL,
                name                TEXT NOT NULL,
                interval_km         REAL NOT NULL,
                last_service_km     REAL NOT NULL DEFAULT 0,
                last_service_date   TEXT,
                created_at          TEXT DEFAULT (datetime('now')),
                UNIQUE(gear_id, name)
            );

            CREATE TABLE IF NOT EXISTS bike_profiles (
                gear_id     TEXT PRIMARY KEY,
                bike_type   TEXT NOT NULL DEFAULT 'road',
                notes       TEXT
            );

            CREATE TABLE IF NOT EXISTS user_settings (
                key     TEXT PRIMARY KEY,
                value   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS goals (
                name        TEXT PRIMARY KEY,
                value       TEXT NOT NULL,
                notes       TEXT,
                updated_at  TEXT DEFAULT (datetime('now')),
                deleted_at  TEXT
            );

            CREATE TABLE IF NOT EXISTS event_plans (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL,
                event_date  TEXT NOT NULL,
                start_date  TEXT NOT NULL,
                total_weeks INTEGER NOT NULL,
                notes       TEXT,
                created_at  TEXT DEFAULT (datetime('now')),
                deleted_at  TEXT
            );

            CREATE TABLE IF NOT EXISTS event_plan_weeks (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                event_plan_id   INTEGER NOT NULL REFERENCES event_plans(id),
                week_number     INTEGER NOT NULL,
                week_start      TEXT NOT NULL,
                phase           TEXT NOT NULL,
                focus           TEXT,
                weekly_plan_id  INTEGER REFERENCES weekly_plans(id),
                created_at      TEXT DEFAULT (datetime('now')),
                UNIQUE(event_plan_id, week_number)
            );

            CREATE TABLE IF NOT EXISTS gym_sessions (
                id            INTEGER PRIMARY KEY,
                date          TEXT NOT NULL,
                sport_type    TEXT,
                name          TEXT,
                duration_min  REAL,
                private_note  TEXT,
                description   TEXT,
                synced_at     TEXT DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_activities_date
                ON activities(date);

            CREATE INDEX IF NOT EXISTS idx_planned_workouts_date
                ON planned_workouts(date);

            CREATE INDEX IF NOT EXISTS idx_weekly_plans_created
                ON weekly_plans(created_at DESC);

            CREATE INDEX IF NOT EXISTS idx_gym_sessions_date
                ON gym_sessions(date);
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
        conn.executemany(
            """
            INSERT OR REPLACE INTO activities
                (id, name, sport_type, date, distance_km, moving_time_min,
                 elevation_m, avg_hr, max_hr, relative_effort)
            VALUES
                (:id, :name, :sport_type, :date, :distance_km, :moving_time_min,
                 :elevation_m, :avg_hr, :max_hr, :relative_effort)
        """,
            rows,
        )


def upsert_gym_sessions(sessions: list[dict]) -> None:
    """
    Insert or replace gym/climbing session records from Strava detail endpoint.

    Args:
        sessions: List of dicts from strava.activities.get_gym_session_details()
                  with keys: id, date, sport_type, name, duration_min,
                  private_note, description.
    """
    if not sessions:
        return
    with get_connection() as conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO gym_sessions
                (id, date, sport_type, name, duration_min, private_note, description)
            VALUES
                (:id, :date, :sport_type, :name, :duration_min, :private_note, :description)
            """,
            sessions,
        )


def get_gym_sessions(start_date: str, end_date: str) -> list[dict]:
    """Fetch gym sessions between two dates (inclusive), newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM gym_sessions
            WHERE date BETWEEN ? AND ?
            ORDER BY date DESC
            """,
            (start_date, end_date),
        ).fetchall()
    return [dict(r) for r in rows]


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
        rows.append(
            {
                "date": w["date"],
                "title": w["title"],
                "workout_type": workout_type,
                "duration_minutes": w.get("duration_minutes"),
                "calendar_event_id": event_id,
            }
        )

    with get_connection() as conn:
        conn.executemany(
            """
            INSERT INTO planned_workouts
                (date, title, workout_type, duration_minutes, calendar_event_id)
            VALUES (:date, :title, :workout_type, :duration_minutes, :calendar_event_id)
        """,
            rows,
        )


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
        rows = conn.execute(
            """
            SELECT * FROM planned_workouts
            WHERE date BETWEEN ? AND ?
            ORDER BY date
        """,
            (start_date, end_date),
        ).fetchall()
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
        actual_rows = conn.execute(
            """
            SELECT * FROM activities
            WHERE date BETWEEN ? AND ?
            ORDER BY date
        """,
            (start_date, end_date),
        ).fetchall()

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
    summary_lines.append(
        f"Planned sessions: {total} | Completed: {len(completed)} | Missed: {len(missed)}"
    )
    summary_lines.append(f"Compliance: {compliance_pct}%")
    if missed:
        summary_lines.append(
            "Missed: " + ", ".join(f"{m['date']} {m['title']}" for m in missed)
        )
    if unplanned:
        summary_lines.append(
            "Bonus rides: "
            + ", ".join(f"{a['date'][:10]} {a['sport_type']}" for a in unplanned)
        )

    return {
        "period": {"start": start_date, "end": end_date},
        "planned": planned,
        "completed": completed,
        "missed": missed,
        "unplanned": unplanned,
        "compliance_pct": compliance_pct,
        "summary": "\n".join(summary_lines),
    }


def save_weekly_plan(week_start: str, plan_json: str) -> None:
    """Persist a generated weekly plan as a JSON blob."""
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO weekly_plans (week_start, plan_json) VALUES (?, ?)",
            (week_start, plan_json),
        )


def get_last_plan() -> dict | None:
    """
    Return the most recently saved weekly plan with its compliance summary.
    Returns None if no plan has been saved yet.
    """
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM weekly_plans ORDER BY created_at DESC LIMIT 1"
        ).fetchone()

    if not row:
        return None

    plan = dict(row)

    # Attach compliance for this plan's week
    compliance = check_compliance(
        start_date=plan["week_start"],
        end_date=str(date.fromisoformat(plan["week_start"]) + timedelta(days=6)),
    )

    return {
        "week_start": plan["week_start"],
        "created_at": plan["created_at"],
        "workouts": json.loads(plan["plan_json"]),
        "compliance": compliance,
    }


# ---------------------------------------------------------------------------
# Gear maintenance
# ---------------------------------------------------------------------------


def get_setting(key: str, default: str = None) -> str | None:
    """Retrieve a user setting by key, returning default if not set."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT value FROM user_settings WHERE key = ?", (key,)
        ).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    """Save or update a user setting."""
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO user_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def set_goal(name: str, value: str, notes: str = None) -> None:
    """Create or update a named goal."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO goals (name, value, notes, updated_at, deleted_at)
            VALUES (?, ?, ?, datetime('now'), NULL)
            ON CONFLICT(name) DO UPDATE SET
                value      = excluded.value,
                notes      = COALESCE(excluded.notes, notes),
                updated_at = datetime('now'),
                deleted_at = NULL
            """,
            (name, value, notes),
        )


def get_goals() -> list[dict]:
    """Return all active (non-deleted) goals ordered by name."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT name, value, notes, updated_at FROM goals"
            " WHERE deleted_at IS NULL ORDER BY name"
        ).fetchall()
    return [dict(r) for r in rows]


def delete_goal(name: str) -> None:
    """Soft-delete a goal by name (sets deleted_at, row is preserved)."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE goals SET deleted_at = datetime('now') WHERE name = ?",
            (name,),
        )


def upsert_bike_profile(gear_id: str, bike_type: str, notes: str = None) -> None:
    """Save or update a user-defined bike type for a given gear ID."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO bike_profiles (gear_id, bike_type, notes)
            VALUES (?, ?, ?)
            ON CONFLICT(gear_id) DO UPDATE SET bike_type = excluded.bike_type,
                                               notes = COALESCE(excluded.notes, notes)
            """,
            (gear_id, bike_type, notes),
        )


def get_bike_profile(gear_id: str) -> dict | None:
    """Return the saved bike profile for a gear ID, or None if not set."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM bike_profiles WHERE gear_id = ?", (gear_id,)
        ).fetchone()
    return dict(row) if row else None


def get_all_bike_profiles() -> dict:
    """Return a gear_id → bike_type mapping for all saved profiles."""
    with get_connection() as conn:
        rows = conn.execute("SELECT gear_id, bike_type FROM bike_profiles").fetchall()
    return {r["gear_id"]: r["bike_type"] for r in rows}


def get_components(gear_id: str) -> list[dict]:
    """Fetch all maintenance components for a given gear ID, ordered by name."""
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM maintenance_components WHERE gear_id = ? ORDER BY name",
            (gear_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def seed_default_components(
    gear_id: str, components: list[tuple], current_km: float
) -> None:
    """
    Seed default components for a bike the first time it's viewed.
    Does nothing if components already exist for this gear_id.

    Args:
        gear_id: Strava gear ID.
        components: List of (name, interval_km) tuples.
        current_km: Current bike odometer — used as last_service_km baseline so
                    tracking starts from "now" rather than flagging everything overdue.
    """
    with get_connection() as conn:
        existing = conn.execute(
            "SELECT id FROM maintenance_components WHERE gear_id = ? LIMIT 1",
            (gear_id,),
        ).fetchone()
        if existing:
            return

        today = str(date.today())
        conn.executemany(
            """
            INSERT OR IGNORE INTO maintenance_components
                (gear_id, name, interval_km, last_service_km, last_service_date)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (gear_id, name, interval, current_km, today)
                for name, interval in components
            ],
        )


def add_component(
    gear_id: str,
    name: str,
    interval_km: float,
    current_km: float,
    last_service_date: str = None,
) -> None:
    """Add a new component for a bike. No-op if (gear_id, name) already exists."""
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR IGNORE INTO maintenance_components
                (gear_id, name, interval_km, last_service_km, last_service_date)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                gear_id,
                name,
                interval_km,
                current_km,
                last_service_date or str(date.today()),
            ),
        )


def log_service(component_id: int, current_km: float) -> None:
    """Record a service event — resets the component's km counter to now."""
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE maintenance_components
            SET last_service_km = ?, last_service_date = ?
            WHERE id = ?
            """,
            (current_km, str(date.today()), component_id),
        )


def update_component(
    component_id: int,
    name: str,
    interval_km: float,
    last_service_km: float,
    last_service_date: str,
) -> None:
    """
    Edit a component's name, service interval, and last-service record.

    Args:
        component_id: Row ID to update.
        name: Component name.
        interval_km: Service interval in km.
        last_service_km: Bike odometer reading at last service.
        last_service_date: Date of last service as "YYYY-MM-DD".
    """
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE maintenance_components
            SET name = ?, interval_km = ?, last_service_km = ?, last_service_date = ?
            WHERE id = ?
            """,
            (name, interval_km, last_service_km, last_service_date, component_id),
        )


def delete_component(component_id: int) -> None:
    """Remove a maintenance component."""
    with get_connection() as conn:
        conn.execute("DELETE FROM maintenance_components WHERE id = ?", (component_id,))


def get_maintenance_summary(bikes: list[dict]) -> list[dict]:
    """
    Build a maintenance status summary across all bikes for the agent tool.

    Args:
        bikes: List of gear dicts with id, name, distance_km (from Strava).

    Returns:
        List of dicts, one per bike, with component statuses and bike type.
    """
    profiles = get_all_bike_profiles()
    result = []
    for bike in bikes:
        components = get_components(bike["id"])
        if not components:
            continue
        current_km = bike["distance_km"]
        comp_statuses = []
        for comp in components:
            km_used = max(0, current_km - comp["last_service_km"])
            pct = km_used / comp["interval_km"] if comp["interval_km"] > 0 else 0
            if pct >= 1.0:
                status = "overdue"
            elif pct >= 0.8:
                status = "due_soon"
            else:
                status = "ok"
            comp_statuses.append(
                {
                    "component": comp["name"],
                    "km_since_service": round(km_used, 1),
                    "interval_km": comp["interval_km"],
                    "pct_used": round(pct * 100),
                    "status": status,
                    "last_service_date": comp.get("last_service_date"),
                }
            )
        result.append(
            {
                "bike": bike["name"],
                "gear_id": bike["id"],
                "bike_type": profiles.get(bike["id"], "unknown"),
                "total_km": current_km,
                "components": comp_statuses,
                "overdue": [
                    c["component"] for c in comp_statuses if c["status"] == "overdue"
                ],
                "due_soon": [
                    c["component"] for c in comp_statuses if c["status"] == "due_soon"
                ],
            }
        )
    return result


# ---------------------------------------------------------------------------
# Event plans
# ---------------------------------------------------------------------------


def create_event_plan(
    name: str, event_date: str, start_date: str, weeks: list[dict], notes: str = None
) -> int:
    """
    Create a new event plan and its week skeleton in one transaction.

    Args:
        name:       Human name, e.g. "Levi's GranFondo 2026"
        event_date: "YYYY-MM-DD"
        start_date: "YYYY-MM-DD" — first Monday of training
        weeks:      List of dicts with keys: week_number (int), week_start (str),
                    phase (str: base/build/peak/taper), focus (str, optional)
        notes:      Optional free-text notes

    Returns:
        The new event_plan id.
    """
    total_weeks = len(weeks)
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO event_plans (name, event_date, start_date, total_weeks, notes)
            VALUES (?, ?, ?, ?, ?)
            """,
            (name, event_date, start_date, total_weeks, notes),
        )
        plan_id = cur.lastrowid
        conn.executemany(
            """
            INSERT OR IGNORE INTO event_plan_weeks
                (event_plan_id, week_number, week_start, phase, focus)
            VALUES (?, ?, ?, ?, ?)
            """,
            [
                (plan_id, w["week_number"], w["week_start"], w["phase"], w.get("focus"))
                for w in weeks
            ],
        )
    return plan_id


def get_event_plans(include_deleted: bool = False) -> list[dict]:
    """Return all event plans, newest first."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM event_plans
            WHERE (? OR deleted_at IS NULL)
            ORDER BY event_date ASC
            """,
            (include_deleted,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_event_plan(plan_id: int) -> dict | None:
    """Return a single event plan with its full week list."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM event_plans WHERE id = ?", (plan_id,)
        ).fetchone()
        if not row:
            return None
        plan = dict(row)
        weeks = conn.execute(
            """
            SELECT epw.*, wp.week_start AS pushed_week_start
            FROM event_plan_weeks epw
            LEFT JOIN weekly_plans wp ON wp.id = epw.weekly_plan_id
            WHERE epw.event_plan_id = ?
            ORDER BY epw.week_number
            """,
            (plan_id,),
        ).fetchall()
    plan["weeks"] = [dict(w) for w in weeks]
    return plan


def link_weekly_plan_to_event(
    plan_id: int, week_number: int, weekly_plan_id: int
) -> None:
    """Attach a pushed weekly_plan to its event_plan week row."""
    with get_connection() as conn:
        conn.execute(
            """
            UPDATE event_plan_weeks
            SET weekly_plan_id = ?
            WHERE event_plan_id = ? AND week_number = ?
            """,
            (weekly_plan_id, plan_id, week_number),
        )


def delete_event_plan(plan_id: int) -> None:
    """Soft-delete an event plan."""
    with get_connection() as conn:
        conn.execute(
            "UPDATE event_plans SET deleted_at = datetime('now') WHERE id = ?",
            (plan_id,),
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _infer_workout_type(title: str) -> str:
    """Infer workout type from event title for compliance matching."""
    title_lower = title.lower()
    if any(
        w in title_lower
        for w in ["ride", "road", "mtb", "gravel", "mountain", "cycling"]
    ):
        return "ride"
    if any(
        w in title_lower for w in ["climb", "boulder", "gym", "strength", "weights"]
    ):
        return "climbing"
    if "rest" in title_lower:
        return "rest"
    return "other"
