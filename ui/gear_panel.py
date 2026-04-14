"""
Sidebar gear panel — bikes and maintenance interval tracking.
"""

import streamlit as st
from strava.gear import get_athlete_bikes, get_gear_detail, detect_bike_type, BIKE_TYPE_DEFAULTS
from db.database import (
    seed_default_components,
    get_components,
    log_service,
    add_component,
    delete_component,
)


def render_gear_panel() -> None:
    """
    Render the Bikes gear panel inside a sidebar expander.
    Shows bike list → click a bike → see component maintenance status.
    """
    _init_state()

    # Refresh / load bikes
    col_label, col_refresh = st.columns([4, 1])
    with col_refresh:
        if st.button("↻", key="gear_refresh", help="Refresh bikes from Strava"):
            st.session_state.bikes_cache = None
            st.session_state.selected_bike_id = None
            st.session_state.gear_detail_cache = {}
            st.rerun()

    if st.session_state.bikes_cache is None:
        with st.spinner("Loading bikes..."):
            try:
                st.session_state.bikes_cache = get_athlete_bikes()
            except Exception as e:
                st.error(f"Could not load bikes: {e}")
                return

    bikes = st.session_state.bikes_cache
    if not bikes:
        st.caption("No bikes found on Strava.")
        return

    if st.session_state.selected_bike_id is None:
        _render_bike_list(bikes)
    else:
        _render_bike_detail(bikes)


# ---------------------------------------------------------------------------
# Views
# ---------------------------------------------------------------------------

def _render_bike_list(bikes: list[dict]) -> None:
    """Show the list of bikes with a select button for each."""
    for bike in bikes:
        primary_badge = " ★" if bike.get("primary") else ""
        col_info, col_btn = st.columns([4, 1])
        with col_info:
            st.markdown(f"**{bike['name']}**{primary_badge}")
            st.caption(f"{bike['distance_km']:,.0f} km")
        with col_btn:
            if st.button("→", key=f"select_{bike['id']}", help="View maintenance"):
                st.session_state.selected_bike_id = bike["id"]
                st.rerun()
        st.markdown("")  # spacing


def _render_bike_detail(bikes: list[dict]) -> None:
    """Show components and maintenance status for the selected bike."""
    gear_id = st.session_state.selected_bike_id
    bike = next((b for b in bikes if b["id"] == gear_id), None)
    if not bike:
        st.session_state.selected_bike_id = None
        return

    if st.button("← Bikes", key="back_to_bikes"):
        st.session_state.selected_bike_id = None
        st.rerun()

    # Load gear detail (cached)
    detail = _get_gear_detail_cached(gear_id, bike)
    current_km = detail["distance_km"]

    # Bike header
    st.markdown(f"**{detail['name']}**")
    subtitle = " ".join(filter(None, [detail.get("brand_name"), detail.get("model_name")]))
    if subtitle:
        st.caption(subtitle)
    st.metric("Total distance", f"{current_km:,.0f} km")
    st.divider()

    # Seed defaults on first view
    bike_type = detect_bike_type(detail)
    defaults = BIKE_TYPE_DEFAULTS.get(bike_type, BIKE_TYPE_DEFAULTS["road"])
    seed_default_components(gear_id, defaults, current_km)

    # Components
    components = get_components(gear_id)
    if not components:
        st.caption("No components tracked yet.")
    else:
        for comp in components:
            _render_component_row(comp, current_km)

    st.divider()
    _render_add_component_form(gear_id, current_km)


def _render_component_row(comp: dict, current_km: float) -> None:
    """Render one component with progress bar, status, and action buttons."""
    km_used = max(0.0, current_km - comp["last_service_km"])
    pct = km_used / comp["interval_km"] if comp["interval_km"] > 0 else 0.0
    pct_clamped = min(pct, 1.0)

    if pct >= 1.0:
        status_icon = "🔴"
        status_label = "overdue"
    elif pct >= 0.8:
        status_icon = "⚠️"
        status_label = f"{round(pct * 100)}%"
    else:
        status_icon = "✅"
        status_label = f"{round(pct * 100)}%"

    km_remaining = max(0.0, comp["interval_km"] - km_used)

    col_name, col_service, col_delete = st.columns([5, 1, 1])
    with col_name:
        st.markdown(f"{status_icon} **{comp['name']}**  `{status_label}`")
    with col_service:
        if st.button("✓", key=f"svc_{comp['id']}", help="Log service — resets counter"):
            log_service(comp["id"], current_km)
            st.rerun()
    with col_delete:
        if st.button("×", key=f"del_{comp['id']}", help="Remove component"):
            delete_component(comp["id"])
            st.rerun()

    st.progress(pct_clamped)

    if pct >= 1.0:
        st.caption(f"{km_used:,.0f} / {comp['interval_km']:,.0f} km — {km_used - comp['interval_km']:,.0f} km overdue")
    else:
        st.caption(f"{km_used:,.0f} / {comp['interval_km']:,.0f} km — {km_remaining:,.0f} km remaining")

    if comp.get("last_service_date"):
        st.caption(f"Last serviced: {comp['last_service_date']}")

    st.markdown("")  # spacing


def _render_add_component_form(gear_id: str, current_km: float) -> None:
    """Collapsible form to add a custom component."""
    with st.expander("+ Add component"):
        with st.form(key=f"add_comp_{gear_id}"):
            name = st.text_input("Component name", placeholder="e.g. Chain, Tires, Dropper")
            interval = st.number_input(
                "Service interval (km)",
                min_value=100,
                max_value=50000,
                value=2000,
                step=100,
            )
            if st.form_submit_button("Add", use_container_width=True):
                if name.strip():
                    add_component(gear_id, name.strip(), float(interval), current_km)
                    st.rerun()
                else:
                    st.warning("Enter a component name.")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _init_state() -> None:
    """Initialize gear-related session state keys."""
    for key, default in [
        ("bikes_cache", None),
        ("selected_bike_id", None),
        ("gear_detail_cache", {}),
    ]:
        if key not in st.session_state:
            st.session_state[key] = default


def _get_gear_detail_cached(gear_id: str, fallback: dict) -> dict:
    """Load gear detail from cache or Strava, with fallback to summary."""
    if gear_id not in st.session_state.gear_detail_cache:
        with st.spinner("Loading gear detail..."):
            try:
                detail = get_gear_detail(gear_id)
                st.session_state.gear_detail_cache[gear_id] = detail
            except Exception:
                # Fall back to summary data if detail call fails
                st.session_state.gear_detail_cache[gear_id] = fallback
    return st.session_state.gear_detail_cache[gear_id]
