"""Long-term memory engine with real Hindsight Cloud integration and SQLite TF-IDF fallback."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from config import SEVERITY_ORDER, get_hindsight_config
from database import IncidentDatabase

try:
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.metrics.pairwise import cosine_similarity

    HAS_SKLEARN = True
except ImportError:
    HAS_SKLEARN = False

try:
    from hindsight_client import Hindsight

    HAS_HINDSIGHT = True
except ImportError:
    Hindsight = None  # type: ignore[assignment,misc]
    HAS_HINDSIGHT = False

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "as", "is", "was", "are", "were", "be", "been", "being",
    "have", "has", "had", "do", "does", "did", "that", "this", "these", "those",
    "it", "its", "they", "them", "their", "we", "our", "you", "your", "not", "no",
    "can", "could", "will", "would", "should", "may", "might", "after", "before",
    "while", "when", "where", "which", "who", "into", "over", "under", "about",
    "during", "past", "within", "multiple", "some", "also", "very", "just",
}


def _sanitize_hindsight_error(text: str) -> str:
    """Redact API keys or bearer tokens before surfacing errors in logs or UI."""
    redacted = str(text)
    cfg = get_hindsight_config()
    if cfg["api_key"] and cfg["api_key"] in redacted:
        redacted = redacted.replace(cfg["api_key"], "[REDACTED]")
    redacted = re.sub(r"Bearer\s+[A-Za-z0-9_\-\.]+", "Bearer [REDACTED]", redacted, flags=re.IGNORECASE)
    redacted = re.sub(r"\b(?:hsk|sk|gsk)_[A-Za-z0-9_\-]{8,}", "[REDACTED]", redacted)
    return redacted[:240]


def _slug_tag(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:40]


def _format_incident_for_retain(incident: dict[str, Any]) -> str:
    """Format a resolved incident into a clear narrative memory for Hindsight retain()."""
    key = incident.get("incident_key", "INC")
    title = incident.get("title", "Untitled incident")
    category = incident.get("category", "Other")
    severity = incident.get("severity", "Medium")
    service = incident.get("affected_service") or "unspecified"
    tags = incident.get("tags") or "none"
    description = incident.get("description", "").strip()
    root_cause = incident.get("root_cause", "").strip() or "Not recorded"
    resolution_notes = incident.get("resolution_notes", "").strip() or "Not recorded"
    preventive = incident.get("preventive_actions", "").strip() or "None recorded"
    status = incident.get("status", "Resolved")
    resolved_at = incident.get("resolved_at") or incident.get("updated_at") or ""

    return (
        f"Incident {key}: {title}\n"
        f"Category: {category}\n"
        f"Severity: {severity}\n"
        f"Affected Service: {service}\n"
        f"Tags: {tags}\n"
        f"Outcome: {status}" + (f" (resolved at {resolved_at})" if resolved_at else "") + "\n\n"
        f"Description / Symptoms:\n{description}\n\n"
        f"Root Cause:\n{root_cause}\n\n"
        f"Resolution Steps That Worked:\n{resolution_notes}\n\n"
        f"Preventive Actions:\n{preventive}"
    )


def _extract_recall_score(item: Any, fallback_rank: int) -> float:
    """Extract normalized similarity score in [0.05, 0.99] from a Hindsight RecallResult."""
    scores = getattr(item, "scores", None)
    if isinstance(scores, dict):
        for k in ("final", "combined", "rrf", "semantic", "score", "relevance"):
            val = scores.get(k)
            if isinstance(val, (int, float)) and val > 0:
                if val <= 1.0:
                    return round(max(0.05, min(0.99, float(val))), 3)
                # Normalize scores > 1 (e.g., logits/rerank scores) softly into [0.5, 0.98]
                return round(max(0.5, min(0.98, 1.0 - (1.0 / (1.0 + float(val))))), 3)
    elif hasattr(scores, "final") and isinstance(getattr(scores, "final"), (int, float)):
        val = float(getattr(scores, "final"))
        return round(max(0.05, min(0.99, val if val <= 1.0 else 1.0 - 1.0 / (1.0 + val))), 3)

    # Honest rank-based fallback only if the API omitted numeric score fields
    return round(max(0.35, 0.85 - (fallback_rank * 0.1)), 3)


def tokenize(text: str) -> list[str]:
    """Normalize text into meaningful tokens for similarity matching."""
    raw = re.findall(r"[a-z0-9][a-z0-9\-_/.]*", text.lower())
    tokens: list[str] = []
    for tok in raw:
        cleaned = tok.strip("-_/.")
        if len(cleaned) < 2 or cleaned in STOPWORDS:
            continue
        tokens.append(cleaned)
        if "-" in cleaned or "_" in cleaned:
            for part in re.split(r"[-_]", cleaned):
                if len(part) >= 2 and part not in STOPWORDS:
                    tokens.append(part)
    return tokens


def _pure_python_tfidf_scores(query_text: str, docs: list[str]) -> list[float]:
    """Pure-Python TF-IDF cosine similarity fallback if scikit-learn is unavailable."""
    tokenized_docs = [tokenize(d) for d in docs]
    query_tokens = tokenize(query_text)
    if not query_tokens or not tokenized_docs:
        return [0.0] * len(docs)

    n_docs = len(tokenized_docs) + 1
    df: Counter[str] = Counter()
    for toks in tokenized_docs:
        df.update(set(toks))
    df.update(set(query_tokens))

    def vectorize(toks: list[str]) -> dict[str, float]:
        tf = Counter(toks)
        total = max(len(toks), 1)
        vec: dict[str, float] = {}
        for term, count in tf.items():
            idf = math.log((n_docs + 1) / (df[term] + 1)) + 1.0
            vec[term] = (count / total) * idf
        return vec

    q_vec = vectorize(query_tokens)
    q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

    scores: list[float] = []
    for toks in tokenized_docs:
        d_vec = vectorize(toks)
        d_norm = math.sqrt(sum(v * v for v in d_vec.values())) or 1.0
        dot = sum(q_vec[t] * d_vec[t] for t in q_vec if t in d_vec)
        scores.append(dot / (q_norm * d_norm))
    return scores


@dataclass
class MemoryBackendStatus:
    backend_id: str
    display_name: str
    hindsight_available: bool
    reason: str
    similarity_method: str
    bank_id: str = ""
    remote_memory_count: int | None = None


def _create_hindsight_client(cfg: dict[str, str], timeout: float = 20.0) -> Any:
    return Hindsight(
        base_url=cfg["api_url"].rstrip("/"),
        api_key=cfg["api_key"] or None,
        timeout=timeout,
    )


def _close_quietly(client: Any) -> None:
    if client is not None:
        try:
            client.close()
        except Exception:
            pass


def detect_memory_backend() -> MemoryBackendStatus:
    """Honestly detect whether Hindsight Cloud/server is configured and reachable.

    Verifies access to the existing HINDSIGHT_BANK_ID without creating any new bank.
    Falls back transparently to SQLite + TF-IDF if unavailable.
    """
    cfg = get_hindsight_config()
    sim_method = "TF-IDF Cosine Similarity (scikit-learn)" if HAS_SKLEARN else "TF-IDF Cosine Similarity (pure Python)"

    if not cfg["api_url"]:
        return MemoryBackendStatus(
            backend_id="sqlite_fallback",
            display_name="SQLite Long-Term Memory (Fallback)",
            hindsight_available=False,
            reason="HINDSIGHT_API_URL is not configured in .env. Using persistent SQLite memory store.",
            similarity_method=sim_method,
            bank_id="",
        )

    if not HAS_HINDSIGHT or Hindsight is None:
        return MemoryBackendStatus(
            backend_id="sqlite_fallback",
            display_name="SQLite Long-Term Memory (Fallback)",
            hindsight_available=False,
            reason="hindsight-client package is not installed. Using persistent SQLite memory store.",
            similarity_method=sim_method,
            bank_id=cfg["bank_id"],
        )

    client = None
    try:
        client = _create_hindsight_client(cfg, timeout=10.0)
        resp = client.list_memories(bank_id=cfg["bank_id"], limit=1)
        total = getattr(resp, "total", None)
        if total is None:
            items = getattr(resp, "items", None) or []
            total = len(items)
        return MemoryBackendStatus(
            backend_id="hindsight",
            display_name="Hindsight Cloud Memory",
            hindsight_available=True,
            reason=f"Connected to Hindsight at {cfg['api_url']} (existing bank: {cfg['bank_id']}).",
            similarity_method="Hindsight Semantic Recall (with SQLite TF-IDF fallback)",
            bank_id=cfg["bank_id"],
            remote_memory_count=int(total),
        )
    except Exception as exc:
        reason = (
            f"Hindsight bank '{cfg['bank_id']}' unreachable "
            f"({type(exc).__name__}: {_sanitize_hindsight_error(str(exc))}). "
            "Falling back to SQLite memory."
        )
        return MemoryBackendStatus(
            backend_id="sqlite_fallback",
            display_name="SQLite Long-Term Memory (Fallback)",
            hindsight_available=False,
            reason=reason,
            similarity_method=sim_method,
            bank_id=cfg["bank_id"],
        )
    finally:
        _close_quietly(client)


class MemoryEngine:
    """Hybrid memory engine: Hindsight Cloud primary with SQLite TF-IDF fallback."""

    def __init__(self, db: IncidentDatabase) -> None:
        self.db = db
        self.status = detect_memory_backend()
        self.last_retrieval_source: str = "SQLite Fallback"
        self.last_retrieval_note: str = ""

    def refresh_status(self) -> MemoryBackendStatus:
        self.status = detect_memory_backend()
        return self.status

    def retain_incident(self, incident: dict[str, Any]) -> dict[str, Any]:
        """Store a resolved incident in the existing Hindsight memory bank via retain().

        Never creates a new bank. Never raises; returns an honest result dict.
        """
        cfg = get_hindsight_config()
        if not cfg["api_url"] or not HAS_HINDSIGHT or Hindsight is None:
            return {
                "ok": False,
                "backend": "sqlite_fallback",
                "error": "Hindsight is not configured or hindsight-client is not installed.",
            }

        key = str(incident.get("incident_key") or f"INC-{incident.get('id', '0')}")
        doc_id = f"incident-{_slug_tag(key)}"
        content = _format_incident_for_retain(incident)

        tags = ["incidentiq", "resolved"]
        for raw_tag in [
            incident.get("category", ""),
            incident.get("severity", ""),
            incident.get("affected_service", ""),
        ]:
            slug = _slug_tag(str(raw_tag))
            if slug and slug not in tags:
                tags.append(slug)
        for extra in str(incident.get("tags", "")).split(","):
            slug = _slug_tag(extra)
            if slug and slug not in tags:
                tags.append(slug)

        metadata = {
            "incident_key": key,
            "incident_id": str(incident.get("id", "")),
            "title": str(incident.get("title", ""))[:200],
            "category": str(incident.get("category", "")),
            "severity": str(incident.get("severity", "")),
            "affected_service": str(incident.get("affected_service", "")),
            "status": str(incident.get("status", "Resolved")),
            "outcome": str(incident.get("status", "Resolved")),
            "root_cause": str(incident.get("root_cause", ""))[:300],
        }

        client = None
        try:
            client = _create_hindsight_client(cfg, timeout=30.0)
            resp = client.retain(
                bank_id=cfg["bank_id"],
                content=content,
                context=f"Resolved SRE incident {key} ({incident.get('category', 'Other')} / {incident.get('severity', 'Medium')})",
                document_id=doc_id,
                metadata=metadata,
                tags=tags[:12],
                update_mode="replace",
                timestamp=incident.get("resolved_at") or incident.get("updated_at") or None,
            )
            return {
                "ok": True,
                "backend": "hindsight",
                "bank_id": cfg["bank_id"],
                "document_id": doc_id,
                "items_count": int(getattr(resp, "items_count", 1) or 1),
                "message": f"Stored {key} in Hindsight bank '{cfg['bank_id']}' (doc: {doc_id}).",
            }
        except Exception as exc:
            return {
                "ok": False,
                "backend": "sqlite_fallback",
                "bank_id": cfg["bank_id"],
                "document_id": doc_id,
                "error": f"{type(exc).__name__}: {_sanitize_hindsight_error(str(exc))}",
            }
        finally:
            _close_quietly(client)

    def sync_resolved_incidents(self) -> dict[str, Any]:
        """Sync all resolved SQLite incidents into the existing Hindsight memory bank."""
        resolved = [
            inc
            for inc in self.db.list_incidents(status="Resolved")
            if (inc.get("resolution_notes", "").strip() or inc.get("root_cause", "").strip())
        ]
        synced = 0
        failed = 0
        errors: list[str] = []
        for inc in resolved:
            res = self.retain_incident(inc)
            if res.get("ok"):
                synced += 1
            else:
                failed += 1
                if len(errors) < 3:
                    errors.append(f"{inc['incident_key']}: {res.get('error', 'unknown error')}")
        self.refresh_status()
        return {
            "total": len(resolved),
            "synced": synced,
            "failed": failed,
            "errors": errors,
        }

    def recall_from_hindsight(
        self,
        query_text: str,
        top_k: int = 4,
        exclude_incident_id: int | None = None,
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Call real Hindsight recall() against the existing configured bank."""
        cfg = get_hindsight_config()
        if not cfg["api_url"] or not HAS_HINDSIGHT or Hindsight is None:
            return [], "Hindsight is not configured or hindsight-client is not installed."

        client = None
        try:
            client = _create_hindsight_client(cfg, timeout=20.0)
            resp = client.recall(
                bank_id=cfg["bank_id"],
                query=query_text,
                max_tokens=2048,
                budget="mid",
                include_source_facts=False,
            )
        except Exception as exc:
            return [], f"{type(exc).__name__}: {_sanitize_hindsight_error(str(exc))}"
        finally:
            _close_quietly(client)

        raw_results = getattr(resp, "results", None) or []
        if not raw_results:
            return [], None

        # Index local resolved SQLite incidents by incident_key for seamless metadata/feedback enrichment
        local_entries = {e["incident_key"].upper(): e for e in self.db.get_memory_entries()}
        grouped: dict[str, dict[str, Any]] = {}

        for rank, item in enumerate(raw_results):
            text = str(getattr(item, "text", "") or "").strip()
            context = str(getattr(item, "context", "") or "").strip()
            doc_id = str(getattr(item, "document_id", "") or "").strip()
            meta = getattr(item, "metadata", None)
            meta = meta if isinstance(meta, dict) else {}
            score = _extract_recall_score(item, rank)

            # Determine incident key from metadata, document_id, or text
            inc_key = str(meta.get("incident_key", "")).upper().strip()
            if not inc_key and doc_id:
                m = re.search(r"inc-\d+", doc_id, flags=re.IGNORECASE)
                if m:
                    inc_key = m.group(0).upper()
            if not inc_key:
                m = re.search(r"\bINC-\d+\b", f"{context} {text}", flags=re.IGNORECASE)
                if m:
                    inc_key = m.group(0).upper()

            group_key = inc_key or doc_id or str(getattr(item, "id", f"mem-{rank}"))
            local = local_entries.get(inc_key) if inc_key else None

            if local and exclude_incident_id is not None and int(local["incident_id"]) == int(exclude_incident_id):
                continue

            if group_key in grouped:
                existing = grouped[group_key]
                existing["similarity_score"] = max(existing["similarity_score"], score)
                existing["match_percent"] = int(round(min(99, max(1, existing["similarity_score"] * 100))))
                if text and text not in existing.get("hindsight_facts", []):
                    existing.setdefault("hindsight_facts", []).append(text)
                continue

            if local:
                entry = dict(local)
                entry["similarity_score"] = score
                entry["text_similarity"] = score
                entry["match_percent"] = int(round(min(99, max(1, score * 100))))
                entry["memory_source"] = "Hindsight"
                entry["hindsight_bank_id"] = cfg["bank_id"]
                entry["hindsight_document_id"] = doc_id
                entry["hindsight_facts"] = [text] if text else []
                entry["match_reasons"] = [f"Hindsight semantic recall (bank: {cfg['bank_id']})"]
                if local.get("category"):
                    entry["match_reasons"].append(f"Category: {local['category']}")
                grouped[group_key] = entry
            else:
                # Pure remote memory from Hindsight (no matching local SQLite row)
                tags_list = getattr(item, "tags", None) or []
                grouped[group_key] = {
                    "memory_id": None,
                    "incident_id": None,
                    "incident_key": inc_key or (doc_id[:16] if doc_id else f"HS-{rank + 1}"),
                    "title": meta.get("title") or context or (text[:75] + ("…" if len(text) > 75 else "")),
                    "description": text,
                    "category": meta.get("category") or "Historical Memory",
                    "severity": meta.get("severity") or "Medium",
                    "status": meta.get("status") or "Resolved",
                    "affected_service": meta.get("affected_service") or "",
                    "tags": ", ".join(str(t) for t in tags_list),
                    "root_cause": meta.get("root_cause") or "",
                    "resolution_notes": text,
                    "preventive_actions": "",
                    "retrieval_count": 0,
                    "helpful_votes": 0,
                    "not_helpful_votes": 0,
                    "effectiveness_score": 0.75,
                    "similarity_score": score,
                    "text_similarity": score,
                    "match_percent": int(round(min(99, max(1, score * 100)))),
                    "memory_source": "Hindsight",
                    "hindsight_bank_id": cfg["bank_id"],
                    "hindsight_document_id": doc_id,
                    "hindsight_facts": [text] if text else [],
                    "match_reasons": [f"Hindsight semantic recall (bank: {cfg['bank_id']})"],
                }

        results = sorted(grouped.values(), key=lambda x: x["similarity_score"], reverse=True)[:top_k]
        return results, None

    def retrieve_similar(
        self,
        title: str,
        description: str,
        category: str = "",
        severity: str = "",
        affected_service: str = "",
        tags: str = "",
        exclude_incident_id: int | None = None,
        top_k: int = 4,
        min_score: float = 0.08,
        record_retrieval: bool = False,
    ) -> list[dict[str, Any]]:
        """Retrieve similar resolved incidents via Hindsight recall, falling back to SQLite TF-IDF."""
        query_text = " ".join(
            p.strip()
            for p in [title, description, category, affected_service, tags.replace(",", " ")]
            if p and p.strip()
        )
        if not query_text:
            return []

        cfg = get_hindsight_config()
        if cfg["api_url"] and HAS_HINDSIGHT and Hindsight is not None:
            hs_matches, hs_error = self.recall_from_hindsight(
                query_text=query_text,
                top_k=top_k,
                exclude_incident_id=exclude_incident_id,
            )
            if hs_error is None and hs_matches:
                self.last_retrieval_source = "Hindsight"
                self.last_retrieval_note = (
                    f"Retrieved {len(hs_matches)} memory match(es) from Hindsight bank '{cfg['bank_id']}'."
                )
                if record_retrieval:
                    local_ids = [int(m["incident_id"]) for m in hs_matches if m.get("incident_id") is not None]
                    self.db.increment_retrieval_count(local_ids)
                return hs_matches

            if hs_error is not None:
                fallback_note = f"Hindsight recall failed ({hs_error}). Using SQLite TF-IDF fallback."
            else:
                fallback_note = (
                    f"Hindsight bank '{cfg['bank_id']}' returned 0 matches for this query. "
                    "Using SQLite TF-IDF fallback."
                )
        else:
            fallback_note = self.status.reason

        sqlite_matches = self.retrieve_from_sqlite(
            title=title,
            description=description,
            category=category,
            severity=severity,
            affected_service=affected_service,
            tags=tags,
            exclude_incident_id=exclude_incident_id,
            top_k=top_k,
            min_score=min_score,
            record_retrieval=record_retrieval,
        )
        self.last_retrieval_source = "SQLite Fallback"
        self.last_retrieval_note = fallback_note
        return sqlite_matches

    def retrieve_from_sqlite(
        self,
        title: str,
        description: str,
        category: str = "",
        severity: str = "",
        affected_service: str = "",
        tags: str = "",
        exclude_incident_id: int | None = None,
        top_k: int = 4,
        min_score: float = 0.08,
        record_retrieval: bool = False,
    ) -> list[dict[str, Any]]:
        """Retrieve the most similar resolved incidents from SQLite TF-IDF memory."""
        entries = self.db.get_memory_entries()
        if exclude_incident_id is not None:
            entries = [e for e in entries if int(e["incident_id"]) != int(exclude_incident_id)]
        if not entries:
            return []

        query_text = " ".join(
            p.strip()
            for p in [title, description, category, affected_service, tags.replace(",", " ")]
            if p and p.strip()
        )
        if not query_text:
            return []

        corpus = [e["searchable_text"] for e in entries]
        base_scores = self._compute_similarity_scores(query_text, corpus)
        query_tokens = set(tokenize(query_text))

        ranked: list[dict[str, Any]] = []
        for entry, text_sim in zip(entries, base_scores):
            match_reasons: list[str] = []
            score = float(text_sim)

            if category and entry["category"].lower() == category.lower():
                score += 0.12
                match_reasons.append(f"Same category ({entry['category']})")

            if affected_service and entry.get("affected_service"):
                q_svc = affected_service.lower().strip()
                e_svc = entry["affected_service"].lower().strip()
                if q_svc == e_svc:
                    score += 0.14
                    match_reasons.append(f"Same service ({entry['affected_service']})")
                elif q_svc.split("-")[0] == e_svc.split("-")[0] and len(q_svc.split("-")[0]) >= 3:
                    score += 0.06
                    match_reasons.append("Related service prefix")

            if severity and entry.get("severity"):
                diff = abs(SEVERITY_ORDER.get(severity, 2) - SEVERITY_ORDER.get(entry["severity"], 2))
                if diff == 0:
                    score += 0.05
                    match_reasons.append(f"Matching severity ({entry['severity']})")
                elif diff == 1:
                    score += 0.02

            eff = float(entry.get("effectiveness_score", 0.75))
            learned_multiplier = 0.85 + (0.25 * eff)
            weighted_score = min(0.99, score * learned_multiplier)

            entry_tokens = set(tokenize(entry["searchable_text"]))
            overlap = sorted(query_tokens & entry_tokens)[:8]
            if overlap:
                match_reasons.append(f"Shared terms: {', '.join(overlap[:5])}")

            if weighted_score >= min_score or (text_sim >= 0.05 and category and entry["category"] == category):
                result = dict(entry)
                result["text_similarity"] = round(float(text_sim), 3)
                result["similarity_score"] = round(float(weighted_score), 3)
                result["match_percent"] = int(round(min(99, max(1, weighted_score * 100))))
                result["match_reasons"] = match_reasons
                result["shared_terms"] = overlap
                result["memory_source"] = "SQLite Fallback"
                ranked.append(result)

        ranked.sort(key=lambda x: (x["similarity_score"], x["effectiveness_score"], x["helpful_votes"]), reverse=True)
        top_results = ranked[:top_k]

        if record_retrieval and top_results:
            self.db.increment_retrieval_count([int(r["incident_id"]) for r in top_results])

        return top_results

    def _compute_similarity_scores(self, query_text: str, corpus: list[str]) -> list[float]:
        if HAS_SKLEARN and len(corpus) >= 1:
            try:
                vectorizer = TfidfVectorizer(
                    tokenizer=tokenize,
                    token_pattern=None,
                    ngram_range=(1, 2),
                    sublinear_tf=True,
                )
                matrix = vectorizer.fit_transform(corpus + [query_text])
                sims = cosine_similarity(matrix[-1], matrix[:-1]).flatten()
                return [float(s) for s in sims]
            except Exception:
                return _pure_python_tfidf_scores(query_text, corpus)
        return _pure_python_tfidf_scores(query_text, corpus)

    def format_memory_context_for_prompt(self, matches: list[dict[str, Any]]) -> str:
        """Format retrieved resolved incidents into compact RAG context for Groq AI."""
        if not matches:
            return "No closely matching historical resolved incidents were found in long-term memory."

        blocks: list[str] = []
        for idx, m in enumerate(matches, start=1):
            source_label = m.get("memory_source", "SQLite Fallback")
            blocks.append(
                f"Historical Incident #{idx}: {m['incident_key']} — {m['title']} [Source: {source_label}]\n"
                f"  Match Score: {m['match_percent']}% | Category: {m['category']} | "
                f"Severity: {m['severity']} | Service: {m.get('affected_service') or 'N/A'}\n"
                f"  Effectiveness Rating: {int(round(m.get('effectiveness_score', 0.75) * 100))}% "
                f"({m.get('helpful_votes', 0)} helpful / {m.get('not_helpful_votes', 0)} not helpful)\n"
                f"  Symptoms: {m.get('description', '')}\n"
                f"  Root Cause: {m.get('root_cause') or 'Not recorded'}\n"
                f"  Resolution That Worked:\n{m.get('resolution_notes') or 'Not recorded'}\n"
                f"  Preventive Actions: {m.get('preventive_actions') or 'None recorded'}"
            )
        return "\n\n".join(blocks)
