"""
Three-card metrics carousel for the sidebar.

Cards:
  0 — Training Load    (weekly RE vs 4-week avg, trend, overtraining flag)
  1 — Fitness est.     (chronic/acute load approximation, form, weekly elevation)
  2 — Weekly Distance  (this week's km vs configurable goal)

Note: "Fitness" and "Form" are estimates derived from Relative Effort scores,
not the Strava Fitness & Freshness chart (CTL/ATL/TSB). Strava does not expose
those numbers via API.

Arrow fix: nav buttons are handled before reading `idx` so the updated index
is used in the same Streamlit run — no st.rerun() needed, expander stays open.
"""

import streamlit as st
from db.database import get_setting, set_setting

CARD_TITLES = ["Training Load", "Fitness est.", "Weekly Distance"]
N_CARDS = len(CARD_TITLES)


def render_metrics_carousel(load: dict) -> None:
    if "carousel_idx" not in st.session_state:
        st.session_state.carousel_idx = 0

    # Create columns up front so we can fill col_title after reading the
    # (possibly just-updated) idx.
    col_prev, col_title, col_next = st.columns([1, 5, 1])

    # Handle nav buttons FIRST — this updates carousel_idx if clicked.
    with col_prev:
        if st.button("◀", key="carousel_prev"):
            st.session_state.carousel_idx = (st.session_state.carousel_idx - 1) % N_CARDS

    with col_next:
        if st.button("▶", key="carousel_next"):
            st.session_state.carousel_idx = (st.session_state.carousel_idx + 1) % N_CARDS

    # Read idx AFTER buttons — captures any update made above in this same run.
    idx = st.session_state.carousel_idx

    with col_title:
        st.markdown(
            f"<p style='text-align:center; margin:0; font-weight:600;'>{CARD_TITLES[idx]}</p>",
            unsafe_allow_html=True,
        )

    dots = "  ".join("●" if i == idx else "○" for i in range(N_CARDS))
    st.markdown(
        f"<p style='text-align:center; font-size:0.65rem; color:gray; margin:2px 0 8px;'>{dots}</p>",
        unsafe_allow_html=True,
    )

    if idx == 0:
        _card_training_load(load)
    elif idx == 1:
        _card_fitness(load)
    elif idx == 2:
        _card_weekly_distance(load)


# ---------------------------------------------------------------------------
# Cards
# ---------------------------------------------------------------------------

def _card_training_load(load: dict) -> None:
    weekly = load.get("weekly_load", 0)
    avg    = load.get("avg_weekly_load", 0)
    trend  = load.get("load_trend", "maintaining")
    trend_icon = {"building": "📈", "maintaining": "➡️", "declining": "📉"}.get(trend, "")

    ot = _overtraining_status(load)
    if ot:
        level, msg = ot
        if level == "danger":
            st.error(f"⚠️ {msg}")
        else:
            st.warning(f"⚡ {msg}")

    delta_pct = round((weekly / avg - 1) * 100) if avg else None
    st.metric(
        "This week",
        f"{weekly} RE",
        delta=f"{delta_pct:+d}% vs avg" if delta_pct is not None else None,
        delta_color="inverse",
        help="Relative Effort sum — last 7 days",
    )
    st.metric("4-week avg", f"{avg} RE")
    st.caption(f"{trend_icon} Trend: {trend.capitalize()}")


def _card_fitness(load: dict) -> None:
    from datetime import date, timedelta
    today    = date.today()
    week_mon = today - timedelta(days=today.weekday())
    week_sun = week_mon + timedelta(days=6)
    week_label = f"{week_mon.strftime('%b %d')} – {week_sun.strftime('%b %d')}"

    chronic    = load.get("avg_weekly_load", 0)
    acute      = load.get("weekly_load", 0)
    form       = round(chronic - acute, 1)
    elevation  = load.get("weekly_elevation_m", 0)

    if form > 5:
        form_label, form_color = "Fresh", "normal"
    elif form >= -10:
        form_label, form_color = "Optimal", "normal"
    elif form >= -30:
        form_label, form_color = "Building", "inverse"
    else:
        form_label, form_color = "Overreaching", "inverse"

    st.metric("Chronic load", f"{chronic} RE",
              help="4-week avg weekly Relative Effort — proxy for fitness base")
    st.metric("Acute load",   f"{acute} RE",
              help="Last 7 days Relative Effort — proxy for current fatigue")
    st.metric("Form", form, delta=form_label, delta_color=form_color,
              help="Chronic − Acute. Positive = fresh, negative = fatigued. Estimate only.")
    st.metric("Elevation", f"{elevation:,} m",
              help=f"Total climbing this week ({week_label})")
    st.caption("⚠️ Estimates from RE — not Strava Fitness & Freshness")


def _card_weekly_distance(load: dict) -> None:
    from datetime import date, timedelta
    today    = date.today()
    week_mon = today - timedelta(days=today.weekday())
    week_sun = week_mon + timedelta(days=6)

    actual_km = load.get("weekly_distance_km", 0.0)
    goal_km   = float(get_setting("weekly_distance_goal_km", "150"))
    pct       = min(actual_km / goal_km, 1.0) if goal_km > 0 else 0.0
    remaining = max(0.0, goal_km - actual_km)

    if actual_km >= goal_km:
        delta_str, delta_color = "Goal reached! 🎉", "normal"
    else:
        delta_str, delta_color = f"{remaining:.0f} km to go", "inverse"

    st.metric("This week", f"{actual_km:.0f} km", delta=delta_str, delta_color=delta_color)
    st.progress(pct)

    # Inline goal editor — number_input with on_change saves without rerun
    def _save_goal():
        set_setting("weekly_distance_goal_km", str(st.session_state.weekly_goal_input))

    st.number_input(
        f"Goal km  ·  {week_mon.strftime('%b %d')} – {week_sun.strftime('%b %d')}",
        min_value=10,
        max_value=2000,
        value=int(goal_km),
        step=10,
        key="weekly_goal_input",
        on_change=_save_goal,
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _overtraining_status(load: dict) -> tuple[str, str] | None:
    weekly = load.get("weekly_load", 0)
    avg    = load.get("avg_weekly_load", 0)
    if avg == 0:
        return None
    ratio = weekly / avg
    if ratio > 1.4:
        return ("danger",  f"Load is {round((ratio-1)*100)}% above your 4-week average — high overtraining risk.")
    if ratio > 1.2:
        return ("warning", f"Load is {round((ratio-1)*100)}% above your 4-week average — keep this week moderate.")
    return None
