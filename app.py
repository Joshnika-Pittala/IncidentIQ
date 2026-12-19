"""IncidentIQ — AI-Powered Incident Management & Long-Term Memory MVP."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from ai_analyzer import analyze_incident, get_groq_status, verify_groq_connection
from config import (
    APP_NAME,
    APP_TAGLINE,
    CATEGORIES,
    SEVERITIES,
    SEVERITY_COLORS,
    STATUS_COLORS,
    STATUSES,
)
from database import IncidentDatabase
from memory_engine import MemoryEngine
from ui_styles import (
    CUSTOM_CSS,
    esc,
    hero_html,
    kpi_card_html,
    render_badge,
    severity_badge,
    status_badge,
)

NAV_PAGES = [
    "Dashboard",
    "Incidents",
    "AI Analyzer",
    "Long-Term Memory",
    "Resolution Center",
]

PLOTLY_BASE_LAYOUT = dict(
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(15,23,42,0.55)",
    font=dict(color="#CBD5E1", family="sans-serif", size=12),
    margin=dict(l=20, r=20, t=38, b=20),
    legend=dict(
        bgcolor="rgba(0,0,0,0)",
        font=dict(color="#CBD5E1", size=11),
    ),
)


@st.cache_resource
def get_services() -> tuple[IncidentDatabase, MemoryEngine]:
    """Initialize SQLite database, seed sample data on first run, and create memory engine."""
    db = IncidentDatabase()
    db.seed_sample_data(force=False)
    memory = MemoryEngine(db)
    return db, memory


def format_ts(iso_str: str | None) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except ValueError:
        return str(iso_str)[:16]


def short_ts(iso_str: str | None) -> str:
    if not iso_str:
        return "—"
    try:
        dt = datetime.fromisoformat(iso_str)
        return dt.strftime("%b %d, %H:%M")
    except ValueError:
        return str(iso_str)[:10]


def navigate_to(page: str, incident_id: int | None = None) -> None:
    """Callback-safe navigation helper."""
    st.session_state["nav_radio"] = page
    if incident_id is not None:
        st.session_state["selected_incident_id"] = int(incident_id)


@st.cache_data(ttl=120, show_spinner=False)
def _cached_groq_check() -> dict[str, Any]:
    """Cached lightweight probe so UI only shows Groq Live when API actually responds."""
    return verify_groq_connection()


def resolve_groq_status() -> dict[str, Any]:
    """Return honest Groq status using the latest actual API call result or cached probe."""
    live_check = st.session_state.get("groq_live_check")
    if live_check is None:
        live_check = _cached_groq_check()
    return get_groq_status(live_check)


def _record_groq_call_outcome(result: dict[str, Any]) -> None:
    source = result.get("analysis_source", "")
    model = result.get("model_used", "")
    if source.startswith("Groq Live"):
        st.session_state["groq_live_check"] = {
            "live": True,
            "model": model,
            "reason": f"Last Groq analysis succeeded with model {model}.",
        }
    elif result.get("error_notice"):
        st.session_state["groq_live_check"] = {
            "live": False,
            "model": model,
            "reason": result["error_notice"],
        }


def render_analysis_result(analysis: dict[str, Any], heading: str | None = None) -> None:
    """Render a structured AI analysis dictionary with dark SaaS cards."""
    source = analysis.get("analysis_source", "AI Analysis")
    is_live_ai = source.startswith("Groq Live") or source.startswith("Gemini AI")
    source_pill = render_badge(source, "#10B981" if is_live_ai else "#F59E0B")

    if heading:
        st.markdown(
            f'<div style="display:flex;justify-content:space-between;align-items:center;margin:0.4rem 0 0.7rem 0;flex-wrap:wrap;gap:0.5rem;">'
            f'<span style="font-size:1.08rem;font-weight:700;color:#F8FAFC;">{esc(heading)}</span>'
            f'{source_pill}</div>',
            unsafe_allow_html=True,
        )
    else:
        st.markdown(source_pill, unsafe_allow_html=True)

    if analysis.get("error_notice"):
        st.warning(analysis["error_notice"])

    st.markdown(
        f'<div class="iq-card">'
        f'<div class="iq-card-title">Clear Explanation</div>'
        f'<div style="color:#E2E8F0;font-size:0.93rem;line-height:1.55;">{esc(analysis.get("summary", ""))}</div>'
        + (
            f'<div style="margin-top:0.65rem;padding-top:0.55rem;border-top:1px solid #1E293B;'
            f'font-size:0.84rem;color:#93C5FD;"><strong>Risk & Impact:</strong> {esc(analysis.get("risk_assessment", ""))}</div>'
            if analysis.get("risk_assessment")
            else ""
        )
        + "</div>",
        unsafe_allow_html=True,
    )

    col_causes, col_steps = st.columns([1, 1.25], gap="medium")

    with col_causes:
        st.markdown("#### Probable Causes")
        causes = analysis.get("probable_causes", [])
        if not causes:
            st.info("No probable causes returned.")
        for c in causes:
            conf = c.get("confidence", "Medium")
            conf_color = {"High": "#EF4444", "Medium": "#F59E0B", "Low": "#38BDF8"}.get(conf, "#94A3B8")
            st.markdown(
                f'<div class="iq-cause">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;margin-bottom:0.25rem;">'
                f'<strong style="color:#F1F5F9;font-size:0.9rem;">{esc(c.get("cause", ""))}</strong>'
                f'{render_badge(f"{conf} conf.", conf_color)}</div>'
                f'<div style="color:#94A3B8;font-size:0.82rem;line-height:1.45;">{esc(c.get("reasoning", ""))}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )

    with col_steps:
        st.markdown("#### Actionable Troubleshooting Steps")
        steps = analysis.get("troubleshooting_steps", [])
        if not steps:
            st.info("No troubleshooting steps returned.")
        for idx, s in enumerate(steps, start=1):
            st.markdown(
                f'<div class="iq-step">'
                f'<div style="color:#67E8F9;font-size:0.8rem;font-weight:700;text-transform:uppercase;letter-spacing:0.04em;">'
                f'{idx}. {esc(s.get("step", f"Step {idx}"))}</div>'
                f'<div style="color:#F1F5F9;font-size:0.88rem;margin:0.2rem 0;line-height:1.45;">{esc(s.get("action", ""))}</div>'
                + (
                    f'<div style="color:#94A3B8;font-size:0.79rem;"><strong>Expected:</strong> {esc(s.get("expected_outcome", ""))}</div>'
                    if s.get("expected_outcome")
                    else ""
                )
                + "</div>",
                unsafe_allow_html=True,
            )

    st.markdown(
        f'<div class="iq-card" style="border-left:4px solid #10B981;">'
        f'<div class="iq-card-title" style="color:#6EE7B7;">Recommended Resolution</div>'
        f'<div style="color:#E2E8F0;font-size:0.9rem;line-height:1.55;white-space:pre-line;">'
        f'{esc(analysis.get("recommended_resolution", ""))}</div></div>',
        unsafe_allow_html=True,
    )

    col_prev, col_mem = st.columns(2, gap="medium")
    with col_prev:
        st.markdown("#### Preventive Measures")
        measures = analysis.get("preventive_measures", [])
        if measures:
            for m in measures:
                st.markdown(f"- {m}")
        else:
            st.caption("No preventive measures specified.")

    with col_mem:
        st.markdown("#### Historical Context Applied")
        refs = analysis.get("memory_context_used", [])
        if refs:
            for r in refs:
                if isinstance(r, dict):
                    st.markdown(
                        f"- **{r.get('incident_key', 'MEM')}** ({r.get('match_percent', 0)}% match) — "
                        f"{r.get('how_applied', r.get('title', ''))}"
                    )
                else:
                    st.markdown(f"- {r}")
        else:
            st.caption("No prior resolved incidents matched closely enough to cite.")


def render_sidebar(db: IncidentDatabase, memory: MemoryEngine) -> str:
    """Render sidebar brand, navigation, system status, and demo reset control."""
    with st.sidebar:
        st.markdown(
            f'<div class="iq-brand">'
            f'<div class="iq-logo">IQ</div>'
            f'<div><div class="iq-brand-title">{APP_NAME}</div>'
            f'<div class="iq-brand-sub">Incident Intelligence MVP</div></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        if "nav_radio" not in st.session_state:
            st.session_state["nav_radio"] = "Dashboard"

        page = st.radio(
            "Navigation",
            NAV_PAGES,
            key="nav_radio",
            label_visibility="collapsed",
        )

        st.markdown("---")

        groq_status = resolve_groq_status()
        mem_status = memory.refresh_status()
        metrics = db.get_dashboard_metrics()

        ai_color = "#10B981" if groq_status["live"] else "#F59E0B"
        ai_text = "Groq Live" if groq_status["live"] else "Fallback"
        mem_color = "#10B981" if mem_status.hindsight_available else "#38BDF8"
        mem_text = "Hindsight" if mem_status.hindsight_available else "SQLite TF-IDF"

        st.markdown(
            f'<div class="iq-sys-status">'
            f'<div style="font-weight:700;color:#CBD5E1;margin-bottom:0.35rem;font-size:0.74rem;'
            f'text-transform:uppercase;letter-spacing:0.06em;">System Status</div>'
            f'<div class="iq-sys-row"><span>SQLite DB</span>'
            f'<span style="color:#10B981;font-weight:600;">● Connected ({metrics["total"]})</span></div>'
            f'<div class="iq-sys-row"><span>Memory Engine</span>'
            f'<span style="color:{mem_color};font-weight:600;">● {mem_text}</span></div>'
            f'<div class="iq-sys-row"><span>Groq API</span>'
            f'<span style="color:{ai_color};font-weight:600;">● {ai_text}</span></div>'
            f'<div class="iq-sys-row"><span>Memory Bank</span>'
            f'<span style="color:#93C5FD;font-weight:600;">{metrics["memory_count"]} resolved</span></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        st.markdown("")
        with st.expander("Demo Data & Settings"):
            st.caption(
                f"Groq model: `{groq_status['model']}`\n\n"
                f"Memory backend: `{mem_status.display_name}`"
            )
            if not groq_status["live"]:
                st.caption("Tip: Set a valid `GROQ_API_KEY` in `.env` for live Groq AI analysis.")
            confirm_reset = st.checkbox("Confirm reset to sample dataset", key="confirm_reset_demo")
            if st.button("Reset Demo Data", disabled=not confirm_reset, width="stretch"):
                count = db.seed_sample_data(force=True)
                st.session_state["selected_incident_id"] = None
                st.session_state["adhoc_analysis"] = None
                st.success(f"Reset database with {count} sample incidents.")
                st.rerun()

    return page


def render_dashboard_page(db: IncidentDatabase, memory: MemoryEngine) -> None:
    metrics = db.get_dashboard_metrics()
    groq_status = resolve_groq_status()
    mem_status = memory.status

    badges = (
        render_badge(f"Memory: {'Hindsight' if mem_status.hindsight_available else 'SQLite Fallback'}", "#38BDF8")
        + render_badge(f"AI: {groq_status['label']}", "#10B981" if groq_status["live"] else "#F59E0B")
    )
    st.markdown(hero_html("Command Dashboard", APP_TAGLINE, badges), unsafe_allow_html=True)

    c1, c2, c3, c4 = st.columns(4, gap="medium")
    with c1:
        st.markdown(
            kpi_card_html("Total Incidents", metrics["total"], f"{metrics['analyses_count']} AI analyses saved", "#3B82F6"),
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            kpi_card_html(
                "Open Incidents",
                metrics["open"],
                f"{metrics['active_critical']} critical active · {metrics['investigating']} investigating",
                "#EF4444",
            ),
            unsafe_allow_html=True,
        )
    with c3:
        st.markdown(
            kpi_card_html(
                "Resolved Incidents",
                metrics["resolved"],
                f"Avg MTTR: {metrics['avg_mttr_hours']} hrs",
                "#10B981",
            ),
            unsafe_allow_html=True,
        )
    with c4:
        st.markdown(
            kpi_card_html(
                "Memory Knowledge Base",
                metrics["memory_count"],
                f"{metrics['total_retrievals']} recalls · {metrics['total_helpful']} helpful votes",
                "#06B6D4",
            ),
            unsafe_allow_html=True,
        )

    st.markdown("")
    all_incidents = db.list_incidents()
    if not all_incidents:
        st.info("No incidents in database yet. Create your first incident in the Incidents tab.")
        return

    df = pd.DataFrame(all_incidents)
    df["created_date"] = pd.to_datetime(df["created_at"], errors="coerce", utc=True).dt.strftime("%Y-%m-%d")

    ch1, ch2 = st.columns([1, 1.35], gap="medium")
    with ch1:
        status_counts = df["status"].value_counts().reindex(STATUSES, fill_value=0).reset_index()
        status_counts.columns = ["Status", "Count"]
        status_counts = status_counts[status_counts["Count"] > 0]
        fig_donut = px.pie(
            status_counts,
            names="Status",
            values="Count",
            hole=0.58,
            color="Status",
            color_discrete_map=STATUS_COLORS,
            title="Incidents by Status",
        )
        fig_donut.update_traces(textposition="outside", textinfo="value+label", marker=dict(line=dict(color="#0B1120", width=2)))
        fig_donut.update_layout(**PLOTLY_BASE_LAYOUT, height=300, showlegend=False)
        st.plotly_chart(fig_donut, width="stretch")

    with ch2:
        cat_sev = df.groupby(["category", "severity"]).size().reset_index(name="count")
        fig_bar = px.bar(
            cat_sev,
            x="category",
            y="count",
            color="severity",
            category_orders={"severity": SEVERITIES},
            color_discrete_map=SEVERITY_COLORS,
            title="Incidents by Category & Severity",
            barmode="stack",
        )
        fig_bar.update_layout(
            **PLOTLY_BASE_LAYOUT,
            height=300,
            xaxis_title="",
            yaxis_title="Incidents",
            xaxis=dict(tickangle=-20, gridcolor="rgba(30,41,59,0.5)"),
            yaxis=dict(gridcolor="rgba(30,41,59,0.5)", dtick=1),
        )
        st.plotly_chart(fig_bar, width="stretch")

    # Trend chart over time
    trend = df.groupby("created_date").size().reset_index(name="count").sort_values("created_date")
    if len(trend) > 1:
        fig_trend = go.Figure()
        fig_trend.add_trace(
            go.Scatter(
                x=trend["created_date"],
                y=trend["count"],
                mode="lines+markers",
                line=dict(color="#3B82F6", width=2.5),
                marker=dict(size=7, color="#06B6D4", line=dict(color="#0B1120", width=1.5)),
                fill="tozeroy",
                fillcolor="rgba(59, 130, 246, 0.14)",
                name="Incidents",
            )
        )
        fig_trend.update_layout(
            **PLOTLY_BASE_LAYOUT,
            title="Incident Volume Trend (by Date)",
            height=230,
            xaxis=dict(gridcolor="rgba(30,41,59,0.45)"),
            yaxis=dict(gridcolor="rgba(30,41,59,0.45)", dtick=1),
        )
        st.plotly_chart(fig_trend, width="stretch")

    # Recent incidents feed with real action buttons
    st.markdown("### Recent Incidents")
    recent = all_incidents[:6]
    for inc in recent:
        c_info, c_act1, c_act2 = st.columns([4.4, 1.05, 1.05], vertical_alignment="center")
        with c_info:
            st.markdown(
                f'<div class="iq-card" style="padding:0.8rem 1rem;margin-bottom:0.45rem;">'
                f'<div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;">'
                f'<div><strong style="color:#60A5FA;font-size:0.82rem;">{esc(inc["incident_key"])}</strong> '
                f'<strong style="color:#F8FAFC;font-size:0.95rem;">{esc(inc["title"])}</strong></div>'
                f'<div style="display:flex;gap:0.35rem;">{severity_badge(inc["severity"])}{status_badge(inc["status"])}</div>'
                f'</div>'
                f'<div class="iq-card-meta" style="margin:0.3rem 0 0 0;">'
                f'{esc(inc["category"])} · Service: <strong>{esc(inc["affected_service"] or "N/A")}</strong> · '
                f'Created {esc(short_ts(inc["created_at"]))}'
                f'</div></div>',
                unsafe_allow_html=True,
            )
        with c_act1:
            st.button(
                "AI Analyze",
                key=f"dash_analyze_{inc['id']}",
                on_click=navigate_to,
                args=("AI Analyzer", inc["id"]),
                width="stretch",
            )
        with c_act2:
            btn_label = "View Fix" if inc["status"] == "Resolved" else "Resolve"
            st.button(
                btn_label,
                key=f"dash_resolve_{inc['id']}",
                on_click=navigate_to,
                args=("Resolution Center", inc["id"]),
                width="stretch",
            )


def render_incidents_page(db: IncidentDatabase) -> None:
    st.markdown(
        hero_html(
            "Incidents & History",
            "Create new incidents, filter historical records, update statuses inline, and audit timelines.",
        ),
        unsafe_allow_html=True,
    )

    tab_create, tab_history = st.tabs(["+ Create Incident", "Incident Directory & History"])

    with tab_create:
        st.markdown("#### Log a New Incident")
        with st.form("create_incident_form", clear_on_submit=True):
            title = st.text_input(
                "Incident Title *",
                placeholder="e.g., PostgreSQL connection pool exhausted on billing-api",
            )
            description = st.text_area(
                "Detailed Description & Symptoms *",
                height=130,
                placeholder="Paste error logs, affected endpoints, latency metrics, recent deployments, or user impact...",
            )
            col1, col2, col3 = st.columns(3)
            with col1:
                category = st.selectbox("Category", CATEGORIES, index=0)
            with col2:
                severity = st.selectbox("Severity", SEVERITIES, index=1)
            with col3:
                affected_service = st.text_input("Affected Service", placeholder="e.g., billing-api")
            tags = st.text_input("Tags (comma-separated)", placeholder="e.g., postgresql, timeout, pool")
            submitted = st.form_submit_button("Create Incident", type="primary")

        if submitted:
            try:
                created = db.create_incident(
                    title=title,
                    description=description,
                    category=category,
                    severity=severity,
                    affected_service=affected_service,
                    tags=tags,
                )
                st.session_state["selected_incident_id"] = created["id"]
                st.success(f"Created **{created['incident_key']}** — {created['title']}")
                st.button(
                    f"Analyze {created['incident_key']} with AI & Memory →",
                    type="primary",
                    on_click=navigate_to,
                    args=("AI Analyzer", created["id"]),
                    key="post_create_analyze",
                )
            except ValueError as exc:
                st.error(str(exc))

    with tab_history:
        f1, f2, f3, f4 = st.columns([2.2, 1, 1, 1.2])
        with f1:
            search = st.text_input("Search", placeholder="Search key, title, service, tag...", label_visibility="collapsed")
        with f2:
            status_filter = st.selectbox("Status", ["All"] + STATUSES, label_visibility="collapsed")
        with f3:
            severity_filter = st.selectbox("Severity", ["All"] + SEVERITIES, label_visibility="collapsed")
        with f4:
            category_filter = st.selectbox("Category", ["All"] + CATEGORIES, label_visibility="collapsed")

        incidents = db.list_incidents(
            status=status_filter,
            severity=severity_filter,
            category=category_filter,
            search=search,
        )
        st.caption(f"Showing **{len(incidents)}** incident(s)")

        if not incidents:
            st.info("No incidents match the current filters.")
            return

        for inc in incidents:
            header = f"{inc['incident_key']}  |  {inc['title']}  [{inc['severity']} · {inc['status']}]"
            with st.expander(header, expanded=False):
                st.markdown(
                    f'<div style="display:flex;gap:0.4rem;flex-wrap:wrap;margin-bottom:0.55rem;">'
                    f'{severity_badge(inc["severity"])}'
                    f'{status_badge(inc["status"])}'
                    f'{render_badge(inc["category"], "#3B82F6")}'
                    + (
                        render_badge(f"Service: {inc['affected_service']}", "#06B6D4")
                        if inc["affected_service"]
                        else ""
                    )
                    + "</div>",
                    unsafe_allow_html=True,
                )
                st.write(inc["description"])
                if inc["tags"]:
                    st.caption(f"**Tags:** {inc['tags']}")
                st.caption(
                    f"Created: {format_ts(inc['created_at'])} · Updated: {format_ts(inc['updated_at'])}"
                    + (f" · Resolved: {format_ts(inc['resolved_at'])}" if inc.get("resolved_at") else "")
                )

                if inc.get("root_cause") or inc.get("resolution_notes"):
                    st.markdown(
                        f'<div class="iq-card" style="border-left:3px solid #10B981;margin-top:0.5rem;">'
                        f'<div style="color:#6EE7B7;font-weight:700;font-size:0.84rem;margin-bottom:0.25rem;">Recorded Resolution</div>'
                        + (f'<div style="font-size:0.84rem;color:#CBD5E1;margin-bottom:0.35rem;"><strong>Root Cause:</strong> {esc(inc["root_cause"])}</div>' if inc.get("root_cause") else "")
                        + (f'<div style="font-size:0.84rem;color:#E2E8F0;white-space:pre-line;">{esc(inc["resolution_notes"])}</div>' if inc.get("resolution_notes") else "")
                        + "</div>",
                        unsafe_allow_html=True,
                    )

                st.markdown("---")
                ac1, ac2, ac3, ac4 = st.columns([1.4, 1, 1.1, 1.1], vertical_alignment="bottom")
                with ac1:
                    curr_idx = STATUSES.index(inc["status"]) if inc["status"] in STATUSES else 0
                    new_status = st.selectbox(
                        "Update Status",
                        STATUSES,
                        index=curr_idx,
                        key=f"status_sel_{inc['id']}",
                    )
                with ac2:
                    if st.button("Save Status", key=f"save_status_{inc['id']}", width="stretch"):
                        db.update_status(inc["id"], new_status)
                        st.success(f"Updated to {new_status}")
                        st.rerun()
                with ac3:
                    st.button(
                        "AI Analyze",
                        key=f"inc_analyze_{inc['id']}",
                        on_click=navigate_to,
                        args=("AI Analyzer", inc["id"]),
                        width="stretch",
                    )
                with ac4:
                    st.button(
                        "Resolution",
                        key=f"inc_resolve_{inc['id']}",
                        on_click=navigate_to,
                        args=("Resolution Center", inc["id"]),
                        width="stretch",
                    )

                # Timeline
                events = db.get_incident_events(inc["id"])
                if events:
                    st.markdown("**Activity Timeline**")
                    for ev in events[:6]:
                        st.markdown(
                            f'<div class="iq-timeline-item">'
                            f'<span style="color:#64748B;">{esc(short_ts(ev["created_at"]))}</span> — '
                            f'<span style="color:#CBD5E1;">{esc(ev["message"])}</span></div>',
                            unsafe_allow_html=True,
                        )

                # Delete with safe confirmation
                del_col1, del_col2 = st.columns([3, 1.2])
                with del_col2:
                    confirm_del = st.checkbox("Confirm delete", key=f"confirm_del_{inc['id']}")
                    if st.button("Delete Incident", key=f"del_{inc['id']}", disabled=not confirm_del, width="stretch"):
                        db.delete_incident(inc["id"])
                        if st.session_state.get("selected_incident_id") == inc["id"]:
                            st.session_state["selected_incident_id"] = None
                        st.warning(f"Deleted {inc['incident_key']}.")
                        st.rerun()


def render_memory_matches(
    db: IncidentDatabase,
    matches: list[dict[str, Any]],
    key_prefix: str,
) -> None:
    """Display retrieved historical incidents with Helpful/Not Helpful learning feedback."""
    if not matches:
        st.info("No similar resolved incidents found in long-term memory yet.")
        return

    for m in matches:
        eff_pct = int(round(float(m.get("effectiveness_score", 0.75)) * 100))
        reasons = " · ".join(m.get("match_reasons", [])[:3])
        mem_source = m.get("memory_source", "SQLite Fallback")
        mem_source_color = "#10B981" if mem_source == "Hindsight" else "#38BDF8"
        st.markdown(
            f'<div class="iq-memory-card">'
            f'<div style="display:flex;justify-content:space-between;align-items:flex-start;gap:0.6rem;flex-wrap:wrap;">'
            f'<div><strong style="color:#60A5FA;">{esc(m["incident_key"])}</strong> '
            f'<strong style="color:#F8FAFC;font-size:0.96rem;">{esc(m["title"])}</strong></div>'
            f'<div style="display:flex;gap:0.35rem;align-items:center;">'
            f'{render_badge(mem_source, mem_source_color)}'
            f'<span class="iq-score-badge">{m["match_percent"]}% Match</span>'
            f'</div>'
            f'</div>'
            f'<div style="margin:0.35rem 0;display:flex;gap:0.35rem;flex-wrap:wrap;">'
            f'{render_badge(m["category"], "#3B82F6")}'
            f'{severity_badge(m["severity"])}'
            f'{render_badge(f"Effectiveness {eff_pct}%", "#10B981")}'
            + (render_badge(f"Service: {m['affected_service']}", "#06B6D4") if m.get("affected_service") else "")
            + f'</div>'
            + (f'<div style="font-size:0.78rem;color:#93C5FD;margin-bottom:0.35rem;">{esc(reasons)}</div>' if reasons else "")
            + (
                f'<div style="font-size:0.84rem;color:#CBD5E1;margin-bottom:0.3rem;">'
                f'<strong>Root Cause:</strong> {esc(m["root_cause"])}</div>'
                if m.get("root_cause")
                else ""
            )
            + f'<div style="font-size:0.83rem;color:#E2E8F0;white-space:pre-line;background:rgba(11,17,32,0.55);'
            f'padding:0.55rem 0.7rem;border-radius:8px;border:1px solid #1E293B;">'
            f'<strong style="color:#6EE7B7;">Verified Resolution:</strong>\n{esc(m.get("resolution_notes", "N/A"))}</div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if m.get("incident_id") is not None:
            fb1, fb2, fb3 = st.columns([1.15, 1.35, 3.5])
            with fb1:
                if st.button("Helpful 👍", key=f"{key_prefix}_up_{m['incident_id']}", width="stretch"):
                    updated = db.record_memory_feedback(m["incident_id"], helpful=True)
                    if updated:
                        st.toast(f"Learned! {m['incident_key']} score updated to {int(updated['effectiveness_score']*100)}%.")
                        st.rerun()
            with fb2:
                if st.button("Not Helpful 👎", key=f"{key_prefix}_dn_{m['incident_id']}", width="stretch"):
                    updated = db.record_memory_feedback(m["incident_id"], helpful=False)
                    if updated:
                        st.toast(f"Feedback recorded for {m['incident_key']}.")
                        st.rerun()
            with fb3:
                st.caption(
                    f"Source: {mem_source} · Recalled {m.get('retrieval_count', 0)}× · "
                    f"{m.get('helpful_votes', 0)} helpful / {m.get('not_helpful_votes', 0)} not helpful"
                )
        else:
            st.caption(f"Source: {mem_source} (cloud memory bank: `{m.get('hindsight_bank_id', '')}`)")


def render_ai_analyzer_page(db: IncidentDatabase, memory: MemoryEngine) -> None:
    groq_status = resolve_groq_status()
    st.markdown(
        hero_html(
            "AI Incident Analyzer",
            "Context-aware root-cause diagnosis powered by Groq API and historical long-term memory.",
            render_badge(f"AI: {groq_status['label']}", "#10B981" if groq_status["live"] else "#F59E0B"),
        ),
        unsafe_allow_html=True,
    )

    if not groq_status["live"]:
        st.info(
            f"**{groq_status['label']}:** {groq_status['detail']} "
            "You can still test full historical memory retrieval and structured fallback analysis right now."
        )

    tab_saved, tab_adhoc = st.tabs(["Analyze Saved Incident", "Ad-Hoc Incident Draft"])

    with tab_saved:
        incidents = db.list_incidents()
        if not incidents:
            st.info("No saved incidents found. Create one first or use the Ad-Hoc tab.")
        else:
            # Prefer open/investigating incident by default if none selected
            id_list = [i["id"] for i in incidents]
            default_id = st.session_state.get("selected_incident_id")
            if default_id not in id_list:
                active = [i for i in incidents if i["status"] != "Resolved"]
                default_id = active[0]["id"] if active else id_list[0]
            default_idx = id_list.index(default_id)

            label_map = {
                i["id"]: f"{i['incident_key']} — {i['title']} [{i['severity']} · {i['status']}]"
                for i in incidents
            }
            selected_id = st.selectbox(
                "Select Incident to Analyze",
                options=id_list,
                index=default_idx,
                format_func=lambda x: label_map[x],
            )
            st.session_state["selected_incident_id"] = selected_id
            inc = db.get_incident(selected_id)

            if inc:
                st.markdown(
                    f'<div class="iq-card">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">'
                    f'<div class="iq-card-title" style="margin:0;">{esc(inc["incident_key"])} — {esc(inc["title"])}</div>'
                    f'<div style="display:flex;gap:0.35rem;">{severity_badge(inc["severity"])}{status_badge(inc["status"])}</div>'
                    f'</div>'
                    f'<div class="iq-card-meta" style="margin-top:0.3rem;">Category: <strong>{esc(inc["category"])}</strong> · '
                    f'Service: <strong>{esc(inc["affected_service"] or "N/A")}</strong> · '
                    f'Tags: {esc(inc["tags"] or "None")}</div>'
                    f'<div style="color:#E2E8F0;font-size:0.9rem;line-height:1.5;">{esc(inc["description"])}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                # Retrieve matching historical resolved incidents from long-term memory
                matches = memory.retrieve_similar(
                    title=inc["title"],
                    description=inc["description"],
                    category=inc["category"],
                    severity=inc["severity"],
                    affected_service=inc["affected_service"],
                    tags=inc["tags"],
                    exclude_incident_id=inc["id"],
                    top_k=3,
                    record_retrieval=False,
                )

                act_col1, act_col2 = st.columns([1.4, 3.6], vertical_alignment="center")
                with act_col1:
                    run_clicked = st.button("Run AI Analysis", type="primary", width="stretch", key="run_ai_saved")
                with act_col2:
                    st.caption(
                        f"Long-term memory found **{len(matches)}** similar resolved incident(s) to supply as context."
                    )

                if run_clicked:
                    with st.spinner("Retrieving historical memory and generating diagnosis..."):
                        tracked_matches = memory.retrieve_similar(
                            title=inc["title"],
                            description=inc["description"],
                            category=inc["category"],
                            severity=inc["severity"],
                            affected_service=inc["affected_service"],
                            tags=inc["tags"],
                            exclude_incident_id=inc["id"],
                            top_k=3,
                            record_retrieval=True,
                        )
                        ctx = memory.format_memory_context_for_prompt(tracked_matches)
                        result = analyze_incident(
                            title=inc["title"],
                            description=inc["description"],
                            category=inc["category"],
                            severity=inc["severity"],
                            affected_service=inc["affected_service"],
                            tags=inc["tags"],
                            similar_incidents=tracked_matches,
                            formatted_memory_context=ctx,
                        )
                        _record_groq_call_outcome(result)
                        db.save_ai_analysis(inc["id"], inc["title"], inc["description"], result)
                        matches = tracked_matches
                    st.success("Analysis completed and saved to incident history!")

                st.markdown("---")
                saved_analyses = db.get_incident_analyses(inc["id"])
                if saved_analyses:
                    latest = saved_analyses[0]
                    render_analysis_result(latest, heading=f"Latest Analysis ({short_ts(latest['created_at'])})")
                    if len(saved_analyses) > 1:
                        with st.expander(f"Previous Analyses ({len(saved_analyses) - 1})"):
                            for prev in saved_analyses[1:]:
                                st.markdown(f"**{format_ts(prev['created_at'])}** · `{prev['analysis_source']}`")
                                st.write(prev["summary"])
                                st.markdown("---")
                else:
                    st.info("Click **Run AI Analysis** above to generate a diagnosis using Groq AI and historical memory.")

                st.markdown("---")
                src_label = memory.last_retrieval_source
                src_color = "#10B981" if src_label == "Hindsight" else "#38BDF8"
                st.markdown(
                    f'<div style="display:flex;align-items:center;gap:0.6rem;flex-wrap:wrap;margin-bottom:0.35rem;">'
                    f'<h3 style="margin:0;">Similar Historical Incidents ({len(matches)})</h3>'
                    f'{render_badge(f"Source: {src_label}", src_color)}</div>',
                    unsafe_allow_html=True,
                )
                if memory.last_retrieval_note:
                    st.caption(memory.last_retrieval_note)
                st.caption("Rate recalled resolutions to help IncidentIQ rank proven fixes higher over time.")
                render_memory_matches(db, matches, key_prefix=f"ai_mem_{inc['id']}")

    with tab_adhoc:
        st.markdown("#### Quick Ad-Hoc Diagnosis (without saving first)")
        with st.form("adhoc_analysis_form"):
            a_title = st.text_input("Title", placeholder="e.g., High 502 errors on API gateway after deployment")
            a_desc = st.text_area(
                "Symptoms / Logs",
                height=115,
                placeholder="Describe the incident or paste error logs...",
            )
            c1, c2, c3 = st.columns(3)
            with c1:
                a_cat = st.selectbox("Category", CATEGORIES, key="adhoc_cat")
            with c2:
                a_sev = st.selectbox("Severity", SEVERITIES, index=1, key="adhoc_sev")
            with c3:
                a_svc = st.text_input("Affected Service", placeholder="e.g., gateway-service", key="adhoc_svc")
            a_submit = st.form_submit_button("Analyze Draft", type="primary")

        if a_submit:
            if not a_title.strip() or not a_desc.strip():
                st.error("Please enter both a title and description.")
            else:
                with st.spinner("Searching memory and analyzing draft..."):
                    adhoc_matches = memory.retrieve_similar(
                        title=a_title,
                        description=a_desc,
                        category=a_cat,
                        severity=a_sev,
                        affected_service=a_svc,
                        top_k=3,
                        record_retrieval=True,
                    )
                    ctx = memory.format_memory_context_for_prompt(adhoc_matches)
                    adhoc_res = analyze_incident(
                        title=a_title,
                        description=a_desc,
                        category=a_cat,
                        severity=a_sev,
                        affected_service=a_svc,
                        tags="",
                        similar_incidents=adhoc_matches,
                        formatted_memory_context=ctx,
                    )
                    _record_groq_call_outcome(adhoc_res)
                    db.save_ai_analysis(None, a_title, a_desc, adhoc_res)
                    st.session_state["adhoc_analysis"] = adhoc_res
                    st.session_state["adhoc_matches"] = adhoc_matches
                    st.session_state["adhoc_source"] = memory.last_retrieval_source
                    st.session_state["adhoc_source_note"] = memory.last_retrieval_note

        if st.session_state.get("adhoc_analysis"):
            render_analysis_result(st.session_state["adhoc_analysis"], heading="Ad-Hoc Analysis Result")
            st.markdown("---")
            a_src = st.session_state.get("adhoc_source", "SQLite Fallback")
            a_col = "#10B981" if a_src == "Hindsight" else "#38BDF8"
            st.markdown(
                f'<div style="display:flex;align-items:center;gap:0.6rem;flex-wrap:wrap;margin-bottom:0.35rem;">'
                f'<h3 style="margin:0;">Matched Historical Incidents</h3>'
                f'{render_badge(f"Source: {a_src}", a_col)}</div>',
                unsafe_allow_html=True,
            )
            if st.session_state.get("adhoc_source_note"):
                st.caption(st.session_state["adhoc_source_note"])
            render_memory_matches(db, st.session_state.get("adhoc_matches", []), key_prefix="adhoc_mem")


def render_memory_page(db: IncidentDatabase, memory: MemoryEngine) -> None:
    status = memory.refresh_status()
    badge_color = "#10B981" if status.hindsight_available else "#38BDF8"
    st.markdown(
        hero_html(
            "Long-Term Memory",
            "Retrieve similar historical resolutions and learn from real-world operator feedback.",
            render_badge(status.display_name, badge_color),
        ),
        unsafe_allow_html=True,
    )

    if status.hindsight_available:
        remote_info = (
            f" · Remote memories in bank: **{status.remote_memory_count}**"
            if status.remote_memory_count is not None
            else ""
        )
        st.success(f"**{status.display_name}:** {status.reason}{remote_info}")
    else:
        st.info(
            f"**Transparent Fallback Active — {status.display_name}**\n\n"
            f"{status.reason}  \n"
            f"**Retrieval Engine:** {status.similarity_method} + Category/Service/Severity Weighting + Feedback Learning."
        )

    st.markdown("### Live Similarity Search")
    sc1, sc2 = st.columns([3.8, 1.2])
    with sc1:
        query = st.text_input(
            "Search historical memory",
            placeholder="Try: 'Redis ReadTimeoutError evictions', 'too many clients postgres', or 'OOMKilled exit code 137'",
            label_visibility="collapsed",
        )
    with sc2:
        cat_hint = st.selectbox("Category filter", ["All"] + CATEGORIES, label_visibility="collapsed")

    if query.strip():
        matches = memory.retrieve_similar(
            title=query,
            description=query,
            category="" if cat_hint == "All" else cat_hint,
            top_k=5,
            min_score=0.04,
            record_retrieval=False,
        )
        src_badge = render_badge(
            f"Source: {memory.last_retrieval_source}",
            "#10B981" if memory.last_retrieval_source == "Hindsight" else "#38BDF8",
        )
        st.markdown(
            f'Found <strong>{len(matches)}</strong> relevant historical resolution(s) for <code>{esc(query)}</code> '
            f'{src_badge}',
            unsafe_allow_html=True,
        )
        if memory.last_retrieval_note:
            st.caption(memory.last_retrieval_note)
        render_memory_matches(db, matches, key_prefix="mem_search")
        st.markdown("---")

    entries = db.get_memory_entries()
    metrics = db.get_dashboard_metrics()

    mc1, mc2, mc3, mc4 = st.columns(4)
    with mc1:
        st.markdown(
            kpi_card_html("Indexed Resolutions", len(entries), "Available for AI context", "#06B6D4"),
            unsafe_allow_html=True,
        )
    with mc2:
        st.markdown(
            kpi_card_html("Total Recalls", metrics["total_retrievals"], "Times injected into analysis", "#3B82F6"),
            unsafe_allow_html=True,
        )
    with mc3:
        st.markdown(
            kpi_card_html("Helpful Votes", metrics["total_helpful"], "Verified resolution feedback", "#10B981"),
            unsafe_allow_html=True,
        )
    with mc4:
        avg_eff = int(round(metrics["avg_effectiveness"] * 100)) if entries else 0
        st.markdown(
            kpi_card_html("Avg Effectiveness", f"{avg_eff}%", "Bayesian-smoothed score", "#F59E0B"),
            unsafe_allow_html=True,
        )

    st.markdown("")
    hdr_col, btn_sync_col, btn_col = st.columns([3.1, 1.5, 1.2], vertical_alignment="center")
    with hdr_col:
        st.markdown("### Indexed Memory Bank")
    with btn_sync_col:
        if st.button(
            "Sync to Hindsight",
            width="stretch",
            disabled=not status.hindsight_available,
            help="Retain all resolved SQLite incidents into the existing Hindsight memory bank.",
        ):
            with st.spinner("Syncing resolved incidents to Hindsight..."):
                sync_res = memory.sync_resolved_incidents()
            if sync_res["failed"] == 0:
                st.success(f"Retained {sync_res['synced']} resolved incident(s) in Hindsight bank '{status.bank_id}'.")
            else:
                st.warning(
                    f"Retained {sync_res['synced']}/{sync_res['total']} incident(s); "
                    f"{sync_res['failed']} failed ({'; '.join(sync_res['errors'])})."
                )
            st.rerun()
    with btn_col:
        if st.button("Rebuild Index", width="stretch"):
            rebuilt = db.rebuild_memory_index()
            st.success(f"Re-indexed {rebuilt} resolved incident(s) in SQLite.")
            st.rerun()

    if not entries:
        st.info("Resolve incidents with notes in the Resolution Center to populate long-term memory.")
        return

    df_mem = pd.DataFrame(
        [
            {
                "Key": e["incident_key"],
                "Title": e["title"],
                "Category": e["category"],
                "Service": e["affected_service"] or "—",
                "Severity": e["severity"],
                "Recalls": e["retrieval_count"],
                "Helpful": e["helpful_votes"],
                "Not Helpful": e["not_helpful_votes"],
                "Effectiveness %": int(round(e["effectiveness_score"] * 100)),
                "Resolved": short_ts(e.get("resolved_at")),
            }
            for e in entries
        ]
    )
    st.dataframe(df_mem, width="stretch", hide_index=True)

    # Category coverage chart
    cat_df = df_mem.groupby("Category").agg(
        Memories=("Key", "count"),
        AvgEffectiveness=("Effectiveness %", "mean"),
    ).reset_index()
    fig_mem = px.bar(
        cat_df,
        x="Category",
        y="Memories",
        color="AvgEffectiveness",
        color_continuous_scale=["#1D4ED8", "#06B6D4", "#10B981"],
        title="Learned Memory Coverage by Category",
    )
    fig_mem.update_layout(
        **PLOTLY_BASE_LAYOUT,
        height=270,
        xaxis_title="",
        yaxis_title="Resolved Memories",
        yaxis=dict(dtick=1, gridcolor="rgba(30,41,59,0.5)"),
        coloraxis_colorbar=dict(title="Eff. %"),
    )
    st.plotly_chart(fig_mem, width="stretch")


def render_resolution_page(db: IncidentDatabase, memory: MemoryEngine) -> None:
    st.markdown(
        hero_html(
            "Resolution Center",
            "Document root causes and verified fixes. Resolved incidents are instantly indexed into long-term memory.",
        ),
        unsafe_allow_html=True,
    )

    all_incidents = db.list_incidents()
    if not all_incidents:
        st.info("No incidents available yet.")
        return

    open_list = [i for i in all_incidents if i["status"] != "Resolved"]
    resolved_list = [i for i in all_incidents if i["status"] == "Resolved"]

    tab_resolve, tab_edit = st.tabs(
        [f"Resolve Active ({len(open_list)})", f"Resolved Archive ({len(resolved_list)})"]
    )

    with tab_resolve:
        if not open_list:
            st.success("All incidents are resolved! Nice work.")
        else:
            id_list = [i["id"] for i in open_list]
            sel_id = st.session_state.get("selected_incident_id")
            default_idx = id_list.index(sel_id) if sel_id in id_list else 0
            label_map = {
                i["id"]: f"{i['incident_key']} — {i['title']} [{i['severity']} · {i['status']}]"
                for i in open_list
            }
            chosen_id = st.selectbox(
                "Select Active Incident",
                options=id_list,
                index=default_idx,
                format_func=lambda x: label_map[x],
            )
            inc = db.get_incident(chosen_id)
            if inc:
                st.markdown(
                    f'<div class="iq-card">'
                    f'<div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">'
                    f'<div class="iq-card-title" style="margin:0;">{esc(inc["incident_key"])} — {esc(inc["title"])}</div>'
                    f'<div style="display:flex;gap:0.35rem;">{severity_badge(inc["severity"])}{status_badge(inc["status"])}</div>'
                    f'</div>'
                    f'<div style="color:#CBD5E1;font-size:0.88rem;margin-top:0.45rem;">{esc(inc["description"])}</div>'
                    f'</div>',
                    unsafe_allow_html=True,
                )

                with st.form(f"resolve_form_{inc['id']}"):
                    root_cause = st.text_area(
                        "Root Cause",
                        value=inc.get("root_cause", ""),
                        height=90,
                        placeholder="Summarize the confirmed underlying root cause...",
                    )
                    resolution_notes = st.text_area(
                        "Resolution Notes (Steps That Fixed It) *",
                        value=inc.get("resolution_notes", ""),
                        height=150,
                        placeholder="1. Immediate mitigation applied\n2. Permanent fix deployed\n3. Verification check",
                    )
                    preventive = st.text_area(
                        "Preventive Actions / Follow-Up",
                        value=inc.get("preventive_actions", ""),
                        height=80,
                        placeholder="Alerts, runbooks, guardrails, or refactors to prevent recurrence...",
                    )
                    tags = st.text_input("Tags (comma-separated)", value=inc.get("tags", ""))
                    c_btn1, c_btn2 = st.columns(2)
                    with c_btn1:
                        mark_resolved = st.form_submit_button("Mark Resolved & Save to Memory", type="primary", width="stretch")
                    with c_btn2:
                        save_draft = st.form_submit_button("Save Draft Notes Only", width="stretch")

                if mark_resolved or save_draft:
                    try:
                        updated = db.save_resolution(
                            incident_id=inc["id"],
                            root_cause=root_cause,
                            resolution_notes=resolution_notes,
                            preventive_actions=preventive,
                            tags=tags,
                            mark_resolved=bool(mark_resolved),
                        )
                        if mark_resolved:
                            retain_res = memory.retain_incident(updated)
                            if retain_res.get("ok"):
                                st.success(
                                    f"**{updated['incident_key']}** marked **Resolved**, indexed in SQLite, "
                                    f"and retained in Hindsight bank `{retain_res['bank_id']}`!"
                                )
                            else:
                                st.success(
                                    f"**{updated['incident_key']}** marked **Resolved** and indexed in SQLite memory."
                                )
                                st.warning(
                                    f"Hindsight retain skipped/failed ({retain_res.get('error', 'unavailable')}). "
                                    "SQLite fallback remains active."
                                )
                        else:
                            st.success(f"Draft resolution notes saved for **{updated['incident_key']}**.")
                        st.rerun()
                    except ValueError as exc:
                        st.error(str(exc))

    with tab_edit:
        if not resolved_list:
            st.info("No resolved incidents yet.")
        else:
            for inc in resolved_list:
                with st.expander(f"{inc['incident_key']} — {inc['title']} (Resolved {short_ts(inc.get('resolved_at'))})"):
                    with st.form(f"edit_res_{inc['id']}"):
                        rc = st.text_area("Root Cause", value=inc.get("root_cause", ""), height=80, key=f"rc_{inc['id']}")
                        rn = st.text_area("Resolution Notes", value=inc.get("resolution_notes", ""), height=130, key=f"rn_{inc['id']}")
                        pa = st.text_area("Preventive Actions", value=inc.get("preventive_actions", ""), height=75, key=f"pa_{inc['id']}")
                        tg = st.text_input("Tags", value=inc.get("tags", ""), key=f"tg_{inc['id']}")
                        col_s, col_r = st.columns(2)
                        with col_s:
                            save_upd = st.form_submit_button("Update & Refresh Memory", type="primary", width="stretch")
                        with col_r:
                            reopen = st.form_submit_button("Reopen Incident", width="stretch")

                    if save_upd:
                        try:
                            updated = db.save_resolution(inc["id"], rc, rn, pa, tags=tg, mark_resolved=True)
                            retain_res = memory.retain_incident(updated)
                            if retain_res.get("ok"):
                                st.success(
                                    f"Updated {inc['incident_key']} in SQLite and Hindsight bank `{retain_res['bank_id']}`."
                                )
                            else:
                                st.success(f"Updated resolution & SQLite memory index for {inc['incident_key']}.")
                                st.warning(f"Hindsight retain skipped/failed ({retain_res.get('error', 'unavailable')}).")
                            st.rerun()
                        except ValueError as exc:
                            st.error(str(exc))
                    if reopen:
                        db.update_status(inc["id"], "Open")
                        st.warning(f"Reopened {inc['incident_key']}.")
                        st.rerun()


def main() -> None:
    st.set_page_config(
        page_title=f"{APP_NAME} — AI Incident Intelligence",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

    db, memory = get_services()
    page = render_sidebar(db, memory)

    if page == "Dashboard":
        render_dashboard_page(db, memory)
    elif page == "Incidents":
        render_incidents_page(db)
    elif page == "AI Analyzer":
        render_ai_analyzer_page(db, memory)
    elif page == "Long-Term Memory":
        render_memory_page(db, memory)
    elif page == "Resolution Center":
        render_resolution_page(db, memory)


if __name__ == "__main__":
    main()
