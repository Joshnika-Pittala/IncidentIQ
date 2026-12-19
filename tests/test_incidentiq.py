"""Unit and integration tests for IncidentIQ."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from ai_analyzer import (
    _parse_json_response,
    _sanitize_error_text,
    analyze_incident,
    get_groq_status,
)
from database import IncidentDatabase
from memory_engine import MemoryEngine, detect_memory_backend


@pytest.fixture()
def temp_db(tmp_path: Path) -> IncidentDatabase:
    db = IncidentDatabase(tmp_path / "test_incidentiq.db")
    db.seed_sample_data(force=True)
    return db


def test_seed_and_dashboard_metrics(temp_db: IncidentDatabase) -> None:
    metrics = temp_db.get_dashboard_metrics()
    assert metrics["total"] == 14
    assert metrics["open"] == 3
    assert metrics["investigating"] == 2
    assert metrics["resolved"] == 9
    assert metrics["memory_count"] == 9
    assert metrics["avg_mttr_hours"] > 0


def test_create_update_resolve_delete_incident(temp_db: IncidentDatabase) -> None:
    created = temp_db.create_incident(
        title="RabbitMQ dead-letter queue overflowing",
        description="DLQ reached 50k messages due to malformed payload retries.",
        category="Messaging & Queues",
        severity="High",
        affected_service="events-consumer",
        tags="rabbitmq,dlq,queue",
    )
    assert created["incident_key"].startswith("INC-")
    assert created["status"] == "Open"

    updated = temp_db.update_status(created["id"], "Investigating")
    assert updated["status"] == "Investigating"

    resolved = temp_db.save_resolution(
        incident_id=created["id"],
        root_cause="Unvalidated schema caused poison-pill message loop.",
        resolution_notes="1. Paused consumer\n2. Routed malformed messages to archive\n3. Deployed schema validator.",
        preventive_actions="Add JSON schema validation before enqueue.",
        mark_resolved=True,
    )
    assert resolved["status"] == "Resolved"
    assert resolved["resolved_at"] is not None

    mem_entries = temp_db.get_memory_entries()
    assert any(m["incident_id"] == created["id"] for m in mem_entries)

    events = temp_db.get_incident_events(created["id"])
    event_types = {e["event_type"] for e in events}
    assert {"created", "status_changed", "resolved"}.issubset(event_types)

    assert temp_db.delete_incident(created["id"]) is True
    assert temp_db.get_incident(created["id"]) is None


def test_memory_retrieval_relevance(temp_db: IncidentDatabase, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HINDSIGHT_API_URL", raising=False)
    memory = MemoryEngine(temp_db)

    pg_matches = memory.retrieve_similar(
        title="Too many connections error on PostgreSQL pool",
        description="FATAL: sorry, too many clients already on primary database with QueuePool limit reached.",
        category="Database",
        severity="Critical",
        affected_service="payments-api",
        tags="postgresql,connection-pool",
        top_k=3,
    )
    assert pg_matches
    assert "PostgreSQL connection pool exhausted" in pg_matches[0]["title"]
    assert pg_matches[0]["match_percent"] >= 35

    k8s_matches = memory.retrieve_similar(
        title="Worker pod CrashLoopBackOff OOMKilled exit 137",
        description="Container keeps restarting with exit code 137 generating batch PDF files.",
        category="Infrastructure",
        severity="High",
        affected_service="billing-worker",
        tags="kubernetes,oomkilled,exit-137",
        top_k=3,
    )
    assert k8s_matches
    assert "OOMKilled" in k8s_matches[0]["title"]


def test_memory_feedback_learning(temp_db: IncidentDatabase) -> None:
    mem_entries = temp_db.get_memory_entries()
    target_id = mem_entries[0]["incident_id"]
    before_up = mem_entries[0]["helpful_votes"]
    before_score = mem_entries[0]["effectiveness_score"]

    updated = temp_db.record_memory_feedback(target_id, helpful=True)
    assert updated is not None
    assert updated["helpful_votes"] == before_up + 1
    assert updated["effectiveness_score"] >= before_score

    down = temp_db.record_memory_feedback(target_id, helpful=False)
    assert down is not None
    assert down["not_helpful_votes"] == 1


def test_honest_hindsight_detection(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("HINDSIGHT_API_URL", raising=False)
    status = detect_memory_backend()
    assert status.hindsight_available is False
    assert status.backend_id == "sqlite_fallback"
    assert "HINDSIGHT_API_URL" in status.reason


def test_ai_analyzer_fallback_without_key(temp_db: IncidentDatabase, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("HINDSIGHT_API_URL", raising=False)
    status = get_groq_status()
    assert status["configured"] is False
    assert status["live"] is False

    memory = MemoryEngine(temp_db)
    matches = memory.retrieve_similar(
        title="Redis ReadTimeoutError on checkout-service",
        description="Seeing high latency and evicted_keys spike on Redis cluster.",
        category="Infrastructure",
        severity="High",
        top_k=2,
    )
    ctx = memory.format_memory_context_for_prompt(matches)
    result = analyze_incident(
        title="Redis ReadTimeoutError on checkout-service",
        description="Seeing high latency and evicted_keys spike on Redis cluster.",
        category="Infrastructure",
        severity="High",
        affected_service="checkout-service",
        tags="redis,timeout",
        similar_incidents=matches,
        formatted_memory_context=ctx,
    )
    assert result["analysis_source"].startswith("Local Memory Fallback")
    assert result["error_notice"]
    assert len(result["probable_causes"]) >= 1
    assert len(result["troubleshooting_steps"]) >= 1

    # Ensure analysis saves and loads cleanly from SQLite
    inc = temp_db.list_incidents(status="Open")[0]
    aid = temp_db.save_ai_analysis(inc["id"], inc["title"], inc["description"], result)
    assert aid > 0
    saved = temp_db.get_incident_analyses(inc["id"])
    assert len(saved) == 1
    assert saved[0]["summary"] == result["summary"]


def test_parse_json_response_strips_fences() -> None:
    raw = '```json\n{"summary": "Pool exhausted", "probable_causes": []}\n```'
    parsed = _parse_json_response(raw)
    assert parsed["summary"] == "Pool exhausted"


def test_groq_live_call_mocked(temp_db: IncidentDatabase, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_fake_key_for_unit_test")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")

    mock_message = MagicMock()
    mock_message.content = """{
      "summary": "Connection pool exhaustion caused by held transactions.",
      "risk_assessment": "Critical checkout outage risk.",
      "probable_causes": [{"cause": "Leaked DB sessions", "confidence": "High", "reasoning": "Matches INC-1001"}],
      "troubleshooting_steps": [{"step": "Check active sessions", "action": "SELECT count(*) FROM pg_stat_activity;", "expected_outcome": "Count near max_connections"}],
      "recommended_resolution": "Deploy PgBouncer and close sessions promptly.",
      "preventive_measures": ["Set idle_in_transaction_session_timeout=15s"],
      "memory_context_used": [{"incident_key": "INC-1001", "title": "PostgreSQL pool", "match_percent": 82, "how_applied": "Applied PgBouncer fix"}]
    }"""
    mock_choice = MagicMock()
    mock_choice.message = mock_message
    mock_response = MagicMock()
    mock_response.choices = [mock_choice]

    mock_client = MagicMock()
    mock_client.chat.completions.create.return_value = mock_response

    with patch("ai_analyzer.HAS_GROQ", True), patch("ai_analyzer.Groq", return_value=mock_client):
        result = analyze_incident(
            title="Too many connections",
            description="FATAL: too many clients already",
            category="Database",
            severity="Critical",
            affected_service="payments-api",
            tags="postgresql",
            similar_incidents=[],
            formatted_memory_context="none",
        )

    assert result["analysis_source"] == "Groq Live (openai/gpt-oss-120b)"
    assert result["model_used"] == "openai/gpt-oss-120b"
    assert result["error_notice"] == ""
    assert result["probable_causes"][0]["confidence"] == "High"


def test_groq_error_falls_back_and_redacts_key(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_secret = "gsk_supersecretkey1234567890"
    monkeypatch.setenv("GROQ_API_KEY", fake_secret)
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")

    mock_client = MagicMock()
    mock_client.chat.completions.create.side_effect = RuntimeError(f"Auth failed with key {fake_secret}")

    with patch("ai_analyzer.HAS_GROQ", True), patch("ai_analyzer.Groq", return_value=mock_client):
        result = analyze_incident(
            title="API 502 spike",
            description="Upstream prematurely closed connection",
            category="API & Gateway",
            severity="High",
            affected_service="catalog-service",
            tags="nginx,502",
            similar_incidents=[],
            formatted_memory_context="none",
        )

    assert result["analysis_source"] == "Local Memory Fallback (Groq Unavailable)"
    assert fake_secret not in result["error_notice"]
    assert "[REDACTED]" in result["error_notice"]
    assert "[REDACTED]" in _sanitize_error_text(f"Bearer {fake_secret}")


def test_groq_status_requires_verified_live_check(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key_value_12345")
    monkeypatch.setenv("GROQ_MODEL", "openai/gpt-oss-120b")

    unverified = get_groq_status()
    assert unverified["configured"] is True
    assert unverified["live"] is False
    assert "Groq Live" not in unverified["label"]

    verified_ok = get_groq_status({"live": True, "reason": "ok"})
    assert verified_ok["live"] is True
    assert verified_ok["label"] == "Groq Live (openai/gpt-oss-120b)"

    verified_fail = get_groq_status({"live": False, "reason": "timeout"})
    assert verified_fail["live"] is False
    assert verified_fail["label"] == "Groq Unavailable"


def test_hindsight_retain_mocked(temp_db: IncidentDatabase, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HINDSIGHT_API_URL", "https://api.hindsight.ai")
    monkeypatch.setenv("HINDSIGHT_API_KEY", "hsk_test_fake_key_123456789")
    monkeypatch.setenv("HINDSIGHT_BANK_ID", "incidentiq")

    mock_client = MagicMock()
    mock_client.list_memories.return_value = MagicMock(total=1, items=[])
    mock_client.retain.return_value = MagicMock(items_count=2)

    inc = temp_db.list_incidents(status="Resolved")[0]
    with patch("memory_engine.HAS_HINDSIGHT", True), patch("memory_engine.Hindsight", return_value=mock_client):
        memory = MemoryEngine(temp_db)
        assert memory.status.hindsight_available is True
        res = memory.retain_incident(inc)

    assert res["ok"] is True
    assert res["backend"] == "hindsight"
    assert res["bank_id"] == "incidentiq"
    kwargs = mock_client.retain.call_args.kwargs
    assert kwargs["bank_id"] == "incidentiq"
    assert kwargs["update_mode"] == "replace"
    assert inc["description"][:40] in kwargs["content"]
    assert "Root Cause:" in kwargs["content"]
    assert "Resolution Steps That Worked:" in kwargs["content"]
    assert "Outcome: Resolved" in kwargs["content"]


def test_hindsight_recall_enriches_local_and_remote(temp_db: IncidentDatabase, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HINDSIGHT_API_URL", "https://api.hindsight.ai")
    monkeypatch.setenv("HINDSIGHT_API_KEY", "hsk_test_fake_key_123456789")
    monkeypatch.setenv("HINDSIGHT_BANK_ID", "incidentiq")

    local_inc = temp_db.list_incidents(status="Resolved")[0]
    item_local = MagicMock(
        id="hs-1",
        text=f"{local_inc['incident_key']} resolved by applying verified fix.",
        context=f"Resolved SRE incident {local_inc['incident_key']}",
        document_id=f"incident-{local_inc['incident_key'].lower()}",
        metadata={"incident_key": local_inc["incident_key"], "title": local_inc["title"]},
        tags=["incidentiq", "resolved"],
        scores={"final": 0.91},
    )
    item_remote = MagicMock(
        id="hs-2",
        text="External CDN cache purge fixed stale 404 responses on edge nodes.",
        context="Resolved CDN edge incident",
        document_id="incident-ext-99",
        metadata={"title": "CDN stale cache 404", "category": "Networking", "severity": "Medium"},
        tags=["cdn", "404"],
        scores={"final": 0.72},
    )

    mock_client = MagicMock()
    mock_client.list_memories.return_value = MagicMock(total=2, items=[])
    mock_client.recall.return_value = MagicMock(results=[item_local, item_remote])

    with patch("memory_engine.HAS_HINDSIGHT", True), patch("memory_engine.Hindsight", return_value=mock_client):
        memory = MemoryEngine(temp_db)
        matches = memory.retrieve_similar(
            title=local_inc["title"],
            description=local_inc["description"],
            top_k=4,
            record_retrieval=False,
        )

    assert memory.last_retrieval_source == "Hindsight"
    assert len(matches) == 2
    assert matches[0]["memory_source"] == "Hindsight"
    assert matches[0]["incident_id"] == local_inc["id"]
    assert matches[0]["match_percent"] == 91
    assert matches[1]["memory_source"] == "Hindsight"
    assert matches[1]["incident_id"] is None
    assert "CDN" in matches[1]["title"]

    prompt_ctx = memory.format_memory_context_for_prompt(matches)
    assert "[Source: Hindsight]" in prompt_ctx


def test_hindsight_failure_falls_back_to_sqlite_and_redacts_key(
    temp_db: IncidentDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "hsk_supersecret_hindsight_key_987654"
    monkeypatch.setenv("HINDSIGHT_API_URL", "https://api.hindsight.ai")
    monkeypatch.setenv("HINDSIGHT_API_KEY", secret)
    monkeypatch.setenv("HINDSIGHT_BANK_ID", "incidentiq")

    mock_client = MagicMock()
    mock_client.list_memories.return_value = MagicMock(total=1, items=[])
    mock_client.recall.side_effect = RuntimeError(f"Unauthorized Bearer {secret}")
    mock_client.retain.side_effect = RuntimeError(f"Unauthorized {secret}")

    with patch("memory_engine.HAS_HINDSIGHT", True), patch("memory_engine.Hindsight", return_value=mock_client):
        memory = MemoryEngine(temp_db)
        matches = memory.retrieve_similar(
            title="Too many connections error on PostgreSQL pool",
            description="FATAL: sorry, too many clients already",
            category="Database",
            severity="Critical",
            top_k=2,
        )
        retain_res = memory.retain_incident(temp_db.list_incidents(status="Resolved")[0])

    assert memory.last_retrieval_source == "SQLite Fallback"
    assert secret not in memory.last_retrieval_note
    assert "[REDACTED]" in memory.last_retrieval_note
    assert len(matches) >= 1
    assert matches[0]["memory_source"] == "SQLite Fallback"
    assert retain_res["ok"] is False
    assert secret not in retain_res["error"]
    assert "[REDACTED]" in retain_res["error"]


def test_hindsight_empty_recall_falls_back_to_sqlite(
    temp_db: IncidentDatabase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HINDSIGHT_API_URL", "https://api.hindsight.ai")
    monkeypatch.setenv("HINDSIGHT_API_KEY", "hsk_test_fake_key_123456789")
    monkeypatch.setenv("HINDSIGHT_BANK_ID", "incidentiq")

    mock_client = MagicMock()
    mock_client.list_memories.return_value = MagicMock(total=0, items=[])
    mock_client.recall.return_value = MagicMock(results=[])

    with patch("memory_engine.HAS_HINDSIGHT", True), patch("memory_engine.Hindsight", return_value=mock_client):
        memory = MemoryEngine(temp_db)
        matches = memory.retrieve_similar(
            title="Redis ReadTimeoutError",
            description="evicted_keys climbing under peak traffic",
            category="Infrastructure",
            top_k=2,
        )

    assert memory.last_retrieval_source == "SQLite Fallback"
    assert "0 matches" in memory.last_retrieval_note
    assert len(matches) >= 1
    assert matches[0]["memory_source"] == "SQLite Fallback"
