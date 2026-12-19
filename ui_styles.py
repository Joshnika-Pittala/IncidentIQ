"""Custom CSS and visual helpers for the IncidentIQ dark navy/blue SaaS UI."""

from __future__ import annotations

import html

from config import SEVERITY_COLORS, STATUS_COLORS

CUSTOM_CSS = """
<style>
    /* Global layout and background */
    .stApp {
        background:
            radial-gradient(circle at 12% 0%, rgba(59, 130, 246, 0.12) 0%, transparent 42%),
            radial-gradient(circle at 88% 8%, rgba(6, 182, 212, 0.08) 0%, transparent 38%),
            #0B1120;
        color: #E2E8F0;
    }

    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
        max-width: 1320px;
    }

    /* Sidebar styling */
    section[data-testid="stSidebar"] {
        background: linear-gradient(180deg, #0D1526 0%, #0A101E 100%);
        border-right: 1px solid #1E293B;
    }
    section[data-testid="stSidebar"] .stRadio > div {
        gap: 0.35rem;
    }
    section[data-testid="stSidebar"] .stRadio label {
        padding: 0.55rem 0.75rem;
        border-radius: 0.6rem;
        border: 1px solid transparent;
        transition: all 0.15s ease;
    }
    section[data-testid="stSidebar"] .stRadio label:hover {
        background: rgba(59, 130, 246, 0.12);
        border-color: rgba(59, 130, 246, 0.25);
    }

    /* Hide default Streamlit footer/decoration spacing cleanly */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}

    /* Brand header */
    .iq-brand {
        display: flex;
        align-items: center;
        gap: 0.7rem;
        padding: 0.25rem 0 0.75rem 0;
        border-bottom: 1px solid #1E293B;
        margin-bottom: 0.9rem;
    }
    .iq-logo {
        width: 38px;
        height: 38px;
        border-radius: 10px;
        background: linear-gradient(135deg, #2563EB 0%, #06B6D4 100%);
        display: flex;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        font-size: 1.05rem;
        color: #FFFFFF;
        box-shadow: 0 4px 16px rgba(37, 99, 235, 0.35);
    }
    .iq-brand-title {
        font-size: 1.2rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        color: #F8FAFC;
        line-height: 1.1;
    }
    .iq-brand-sub {
        font-size: 0.72rem;
        color: #94A3B8;
        margin-top: 0.1rem;
    }

    /* Hero banner */
    .iq-hero {
        background: linear-gradient(135deg, rgba(23, 37, 84, 0.78) 0%, rgba(15, 23, 42, 0.92) 60%, rgba(14, 116, 144, 0.22) 100%);
        border: 1px solid #1E3A5F;
        border-radius: 16px;
        padding: 1.25rem 1.5rem;
        margin-bottom: 1.25rem;
        box-shadow: 0 8px 28px rgba(0, 0, 0, 0.28);
    }
    .iq-hero-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 0.75rem;
    }
    .iq-hero h1 {
        margin: 0;
        font-size: 1.65rem;
        font-weight: 800;
        letter-spacing: -0.02em;
        color: #F8FAFC;
    }
    .iq-hero p {
        margin: 0.25rem 0 0 0;
        color: #94A3B8;
        font-size: 0.92rem;
    }

    /* Status pills */
    .iq-pill {
        display: inline-flex;
        align-items: center;
        gap: 0.35rem;
        padding: 0.22rem 0.65rem;
        border-radius: 999px;
        font-size: 0.74rem;
        font-weight: 600;
        border: 1px solid transparent;
        white-space: nowrap;
    }
    .iq-pill-blue { background: rgba(59, 130, 246, 0.16); color: #93C5FD; border-color: rgba(59, 130, 246, 0.35); }
    .iq-pill-green { background: rgba(16, 185, 129, 0.16); color: #6EE7B7; border-color: rgba(16, 185, 129, 0.35); }
    .iq-pill-amber { background: rgba(245, 158, 11, 0.16); color: #FCD34D; border-color: rgba(245, 158, 11, 0.35); }
    .iq-pill-red { background: rgba(239, 68, 68, 0.16); color: #FCA5A5; border-color: rgba(239, 68, 68, 0.35); }
    .iq-pill-slate { background: rgba(148, 163, 184, 0.14); color: #CBD5E1; border-color: rgba(148, 163, 184, 0.28); }

    /* KPI cards */
    .iq-kpi {
        background: linear-gradient(180deg, #131C31 0%, #0F172A 100%);
        border: 1px solid #1E293B;
        border-radius: 14px;
        padding: 1.05rem 1.15rem;
        position: relative;
        overflow: hidden;
        transition: border-color 0.2s ease, transform 0.2s ease;
    }
    .iq-kpi:hover {
        border-color: #3B82F6;
        transform: translateY(-1px);
    }
    .iq-kpi-accent {
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 3px;
    }
    .iq-kpi-label {
        font-size: 0.78rem;
        text-transform: uppercase;
        letter-spacing: 0.06em;
        color: #94A3B8;
        font-weight: 600;
    }
    .iq-kpi-value {
        font-size: 2rem;
        font-weight: 800;
        color: #F8FAFC;
        line-height: 1.15;
        margin: 0.25rem 0 0.2rem 0;
        font-variant-numeric: tabular-nums;
    }
    .iq-kpi-sub {
        font-size: 0.78rem;
        color: #64748B;
    }

    /* Section cards */
    .iq-card {
        background: linear-gradient(180deg, #111A2E 0%, #0E1627 100%);
        border: 1px solid #1E293B;
        border-radius: 14px;
        padding: 1.1rem 1.25rem;
        margin-bottom: 0.85rem;
    }
    .iq-card-title {
        font-size: 1rem;
        font-weight: 700;
        color: #F1F5F9;
        margin: 0 0 0.45rem 0;
    }
    .iq-card-meta {
        font-size: 0.8rem;
        color: #94A3B8;
        margin-bottom: 0.5rem;
    }

    /* Memory match cards */
    .iq-memory-card {
        background: linear-gradient(135deg, rgba(17, 26, 46, 0.96) 0%, rgba(15, 23, 42, 0.96) 100%);
        border: 1px solid #1E3A5F;
        border-left: 4px solid #3B82F6;
        border-radius: 12px;
        padding: 0.95rem 1.1rem;
        margin-bottom: 0.7rem;
    }
    .iq-score-badge {
        background: rgba(6, 182, 212, 0.16);
        color: #67E8F9;
        border: 1px solid rgba(6, 182, 212, 0.4);
        border-radius: 8px;
        padding: 0.18rem 0.55rem;
        font-size: 0.76rem;
        font-weight: 700;
        font-variant-numeric: tabular-nums;
    }

    /* Analysis step blocks */
    .iq-step {
        background: rgba(15, 23, 42, 0.75);
        border: 1px solid #1E293B;
        border-left: 3px solid #06B6D4;
        border-radius: 10px;
        padding: 0.75rem 0.95rem;
        margin-bottom: 0.55rem;
    }
    .iq-cause {
        background: rgba(15, 23, 42, 0.75);
        border: 1px solid #1E293B;
        border-left: 3px solid #3B82F6;
        border-radius: 10px;
        padding: 0.75rem 0.95rem;
        margin-bottom: 0.55rem;
    }

    /* Sidebar status block */
    .iq-sys-status {
        background: rgba(15, 23, 42, 0.85);
        border: 1px solid #1E293B;
        border-radius: 10px;
        padding: 0.7rem 0.85rem;
        font-size: 0.76rem;
        color: #94A3B8;
        margin-top: 0.5rem;
    }
    .iq-sys-row {
        display: flex;
        justify-content: space-between;
        align-items: center;
        padding: 0.2rem 0;
    }

    /* Buttons */
    .stButton > button {
        border-radius: 9px;
        font-weight: 600;
        border: 1px solid #1E3A5F;
        transition: all 0.15s ease;
    }
    .stButton > button[kind="primary"] {
        background: linear-gradient(135deg, #2563EB 0%, #1D4ED8 100%);
        border-color: #3B82F6;
        color: #FFFFFF;
    }
    .stButton > button[kind="primary"]:hover {
        background: linear-gradient(135deg, #3B82F6 0%, #2563EB 100%);
        box-shadow: 0 4px 16px rgba(59, 130, 246, 0.35);
    }

    /* Tabs */
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.4rem;
        border-bottom: 1px solid #1E293B;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px 8px 0 0;
        padding: 0.5rem 1rem;
        color: #94A3B8;
        font-weight: 600;
    }
    .stTabs [aria-selected="true"] {
        color: #60A5FA !important;
        background: rgba(59, 130, 246, 0.1);
    }

    /* Expanders & inputs */
    div[data-testid="stExpander"] {
        background: #0F172A;
        border: 1px solid #1E293B;
        border-radius: 12px;
    }
    .iq-timeline-item {
        border-left: 2px solid #1E3A5F;
        padding: 0.25rem 0 0.45rem 0.85rem;
        margin-left: 0.35rem;
        font-size: 0.82rem;
    }
</style>
"""


