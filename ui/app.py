"""
Streamlit chat interface for the Training Scheduler agent.
Run with: python -m streamlit run ui/app.py
"""

import os
import json
import requests
import streamlit as st
from dotenv import load_dotenv
from streamlit_lottie import st_lottie
from agent.core import run_agent
from ui.gear_panel import render_gear_panel
from db.database import init_db
from weather.forecast import get_forecast, geocode_zip
from strava.activities import get_recent_activities
from strava.fitness import estimate_training_load

load_dotenv()

# ---------------------------------------------------------------------------
# Page config
# ---------------------------------------------------------------------------

st.set_page_config(
    page_title="Coach Kevin",
    page_icon="🚴",
    layout="wide",
)

# ---------------------------------------------------------------------------
# Initialization
# ---------------------------------------------------------------------------

init_db()

if "messages" not in st.session_state:
    st.session_state.messages = []

if "conversation_history" not in st.session_state:
    st.session_state.conversation_history = []

if "weather_cache" not in st.session_state:
    st.session_state.weather_cache = None

if "load_cache" not in st.session_state:
    st.session_state.load_cache = None

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _friendly_error(err: str) -> str:
    """Convert raw exception messages into user-friendly guidance."""
    if "401" in err:
        return "Strava authentication failed. Your token may have expired — check STRAVA_REFRESH_TOKEN in .env."
    if "400" in err:
        return "Strava request failed. Try refreshing your Strava tokens in .env."
    if "ANTHROPIC_API_KEY" in err or "anthropic" in err.lower():
        return "Claude API key missing or invalid — check ANTHROPIC_API_KEY in .env."
    if "credentials" in err.lower() or "token.json" in err.lower():
        return "Google Calendar auth failed. Delete token.json and re-run to re-authenticate."
    if "WEATHER_LAT" in err or "WEATHER_LON" in err:
        return "Weather location not configured — check WEATHER_LAT and WEATHER_LON in .env."
    return f"Something went wrong: {err}"


def _overtraining_status(load: dict) -> tuple[str, str] | None:
    """
    Return (level, message) if training load is elevated, else None.
    Levels: "warning" (>20% above avg), "danger" (>40% above avg).
    """
    weekly = load.get("weekly_load", 0)
    avg = load.get("avg_weekly_load", 0)
    if avg == 0:
        return None
    ratio = weekly / avg
    if ratio > 1.4:
        return ("danger", f"Load is {round((ratio-1)*100)}% above your 4-week average — high overtraining risk. Prioritize recovery.")
    if ratio > 1.2:
        return ("warning", f"Load is {round((ratio-1)*100)}% above your 4-week average — keep this week moderate.")
    return None


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------

