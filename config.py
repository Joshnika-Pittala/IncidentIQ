"""Configuration and constants for IncidentIQ."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

APP_NAME = "IncidentIQ"
APP_TAGLINE = "AI-Powered Incident Intelligence & Long-Term Memory"
APP_VERSION = "1.0.0"

DEFAULT_DB_PATH = BASE_DIR / "data" / "incidentiq.db"

CATEGORIES = [
    "Database",
    "Infrastructure",
    "API & Gateway",
    "Authentication",
    "Networking",
    "Messaging & Queues",
    "Performance",
    "Security",
    "Deployment",
    "Other",
]

SEVERITIES = ["Critical", "High", "Medium", "Low"]
STATUSES = ["Open", "Investigating", "Mitigated", "Resolved"]

SEVERITY_ORDER = {"Critical": 4, "High": 3, "Medium": 2, "Low": 1}

SEVERITY_COLORS = {
    "Critical": "#EF4444",
    "High": "#F97316",
    "Medium": "#F59E0B",
    "Low": "#38BDF8",
}

STATUS_COLORS = {
    "Open": "#EF4444",
    "Investigating": "#F59E0B",
    "Mitigated": "#38BDF8",
    "Resolved": "#10B981",
}


def get_database_path() -> Path:
    """Resolve the configured SQLite database path."""
    raw = os.getenv("DATABASE_PATH", "").strip()
    if raw:
        candidate = Path(raw)
        return candidate if candidate.is_absolute() else BASE_DIR / candidate
    return DEFAULT_DB_PATH


def get_groq_api_key() -> str:
    """Return GROQ_API_KEY from environment without hardcoding secrets."""
    key = os.getenv("GROQ_API_KEY", "").strip()
    if key == "your_groq_api_key_here":
        return ""
    return key


def get_groq_model() -> str:
    """Return configured Groq model name."""
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
    return model or "openai/gpt-oss-120b"


def get_hindsight_config() -> dict[str, str]:
    """Return optional Hindsight integration settings."""
    return {
        "api_url": os.getenv("HINDSIGHT_API_URL", "").strip(),
        "api_key": os.getenv("HINDSIGHT_API_KEY", "").strip(),
        "bank_id": os.getenv("HINDSIGHT_BANK_ID", "incidentiq").strip() or "incidentiq",
    }