def esc(text: object) -> str:
    """Safely HTML-escape dynamic text before embedding in styled HTML."""
    return html.escape(str(text or ""))


def render_badge(label: str, color_hex: str) -> str:
    """Generate a clean inline HTML badge for severity or status."""
    safe = esc(label)
    return (
        f'<span class="iq-pill" style="background:{color_hex}22;color:{color_hex};'
        f'border-color:{color_hex}55;">{safe}</span>'
    )


def severity_badge(severity: str) -> str:
    return render_badge(severity, SEVERITY_COLORS.get(severity, "#94A3B8"))


def status_badge(status: str) -> str:
    return render_badge(status, STATUS_COLORS.get(status, "#94A3B8"))


def kpi_card_html(label: str, value: str | int, subtext: str, accent: str = "#3B82F6") -> str:
    return (
        f'<div class="iq-kpi">'
        f'<div class="iq-kpi-accent" style="background:{accent};"></div>'
        f'<div class="iq-kpi-label">{esc(label)}</div>'
        f'<div class="iq-kpi-value">{esc(value)}</div>'
        f'<div class="iq-kpi-sub">{esc(subtext)}</div>'
        f'</div>'
    )


def hero_html(title: str, subtitle: str, badges_html: str = "") -> str:
    return (
        f'<div class="iq-hero">'
        f'<div class="iq-hero-row">'
        f'<div><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>'
        f'<div style="display:flex;gap:0.45rem;flex-wrap:wrap;">{badges_html}</div>'
        f'</div>'
        f'</div>'
    )
