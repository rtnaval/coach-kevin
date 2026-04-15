"""
Sidebar gear panel — bikes and maintenance interval tracking.
"""

from datetime import date, datetime
import streamlit as st
from strava.gear import (
    get_athlete_bikes,
    get_gear_detail,
    detect_bike_type,
    BIKE_TYPE_DEFAULTS,
)
from db.database import (
    seed_default_components,
    get_components,
    log_service,
    add_component,
    update_component,
    delete_component,
    upsert_bike_profile,
    get_bike_profile,
)

BIKE_TYPE_LABELS = {
    "mtb": "Mountain",
    "gravel": "Gravel",
    "road": "Road",
    "commuter": "Commuter",
}
BIKE_TYPE_OPTIONS = list(BIKE_TYPE_LABELS.keys())


def render_gear_panel() -> None:
    """
    Render the Bikes gear panel inside a sidebar expander.
    Shows bike list → click a bike → see component maintenance status.
    """
    _init_state()

    col_label, col_refresh = st.columns([4, 1])
    with col_refresh:
        if st.button("↻", key="gear_refresh", help="Refresh bikes from Strava"):
            st.session_state.bikes_cache = None
            st.session_state.selected_bike_id = None
            st.session_state.gear_detail_cache = {}
            st.session_state.editing_component_id = None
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
    for bike in bikes:
        primary_badge = " ★" if bike.get("primary") else ""
        col_info, col_btn = st.columns([4, 1])
        with col_info:
            st.markdown(f"**{bike['name']}**{primary_badge}")
            st.caption(f"{bike['distance_km']:,.0f} km")
        with col_btn:
            if st.button("→", key=f"select_{bike['id']}", help="View maintenance"):
                st.session_state.selected_bike_id = bike["id"]
                st.session_state.editing_component_id = None
                st.rerun()
        st.markdown("")


def _render_bike_detail(bikes: list[dict]) -> None:
    gear_id = st.session_state.selected_bike_id
    bike = next((b for b in bikes if b["id"] == gear_id), None)
    if not bike:
        st.session_state.selected_bike_id = None
        return

    if st.button("← Bikes", key="back_to_bikes"):
        st.session_state.selected_bike_id = None
        st.session_state.editing_component_id = None
        st.rerun()

    detail = _get_gear_detail_cached(gear_id, bike)
    current_km = detail["distance_km"]

    st.markdown(f"**{detail['name']}**")
    subtitle = " ".join(
        filter(None, [detail.get("brand_name"), detail.get("model_name")])
    )
    if subtitle:
        st.caption(subtitle)
    st.metric("Total distance", f"{current_km:,.0f} km")
    st.divider()

    # Bike type selector — user-set profile takes precedence over auto-detection
    profile = get_bike_profile(gear_id)
    if profile:
        saved_type = profile["bike_type"]
    else:
        saved_type = detect_bike_type(detail)

    type_key = f"bike_type_sel_{gear_id}"

    def _on_type_change():
        upsert_bike_profile(gear_id, st.session_state[type_key])

    st.selectbox(
        "Bike type",
        options=BIKE_TYPE_OPTIONS,
        index=(
            BIKE_TYPE_OPTIONS.index(saved_type)
            if saved_type in BIKE_TYPE_OPTIONS
            else 0
        ),
        format_func=lambda x: BIKE_TYPE_LABELS[x],
        key=type_key,
        on_change=_on_type_change,
    )

    # Use the live selectbox value (reflects any just-made change) for seeding
    bike_type = st.session_state.get(type_key, saved_type)
    defaults = BIKE_TYPE_DEFAULTS.get(bike_type, BIKE_TYPE_DEFAULTS["road"])
    seed_default_components(gear_id, defaults, current_km)

    components = get_components(gear_id)
    if not components:
        st.caption("No components tracked yet.")
    else:
        for comp in components:
            if st.session_state.editing_component_id == comp["id"]:
                _render_edit_form(comp, current_km)
            else:
                _render_component_row(comp, current_km)

    st.divider()
    _render_add_component_form(gear_id, current_km)