with st.sidebar:
    st.title("Coach Kevin")
    st.caption("Claude + Strava + Google Calendar")

    animation_path = os.path.join(os.path.dirname(__file__), "animation.json")
    if os.path.exists(animation_path):
        with open(animation_path) as f:
            st_lottie(json.load(f), height=180, key="sidebar_anim")

    st.divider()

    # --- Quick Actions ---
    with st.expander("Quick Actions", expanded=False):
        if st.button("Plan my week", use_container_width=True):
            st.session_state.pending_message = "Plan my training week based on my Strava data, calendar availability, and weather."
        if st.button("How am I doing?", use_container_width=True):
            st.session_state.pending_message = "Summarize my recent training load and fitness trend from Strava."
        if st.button("Today's workout", use_container_width=True):
            st.session_state.pending_message = "What should I do for training today?"
        if st.button("Check the weather", use_container_width=True):
            st.session_state.pending_message = "What does the weather look like this week for riding?"
        if st.button("Add plan to calendar", use_container_width=True):
            st.session_state.pending_message = "Please push the training plan we just discussed to my Google Calendar."
        if st.button("Did I stick to my plan?", use_container_width=True):
            st.session_state.pending_message = "Check my compliance with last week's training plan against my actual Strava activities."

    # --- Fitness Load ---
    with st.expander("Training Load", expanded=False):
        if st.button("Refresh load", use_container_width=True) or st.session_state.load_cache is None:
            with st.spinner("Loading..."):
                try:
                    acts = get_recent_activities(20)
                    st.session_state.load_cache = estimate_training_load(acts)
                except requests.exceptions.HTTPError as e:
                    if "401" in str(e):
                        st.error("Strava token expired — refresh your STRAVA_REFRESH_TOKEN in .env")
                    else:
                        st.error(f"Strava error: {e}")
                except Exception as e:
                    st.error(f"Could not load training data: {e}")

        if st.session_state.load_cache:
            load = st.session_state.load_cache
            trend_icon = {"building": "📈", "maintaining": "➡️", "declining": "📉"}.get(load["load_trend"], "")

            ot = _overtraining_status(load)
            if ot:
                level, msg = ot
                if level == "danger":
                    st.error(f"⚠️ {msg}")
                else:
                    st.warning(f"⚡ {msg}")

            st.metric("This week", load["weekly_load"], help="Relative Effort sum — last 7 days")
            st.metric("4-week avg", load["avg_weekly_load"])
            st.caption(f"{trend_icon} Trend: {load['load_trend'].capitalize()}")

    # --- Weather Strip ---
    with st.expander("7-Day Forecast", expanded=False):
        zip_override = st.text_input(
            "Location zip code",
            value=os.getenv("ZIP_CODE", ""),
            help="Override your default location for weather lookup",
            max_chars=10,
        )

        refresh_weather = st.button("Refresh forecast", use_container_width=True)

        if refresh_weather or st.session_state.weather_cache is None:
            with st.spinner("Loading forecast..."):
                try:
                    if zip_override and zip_override != os.getenv("ZIP_CODE", ""):
                        lat, lon = geocode_zip(zip_override)
                        st.session_state.weather_cache = get_forecast(7, lat=lat, lon=lon)
                    else:
                        st.session_state.weather_cache = get_forecast(7)
                except Exception as e:
                    st.error(f"Weather unavailable: {e}")

        if st.session_state.weather_cache:
            for day in st.session_state.weather_cache:
                rating = day["ride_rating"]
                color = {"Good": "🟢", "Marginal": "🟡", "Bad": "🔴"}.get(rating, "⚪")
                sunset = f"  Sunset {day['sunset']}" if day.get("sunset") else ""
                st.markdown(
                    f"{color} **{day['date']}** — {day['temp_max_f']}°F  "
                    f"Rain {day['precip_probability']}%  "
                    f"Wind {day['wind_speed_kph']}kph {day['wind_direction']}"
                    f"{sunset}"
                )

    # --- Bikes & Maintenance ---
    with st.expander("Bikes", expanded=False):
        render_gear_panel()

    # --- Utilities ---
    with st.expander("Utilities", expanded=False):
        if st.button("Clear conversation", use_container_width=True):
            st.session_state.messages = []
            st.session_state.conversation_history = []
            st.rerun()

# ---------------------------------------------------------------------------
# Main Chat UI
# ---------------------------------------------------------------------------

st.header("Coach Kevin")
st.caption("Ask me to plan your week, suggest a workout, or check your fitness.")
st.divider()

# Render conversation history
for msg in st.session_state.messages:
    avatar = "🐱" if msg["role"] == "assistant" else None
    with st.chat_message(msg["role"], avatar=avatar):
        st.markdown(msg["content"])

# Always render the input box, but let sidebar buttons override it
chat_input = st.chat_input("Plan my week, suggest a workout, check my fitness...")
user_input = st.session_state.pop("pending_message", None) or chat_input

if user_input:
    st.session_state.messages.append({"role": "user", "content": user_input})
    with st.chat_message("user"):
        st.markdown(user_input)

    st.session_state.conversation_history.append({"role": "user", "content": user_input})

    with st.chat_message("assistant", avatar="🐱"):
        with st.spinner("Pulling your data and thinking..."):
            try:
                response_text, updated_history = run_agent(st.session_state.conversation_history)
                st.markdown(response_text)
                st.session_state.messages.append({"role": "assistant", "content": response_text})
                st.session_state.conversation_history = updated_history
            except Exception as e:
                error_msg = _friendly_error(str(e))
                st.error(error_msg)
                # Pop the user message so it doesn't corrupt conversation history
                st.session_state.messages.pop()
                st.session_state.conversation_history.pop()
