"""SQLite database layer for IncidentIQ."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Generator

from config import get_database_path
from sample_data import SAMPLE_INCIDENTS


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def build_searchable_text(incident: dict[str, Any]) -> str:
    """Combine key incident fields for long-term memory indexing."""
    parts = [
        incident.get("title", ""),
        incident.get("description", ""),
        incident.get("category", ""),
        incident.get("affected_service", ""),
        str(incident.get("tags", "")).replace(",", " "),
        incident.get("root_cause", ""),
        incident.get("resolution_notes", ""),
        incident.get("preventive_actions", ""),
    ]
    return " ".join(p.strip() for p in parts if p and str(p).strip())


class IncidentDatabase:
    """Manages SQLite persistence for incidents, memory entries, AI analyses, and events."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else get_database_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_schema(self) -> None:
        """Create tables and indexes if they do not exist."""
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_key TEXT UNIQUE NOT NULL,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Open',
                    affected_service TEXT NOT NULL DEFAULT '',
                    tags TEXT NOT NULL DEFAULT '',
                    root_cause TEXT NOT NULL DEFAULT '',
                    resolution_notes TEXT NOT NULL DEFAULT '',
                    preventive_actions TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    resolved_at TEXT
                );

                CREATE TABLE IF NOT EXISTS memory_entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER UNIQUE NOT NULL,
                    searchable_text TEXT NOT NULL,
                    summary_text TEXT NOT NULL,
                    resolution_summary TEXT NOT NULL,
                    retrieval_count INTEGER NOT NULL DEFAULT 0,
                    helpful_votes INTEGER NOT NULL DEFAULT 0,
                    not_helpful_votes INTEGER NOT NULL DEFAULT 0,
                    effectiveness_score REAL NOT NULL DEFAULT 0.75,
                    indexed_at TEXT NOT NULL,
                    FOREIGN KEY (incident_id) REFERENCES incidents (id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS ai_analyses (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER,
                    query_title TEXT NOT NULL DEFAULT '',
                    query_description TEXT NOT NULL DEFAULT '',
                    model_used TEXT NOT NULL,
                    analysis_source TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    probable_causes_json TEXT NOT NULL,
                    troubleshooting_steps_json TEXT NOT NULL,
                    recommended_resolution TEXT NOT NULL,
                    preventive_measures_json TEXT NOT NULL,
                    risk_assessment TEXT NOT NULL DEFAULT '',
                    memory_context_json TEXT NOT NULL,
                    error_notice TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (incident_id) REFERENCES incidents (id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS incident_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    incident_id INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (incident_id) REFERENCES incidents (id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_incidents_status ON incidents(status);
                CREATE INDEX IF NOT EXISTS idx_incidents_severity ON incidents(severity);
                CREATE INDEX IF NOT EXISTS idx_incidents_category ON incidents(category);
                CREATE INDEX IF NOT EXISTS idx_incidents_created_at ON incidents(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_events_incident ON incident_events(incident_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_analyses_incident ON ai_analyses(incident_id, created_at DESC);
                """
            )

    def _next_incident_key(self, conn: sqlite3.Connection) -> str:
        row = conn.execute("SELECT COALESCE(MAX(id), 0) AS max_id FROM incidents").fetchone()
        next_num = int(row["max_id"]) + 1001
        return f"INC-{next_num}"

    def _compute_effectiveness(self, helpful: int, not_helpful: int) -> float:
        """Bayesian-smoothed effectiveness score in [0.1, 1.0]."""
        prior_pos = 3.0
        prior_total = 4.0
        score = (prior_pos + helpful) / (prior_total + helpful + not_helpful)
        return round(max(0.1, min(1.0, score)), 3)

    def _upsert_memory_entry(
        self,
        conn: sqlite3.Connection,
        incident_id: int,
        retrieval_count: int | None = None,
        helpful_votes: int | None = None,
        not_helpful_votes: int | None = None,
    ) -> None:
        row = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
        if not row:
            return
        inc = dict(row)
        if inc["status"] != "Resolved" or not (inc["resolution_notes"].strip() or inc["root_cause"].strip()):
            return

        existing = conn.execute(
            "SELECT retrieval_count, helpful_votes, not_helpful_votes FROM memory_entries WHERE incident_id = ?",
            (incident_id,),
        ).fetchone()

        r_count = retrieval_count if retrieval_count is not None else (existing["retrieval_count"] if existing else 0)
        h_votes = helpful_votes if helpful_votes is not None else (existing["helpful_votes"] if existing else 0)
        nh_votes = (
            not_helpful_votes
            if not_helpful_votes is not None
            else (existing["not_helpful_votes"] if existing else 0)
        )
        eff = self._compute_effectiveness(h_votes, nh_votes)

        searchable = build_searchable_text(inc)
        summary_text = f"{inc['title']} | Service: {inc['affected_service'] or 'N/A'} | Category: {inc['category']}"
        resolution_summary = (inc["resolution_notes"] or inc["root_cause"]).strip()[:600]
        now = utc_now_iso()

        conn.execute(
            """
            INSERT INTO memory_entries (
                incident_id, searchable_text, summary_text, resolution_summary,
                retrieval_count, helpful_votes, not_helpful_votes, effectiveness_score, indexed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(incident_id) DO UPDATE SET
                searchable_text = excluded.searchable_text,
                summary_text = excluded.summary_text,
                resolution_summary = excluded.resolution_summary,
                retrieval_count = excluded.retrieval_count,
                helpful_votes = excluded.helpful_votes,
                not_helpful_votes = excluded.not_helpful_votes,
                effectiveness_score = excluded.effectiveness_score,
                indexed_at = excluded.indexed_at
            """,
            (incident_id, searchable, summary_text, resolution_summary, r_count, h_votes, nh_votes, eff, now),
        )

    def _log_event(self, conn: sqlite3.Connection, incident_id: int, event_type: str, message: str, ts: str | None = None) -> None:
        conn.execute(
            "INSERT INTO incident_events (incident_id, event_type, message, created_at) VALUES (?, ?, ?, ?)",
            (incident_id, event_type, message, ts or utc_now_iso()),
        )

    def seed_sample_data(self, force: bool = False) -> int:
        """Seed sample incidents if database is empty (or reset when force=True)."""
        with self.connect() as conn:
            count = conn.execute("SELECT COUNT(*) AS c FROM incidents").fetchone()["c"]
            if count > 0 and not force:
                return 0
            if force:
                conn.executescript(
                    """
                    DELETE FROM incident_events;
                    DELETE FROM ai_analyses;
                    DELETE FROM memory_entries;
                    DELETE FROM incidents;
                    DELETE FROM sqlite_sequence WHERE name IN ('incidents','memory_entries','ai_analyses','incident_events');
                    """
                )

            now = datetime.now(timezone.utc).replace(microsecond=0)
            inserted = 0
            for item in SAMPLE_INCIDENTS:
                key = self._next_incident_key(conn)
                created_dt = now - timedelta(days=int(item["days_ago"]), hours=(inserted % 5))
                created_at = created_dt.isoformat()
                resolved_at = None
                updated_at = created_at

                if item["status"] == "Resolved" and item.get("resolution_hours") is not None:
                    resolved_dt = created_dt + timedelta(hours=float(item["resolution_hours"]))
                    if resolved_dt > now:
                        resolved_dt = now - timedelta(minutes=15)
                    resolved_at = resolved_dt.isoformat()
                    updated_at = resolved_at
                elif item["status"] == "Investigating":
                    updated_at = (created_dt + timedelta(minutes=30)).isoformat()

                cur = conn.execute(
                    """
                    INSERT INTO incidents (
                        incident_key, title, description, category, severity, status,
                        affected_service, tags, root_cause, resolution_notes,
                        preventive_actions, created_at, updated_at, resolved_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        key,
                        item["title"],
                        item["description"],
                        item["category"],
                        item["severity"],
                        item["status"],
                        item.get("affected_service", ""),
                        item.get("tags", ""),
                        item.get("root_cause", ""),
                        item.get("resolution_notes", ""),
                        item.get("preventive_actions", ""),
                        created_at,
                        updated_at,
                        resolved_at,
                    ),
                )
                inc_id = int(cur.lastrowid)
                self._log_event(conn, inc_id, "created", f"Incident {key} created with severity {item['severity']}.", created_at)
                if item["status"] == "Investigating":
                    self._log_event(conn, inc_id, "status_changed", "Status updated to Investigating.", updated_at)
                elif item["status"] == "Resolved":
                    self._log_event(conn, inc_id, "resolved", "Incident resolved and indexed into long-term memory.", resolved_at or updated_at)
                    self._upsert_memory_entry(
                        conn,
                        inc_id,
                        retrieval_count=int(item.get("retrieval_count", 0)),
                        helpful_votes=int(item.get("helpful_votes", 0)),
                        not_helpful_votes=0,
                    )
                inserted += 1
            return inserted

    def create_incident(
        self,
        title: str,
        description: str,
        category: str,
        severity: str,
        affected_service: str = "",
        tags: str = "",
    ) -> dict[str, Any]:
        """Insert a new incident and return the created record."""
        clean_title = title.strip()
        clean_desc = description.strip()
        if not clean_title:
            raise ValueError("Incident title is required.")
        if not clean_desc:
            raise ValueError("Incident description is required.")

        now = utc_now_iso()
        with self.connect() as conn:
            key = self._next_incident_key(conn)
            cur = conn.execute(
                """
                INSERT INTO incidents (
                    incident_key, title, description, category, severity, status,
                    affected_service, tags, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, 'Open', ?, ?, ?, ?)
                """,
                (
                    key,
                    clean_title,
                    clean_desc,
                    category.strip() or "Other",
                    severity.strip() or "Medium",
                    affected_service.strip(),
                    ", ".join(t.strip() for t in tags.split(",") if t.strip()),
                    now,
                    now,
                ),
            )
            inc_id = int(cur.lastrowid)
            self._log_event(conn, inc_id, "created", f"Incident {key} opened ({severity} / {category}).", now)
            row = conn.execute("SELECT * FROM incidents WHERE id = ?", (inc_id,)).fetchone()
            return dict(row)

    def get_incident(self, incident_id: int) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
            return dict(row) if row else None

    def list_incidents(
        self,
        status: str | None = None,
        severity: str | None = None,
        category: str | None = None,
        search: str | None = None,
        limit: int | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []

        if status and status != "All":
            clauses.append("status = ?")
            params.append(status)
        if severity and severity != "All":
            clauses.append("severity = ?")
            params.append(severity)
        if category and category != "All":
            clauses.append("category = ?")
            params.append(category)
        if search and search.strip():
            like = f"%{search.strip()}%"
            clauses.append(
                "(incident_key LIKE ? OR title LIKE ? OR description LIKE ? OR affected_service LIKE ? OR tags LIKE ?)"
            )
            params.extend([like, like, like, like, like])

        sql = "SELECT * FROM incidents"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY created_at DESC, id DESC"
        if limit:
            sql += " LIMIT ?"
            params.append(int(limit))

        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def update_status(self, incident_id: int, new_status: str) -> dict[str, Any]:
        """Update status of an incident and log audit event."""
        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
            if not existing:
                raise ValueError(f"Incident {incident_id} not found.")
            old_status = existing["status"]
            if old_status == new_status:
                return dict(existing)

            resolved_at = existing["resolved_at"]
            if new_status == "Resolved" and not resolved_at:
                resolved_at = now
            elif new_status != "Resolved":
                resolved_at = None

            conn.execute(
                "UPDATE incidents SET status = ?, updated_at = ?, resolved_at = ? WHERE id = ?",
                (new_status, now, resolved_at, incident_id),
            )
            self._log_event(conn, incident_id, "status_changed", f"Status changed: {old_status} → {new_status}.", now)
            if new_status == "Resolved":
                self._upsert_memory_entry(conn, incident_id)
            row = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
            return dict(row)

    def save_resolution(
        self,
        incident_id: int,
        root_cause: str,
        resolution_notes: str,
        preventive_actions: str = "",
        tags: str | None = None,
        mark_resolved: bool = True,
    ) -> dict[str, Any]:
        """Save resolution details, optionally mark resolved, and index in memory."""
        if not resolution_notes.strip():
            raise ValueError("Resolution notes are required.")

        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
            if not existing:
                raise ValueError(f"Incident {incident_id} not found.")

            new_status = "Resolved" if mark_resolved else existing["status"]
            resolved_at = existing["resolved_at"] or (now if mark_resolved else None)
            new_tags = (
                ", ".join(t.strip() for t in tags.split(",") if t.strip())
                if tags is not None
                else existing["tags"]
            )

            conn.execute(
                """
                UPDATE incidents
                SET root_cause = ?,
                    resolution_notes = ?,
                    preventive_actions = ?,
                    tags = ?,
                    status = ?,
                    updated_at = ?,
                    resolved_at = ?
                WHERE id = ?
                """,
                (
                    root_cause.strip(),
                    resolution_notes.strip(),
                    preventive_actions.strip(),
                    new_tags,
                    new_status,
                    now,
                    resolved_at,
                    incident_id,
                ),
            )

            msg = (
                "Resolution saved, incident marked Resolved, and indexed in long-term memory."
                if mark_resolved
                else "Resolution notes updated and memory index refreshed."
            )
            self._log_event(conn, incident_id, "resolved" if mark_resolved else "updated", msg, now)
            self._upsert_memory_entry(conn, incident_id)
            row = conn.execute("SELECT * FROM incidents WHERE id = ?", (incident_id,)).fetchone()
            return dict(row)

    def delete_incident(self, incident_id: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM incidents WHERE id = ?", (incident_id,))
            return cur.rowcount > 0

    def get_incident_events(self, incident_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM incident_events WHERE incident_id = ? ORDER BY created_at DESC, id DESC",
                (incident_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_memory_entries(self) -> list[dict[str, Any]]:
        """Return all indexed memory records joined with incident metadata."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    m.id AS memory_id,
                    m.incident_id,
                    m.searchable_text,
                    m.summary_text,
                    m.resolution_summary,
                    m.retrieval_count,
                    m.helpful_votes,
                    m.not_helpful_votes,
                    m.effectiveness_score,
                    m.indexed_at,
                    i.incident_key,
                    i.title,
                    i.description,
                    i.category,
                    i.severity,
                    i.status,
                    i.affected_service,
                    i.tags,
                    i.root_cause,
                    i.resolution_notes,
                    i.preventive_actions,
                    i.created_at,
                    i.resolved_at
                FROM memory_entries m
                JOIN incidents i ON i.id = m.incident_id
                WHERE i.status = 'Resolved'
                ORDER BY m.effectiveness_score DESC, m.helpful_votes DESC, i.resolved_at DESC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def rebuild_memory_index(self) -> int:
        """Re-index all resolved incidents with notes into memory_entries."""
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id FROM incidents
                WHERE status = 'Resolved' AND (TRIM(resolution_notes) != '' OR TRIM(root_cause) != '')
                """
            ).fetchall()
            for r in rows:
                self._upsert_memory_entry(conn, int(r["id"]))
            return len(rows)

    def increment_retrieval_count(self, incident_ids: list[int]) -> None:
        if not incident_ids:
            return
        with self.connect() as conn:
            placeholders = ",".join("?" for _ in incident_ids)
            conn.execute(
                f"UPDATE memory_entries SET retrieval_count = retrieval_count + 1 WHERE incident_id IN ({placeholders})",
                incident_ids,
            )

    def record_memory_feedback(self, incident_id: int, helpful: bool) -> dict[str, Any] | None:
        """Update learned effectiveness score based on user feedback."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT helpful_votes, not_helpful_votes FROM memory_entries WHERE incident_id = ?",
                (incident_id,),
            ).fetchone()
            if not row:
                return None
            h_votes = int(row["helpful_votes"]) + (1 if helpful else 0)
            nh_votes = int(row["not_helpful_votes"]) + (0 if helpful else 1)
            eff = self._compute_effectiveness(h_votes, nh_votes)
            conn.execute(
                """
                UPDATE memory_entries
                SET helpful_votes = ?, not_helpful_votes = ?, effectiveness_score = ?
                WHERE incident_id = ?
                """,
                (h_votes, nh_votes, eff, incident_id),
            )
            label = "helpful" if helpful else "not helpful"
            self._log_event(conn, incident_id, "memory_feedback", f"Historical memory marked as {label} (score: {eff:.0%}).")
            updated = conn.execute("SELECT * FROM memory_entries WHERE incident_id = ?", (incident_id,)).fetchone()
            return dict(updated) if updated else None

    def save_ai_analysis(
        self,
        incident_id: int | None,
        query_title: str,
        query_description: str,
        analysis: dict[str, Any],
    ) -> int:
        """Persist a structured AI analysis result."""
        now = utc_now_iso()
        with self.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO ai_analyses (
                    incident_id, query_title, query_description, model_used, analysis_source,
                    summary, probable_causes_json, troubleshooting_steps_json,
                    recommended_resolution, preventive_measures_json, risk_assessment,
                    memory_context_json, error_notice, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    query_title,
                    query_description,
                    analysis.get("model_used", "unknown"),
                    analysis.get("analysis_source", "unknown"),
                    analysis.get("summary", ""),
                    json.dumps(analysis.get("probable_causes", [])),
                    json.dumps(analysis.get("troubleshooting_steps", [])),
                    analysis.get("recommended_resolution", ""),
                    json.dumps(analysis.get("preventive_measures", [])),
                    analysis.get("risk_assessment", ""),
                    json.dumps(analysis.get("memory_context_used", [])),
                    analysis.get("error_notice", ""),
                    now,
                ),
            )
            analysis_id = int(cur.lastrowid)
            if incident_id is not None:
                self._log_event(
                    conn,
                    incident_id,
                    "analyzed",
                    f"AI analysis completed via {analysis.get('analysis_source', 'AI')}.",
                    now,
                )
            return analysis_id

    def get_incident_analyses(self, incident_id: int) -> list[dict[str, Any]]:
        """Retrieve saved AI analyses for an incident."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ai_analyses WHERE incident_id = ? ORDER BY created_at DESC, id DESC",
                (incident_id,),
            ).fetchall()
            results: list[dict[str, Any]] = []
            for r in rows:
                item = dict(r)
                item["probable_causes"] = json.loads(item.pop("probable_causes_json") or "[]")
                item["troubleshooting_steps"] = json.loads(item.pop("troubleshooting_steps_json") or "[]")
                item["preventive_measures"] = json.loads(item.pop("preventive_measures_json") or "[]")
                item["memory_context_used"] = json.loads(item.pop("memory_context_json") or "[]")
                results.append(item)
            return results

    def get_dashboard_metrics(self) -> dict[str, Any]:
        """Compute KPI counts and average resolution time for the dashboard."""
        with self.connect() as conn:
            counts = conn.execute(
                """
                SELECT
                    COUNT(*) AS total,
                    SUM(CASE WHEN status = 'Open' THEN 1 ELSE 0 END) AS open_count,
                    SUM(CASE WHEN status = 'Investigating' THEN 1 ELSE 0 END) AS investigating_count,
                    SUM(CASE WHEN status = 'Mitigated' THEN 1 ELSE 0 END) AS mitigated_count,
                    SUM(CASE WHEN status = 'Resolved' THEN 1 ELSE 0 END) AS resolved_count,
                    SUM(CASE WHEN severity = 'Critical' AND status != 'Resolved' THEN 1 ELSE 0 END) AS active_critical
                FROM incidents
                """
            ).fetchone()

            memory_stats = conn.execute(
                """
                SELECT
                    COUNT(*) AS memory_count,
                    COALESCE(SUM(retrieval_count), 0) AS total_retrievals,
                    COALESCE(SUM(helpful_votes), 0) AS total_helpful,
                    COALESCE(AVG(effectiveness_score), 0) AS avg_effectiveness
                FROM memory_entries
                """
            ).fetchone()

            analyses_count = conn.execute("SELECT COUNT(*) AS c FROM ai_analyses").fetchone()["c"]

            resolved_rows = conn.execute(
                "SELECT created_at, resolved_at FROM incidents WHERE status = 'Resolved' AND resolved_at IS NOT NULL"
            ).fetchall()

            durations_hours: list[float] = []
            for r in resolved_rows:
                try:
                    c_dt = datetime.fromisoformat(r["created_at"])
                    r_dt = datetime.fromisoformat(r["resolved_at"])
                    diff = (r_dt - c_dt).total_seconds() / 3600.0
                    if diff >= 0:
                        durations_hours.append(diff)
                except ValueError:
                    continue

            avg_mttr = round(sum(durations_hours) / len(durations_hours), 1) if durations_hours else 0.0

            return {
                "total": int(counts["total"] or 0),
                "open": int(counts["open_count"] or 0),
                "investigating": int(counts["investigating_count"] or 0),
                "mitigated": int(counts["mitigated_count"] or 0),
                "resolved": int(counts["resolved_count"] or 0),
                "active_critical": int(counts["active_critical"] or 0),
                "memory_count": int(memory_stats["memory_count"] or 0),
                "total_retrievals": int(memory_stats["total_retrievals"] or 0),
                "total_helpful": int(memory_stats["total_helpful"] or 0),
                "avg_effectiveness": float(memory_stats["avg_effectiveness"] or 0.0),
                "analyses_count": int(analyses_count or 0),
                "avg_mttr_hours": avg_mttr,
            }