def _render_component_row(comp: dict, current_km: float) -> None:
    """Normal view: progress bar + Log / Edit / Delete buttons."""
    km_used = max(0.0, current_km - comp["last_service_km"])
    pct = km_used / comp["interval_km"] if comp["interval_km"] > 0 else 0.0
    pct_clamped = min(pct, 1.0)

    if pct >= 1.0:
        status_icon, status_label = "🔴", "overdue"
    elif pct >= 0.8:
        status_icon, status_label = "⚠️", f"{round(pct * 100)}%"
    else:
        status_icon, status_label = "✅", f"{round(pct * 100)}%"

    km_remaining = max(0.0, comp["interval_km"] - km_used)

    col_name, col_svc, col_edit, col_del = st.columns([4, 1, 1, 1])
    with col_name:
        st.markdown(f"{status_icon} **{comp['name']}** `{status_label}`")
    with col_svc:
        if st.button(
            "✓", key=f"svc_{comp['id']}", help="Log service today — resets km counter"
        ):
            log_service(comp["id"], current_km)
            st.rerun()
    with col_edit:
        if st.button("✏️", key=f"edit_{comp['id']}", help="Edit component"):
            st.session_state.editing_component_id = comp["id"]
            st.rerun()
    with col_del:
        if st.button("×", key=f"del_{comp['id']}", help="Remove component"):
            delete_component(comp["id"])
            st.rerun()

    st.progress(pct_clamped)

    if pct >= 1.0:
        st.caption(
            f"{km_used:,.0f} / {comp['interval_km']:,.0f} km — "
            f"{km_used - comp['interval_km']:,.0f} km overdue"
        )
    else:
        st.caption(
            f"{km_used:,.0f} / {comp['interval_km']:,.0f} km — "
            f"{km_remaining:,.0f} km remaining"
        )

    if comp.get("last_service_date"):
        st.caption(f"Last serviced: {comp['last_service_date']}")

    st.markdown("")


def _render_edit_form(comp: dict, current_km: float) -> None:
    """Inline edit form replacing the component row while editing."""
    st.markdown(f"**Editing: {comp['name']}**")

    # Parse existing last_service_date for the date picker
    existing_date = date.today()
    if comp.get("last_service_date"):
        try:
            existing_date = datetime.strptime(
                comp["last_service_date"], "%Y-%m-%d"
            ).date()
        except ValueError:
            pass

    with st.form(key=f"edit_form_{comp['id']}"):
        name = st.text_input("Name", value=comp["name"])
        interval = st.number_input(
            "Service interval (km)",
            min_value=100,
            max_value=50000,
            value=int(comp["interval_km"]),
            step=100,
        )
        last_date = st.date_input(
            "Last serviced (date)",
            value=existing_date,
            max_value=date.today(),
        )
        last_km = st.number_input(
            "Last serviced (bike km at service)",
            min_value=0.0,
            max_value=float(current_km),
            value=float(comp["last_service_km"]),
            step=10.0,
            help=f"Current bike total: {current_km:,.0f} km",
        )

        col_save, col_cancel = st.columns(2)
        with col_save:
            saved = st.form_submit_button("Save", use_container_width=True)
        with col_cancel:
            cancelled = st.form_submit_button("Cancel", use_container_width=True)

    if saved:
        update_component(
            component_id=comp["id"],
            name=name.strip() or comp["name"],
            interval_km=float(interval),
            last_service_km=float(last_km),
            last_service_date=str(last_date),
        )
        st.session_state.editing_component_id = None
        st.rerun()

    if cancelled:
        st.session_state.editing_component_id = None
        st.rerun()


def _render_add_component_form(gear_id: str, current_km: float) -> None:
    with st.expander("+ Add component"):
        with st.form(key=f"add_comp_{gear_id}"):
            name = st.text_input(
                "Component name", placeholder="e.g. Chain, Tires, Dropper"
            )
            interval = st.number_input(
                "Service interval (km)",
                min_value=100,
                max_value=50000,
                value=2000,
                step=100,
            )
            last_date = st.date_input(
                "Last serviced (date)",
                value=date.today(),
                max_value=date.today(),
            )
            last_km = st.number_input(
                "Last serviced (bike km at service)",
                min_value=0.0,
                max_value=float(current_km),
                value=float(current_km),
                step=10.0,
                help=f"Current bike total: {current_km:,.0f} km",
            )
            if st.form_submit_button("Add", use_container_width=True):
                if name.strip():
                    add_component(
                        gear_id=gear_id,
                        name=name.strip(),
                        interval_km=float(interval),
                        current_km=float(last_km),
                        last_service_date=str(last_date),
                    )
                    st.rerun()
                else:
                    st.warning("Enter a component name.")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _init_state() -> None:
    for key, default in [
        ("bikes_cache", None),
        ("selected_bike_id", None),
        ("gear_detail_cache", {}),
        ("editing_component_id", None),
    ]:
        if key not in st.session_state:
            st.session_state[key] = default


def _get_gear_detail_cached(gear_id: str, fallback: dict) -> dict:
    if gear_id not in st.session_state.gear_detail_cache:
        with st.spinner("Loading gear detail..."):
            try:
                detail = get_gear_detail(gear_id)
                st.session_state.gear_detail_cache[gear_id] = detail
            except Exception:
                st.session_state.gear_detail_cache[gear_id] = fallback
    return st.session_state.gear_detail_cache[gear_id]
