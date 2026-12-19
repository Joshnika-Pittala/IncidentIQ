"""Groq API incident analysis engine with context-aware memory RAG and honest fallback."""

from __future__ import annotations

import json
import re
from typing import Any

from config import get_groq_api_key, get_groq_model

try:
    from groq import Groq

    HAS_GROQ = True
except ImportError:
    HAS_GROQ = False


def _sanitize_error_text(text: str) -> str:
    """Redact any potential API keys before surfacing errors in logs or UI."""
    redacted = re.sub(r"gsk_[A-Za-z0-9_\-]{8,}", "[REDACTED]", str(text))
    api_key = get_groq_api_key()
    if api_key and api_key in redacted:
        redacted = redacted.replace(api_key, "[REDACTED]")
    return redacted[:220]


def verify_groq_connection() -> dict[str, Any]:
    """Perform a lightweight live Groq API request to verify connectivity and model access."""
    api_key = get_groq_api_key()
    model = get_groq_model()
    if not HAS_GROQ:
        return {
            "live": False,
            "model": model,
            "reason": "groq SDK is not installed.",
        }
    if not api_key:
        return {
            "live": False,
            "model": model,
            "reason": "GROQ_API_KEY is not set in environment (.env).",
        }
    try:
        client = Groq(api_key=api_key, timeout=10.0)
        models_resp = client.models.list()
        available_ids = {m.id for m in (getattr(models_resp, "data", None) or [])}
        if available_ids and model not in available_ids:
            return {
                "live": False,
                "model": model,
                "reason": f"Model '{model}' is not available for this Groq API key.",
            }
        return {
            "live": True,
            "model": model,
            "reason": f"Connected to Groq API. Model {model} verified.",
        }
    except Exception as exc:
        return {
            "live": False,
            "model": model,
            "reason": f"{type(exc).__name__}: {_sanitize_error_text(str(exc))}",
        }


def get_groq_status(live_check: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return honest configuration/live status for Groq API integration."""
    api_key = get_groq_api_key()
    model = get_groq_model()
    if not HAS_GROQ:
        return {
            "configured": False,
            "live": False,
            "model": model,
            "label": "SDK Missing",
            "detail": "Install groq to enable live Groq analysis.",
        }
    if not api_key:
        return {
            "configured": False,
            "live": False,
            "model": model,
            "label": "API Key Unset",
            "detail": "Set GROQ_API_KEY in .env to enable live Groq analysis. Local memory fallback is active.",
        }
    if live_check is not None:
        if live_check.get("live"):
            return {
                "configured": True,
                "live": True,
                "model": model,
                "label": f"Groq Live ({model})",
                "detail": live_check.get("reason", f"Groq API verified with model {model}."),
            }
        return {
            "configured": True,
            "live": False,
            "model": model,
            "label": "Groq Unavailable",
            "detail": f"Groq API check failed ({live_check.get('reason', 'unknown error')}). Local memory fallback is active.",
        }
    return {
        "configured": True,
        "live": False,
        "model": model,
        "label": f"Configured ({model})",
        "detail": f"GROQ_API_KEY loaded from environment for model {model}. Run analysis to verify live connectivity.",
    }


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _parse_json_response(raw_text: str) -> dict[str, Any]:
    cleaned = _strip_code_fences(raw_text)
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
    if match:
        data = json.loads(match.group(0))
        if isinstance(data, dict):
            return data
    raise ValueError("Groq returned a response that could not be parsed as JSON.")


def _normalize_analysis(
    data: dict[str, Any],
    similar_incidents: list[dict[str, Any]],
    model_used: str,
    analysis_source: str,
    error_notice: str = "",
) -> dict[str, Any]:
    """Ensure every field expected by the UI and DB has a clean, valid shape."""
    causes = data.get("probable_causes", [])
    norm_causes: list[dict[str, str]] = []
    for c in causes if isinstance(causes, list) else []:
        if isinstance(c, dict):
            norm_causes.append(
                {
                    "cause": str(c.get("cause", "Unknown cause")).strip(),
                    "confidence": str(c.get("confidence", "Medium")).strip(),
                    "reasoning": str(c.get("reasoning", "")).strip(),
                }
            )
        elif str(c).strip():
            norm_causes.append({"cause": str(c).strip(), "confidence": "Medium", "reasoning": ""})

    steps = data.get("troubleshooting_steps", [])
    norm_steps: list[dict[str, str]] = []
    for idx, s in enumerate(steps if isinstance(steps, list) else [], start=1):
        if isinstance(s, dict):
            norm_steps.append(
                {
                    "step": str(s.get("step", f"Step {idx}")).strip(),
                    "action": str(s.get("action", "")).strip(),
                    "expected_outcome": str(s.get("expected_outcome", "")).strip(),
                }
            )
        elif str(s).strip():
            norm_steps.append({"step": f"Step {idx}", "action": str(s).strip(), "expected_outcome": ""})

    preventive = data.get("preventive_measures", [])
    norm_preventive = [str(p).strip() for p in (preventive if isinstance(preventive, list) else []) if str(p).strip()]

    memory_refs = data.get("memory_context_used", [])
    if not isinstance(memory_refs, list) or not memory_refs:
        memory_refs = [
            {
                "incident_key": m["incident_key"],
                "title": m["title"],
                "match_percent": m.get("match_percent", 0),
                "how_applied": (
                    f"Matched on {', '.join(m.get('match_reasons', ['historical similarity'])[:2])}."
                ),
            }
            for m in similar_incidents
        ]

    return {
        "model_used": model_used,
        "analysis_source": analysis_source,
        "summary": str(data.get("summary", "")).strip(),
        "probable_causes": norm_causes,
        "troubleshooting_steps": norm_steps,
        "recommended_resolution": str(data.get("recommended_resolution", "")).strip(),
        "preventive_measures": norm_preventive,
        "risk_assessment": str(data.get("risk_assessment", "")).strip(),
        "memory_context_used": memory_refs,
        "error_notice": error_notice,
    }


def _build_local_fallback_analysis(
    title: str,
    description: str,
    category: str,
    severity: str,
    affected_service: str,
    similar_incidents: list[dict[str, Any]],
    error_notice: str,
) -> dict[str, Any]:
    """Generate a transparent, memory-driven fallback analysis when Groq is unavailable."""
    svc = affected_service or "affected service"
    if similar_incidents:
        top = similar_incidents[0]
        summary = (
            f"This {severity.lower()} {category.lower()} incident on {svc} strongly resembles "
            f"{top['incident_key']} ('{top['title']}', {top['match_percent']}% similarity match). "
            f"Historical resolutions indicate checking for the same root-cause pattern first."
        )
        probable_causes = []
        for idx, m in enumerate(similar_incidents[:3]):
            conf = "High" if m.get("match_percent", 0) >= 45 and idx == 0 else ("Medium" if m.get("match_percent", 0) >= 22 else "Low")
            cause_text = m.get("root_cause") or f"Pattern observed in {m['incident_key']} ({m['title']})"
            probable_causes.append(
                {
                    "cause": cause_text[:220],
                    "confidence": conf,
                    "reasoning": (
                        f"Derived from resolved incident {m['incident_key']} "
                        f"({m['match_percent']}% match, {int(round(m.get('effectiveness_score', 0.75) * 100))}% effectiveness)."
                    ),
                }
            )

        troubleshooting_steps: list[dict[str, str]] = [
            {
                "step": "Verify scope and blast radius",
                "action": f"Check error rates, latency, and recent deployments for {svc} in the last 30-60 minutes.",
                "expected_outcome": "Confirm whether issue correlates with traffic spike, config change, or new release.",
            }
        ]
        # Extract numbered steps from top historical resolution if available
        raw_lines = [ln.strip() for ln in str(top.get("resolution_notes", "")).splitlines() if ln.strip()]
        for idx, line in enumerate(raw_lines[:4], start=2):
            cleaned_line = re.sub(r"^\d+[\).\s]+", "", line)
            troubleshooting_steps.append(
                {
                    "step": f"Historical play {idx - 1} (from {top['incident_key']})",
                    "action": cleaned_line,
                    "expected_outcome": "Aligns with the verified fix that resolved a similar past incident.",
                }
            )

        recommended_resolution = (
            f"Start by validating whether the root cause from {top['incident_key']} applies here:\n"
            f"{top.get('root_cause', 'See historical notes.')}\n\n"
            f"Previously verified resolution:\n{top.get('resolution_notes', 'No resolution notes recorded.')}"
        )

        preventive_measures: list[str] = []
        for m in similar_incidents[:3]:
            pa = str(m.get("preventive_actions", "")).strip()
            if pa:
                preventive_measures.append(f"[{m['incident_key']}] {pa}")
        if not preventive_measures:
            preventive_measures.append("Add targeted monitoring and alerting once root cause is confirmed.")

        memory_context = [
            {
                "incident_key": m["incident_key"],
                "title": m["title"],
                "match_percent": m.get("match_percent", 0),
                "how_applied": (
                    f"Used root cause & resolution steps ({', '.join(m.get('match_reasons', ['text similarity'])[:2])})."
                ),
            }
            for m in similar_incidents
        ]
    else:
        summary = (
            f"This is a {severity.lower()} severity {category.lower()} incident affecting {svc}. "
            f"No closely matching resolved incidents were found in long-term memory yet; once resolved, "
            f"saving resolution notes will teach IncidentIQ to recognize this pattern automatically."
        )
        probable_causes = [
            {
                "cause": f"Recent deployment, dependency failure, or resource saturation affecting {svc}",
                "confidence": "Medium",
                "reasoning": f"Standard triage hypothesis for {category} incidents without prior memory matches.",
            },
            {
                "cause": "Configuration drift, expired credentials/certs, or traffic spike",
                "confidence": "Low",
                "reasoning": "Common secondary cause when symptoms appear suddenly.",
            },
        ]
        troubleshooting_steps = [
            {
                "step": "Inspect recent changes",
                "action": f"Review recent deployments, feature flags, and config changes for {svc}.",
                "expected_outcome": "Identify any change introduced right before symptoms began.",
            },
            {
                "step": "Check logs and resource metrics",
                "action": f"Inspect error logs, CPU/memory, connection pools, and dependency latency for {svc}.",
                "expected_outcome": "Isolate the failing component or bottleneck.",
            },
            {
                "step": "Apply safe mitigation",
                "action": "Roll back suspect release, scale capacity, or isolate failing dependency if user impact is active.",
                "expected_outcome": "Restore service health before conducting deeper root-cause investigation.",
            },
        ]
        recommended_resolution = (
            "Isolate the failing component using logs and metrics, mitigate active user impact, "
            "and record detailed resolution notes in the Resolution Center so IncidentIQ learns this pattern."
        )
        preventive_measures = [
            "Capture runbook steps and root cause in IncidentIQ Resolution Center.",
            "Add SLI/SLO alerts tailored to the symptoms detected in this incident.",
        ]
        memory_context = []

    risk_map = {
        "Critical": "High immediate business/customer impact likely. Prioritize mitigation and executive/on-call communication.",
        "High": "Significant service degradation possible. Assign dedicated owner and monitor SLA impact closely.",
        "Medium": "Moderate or localized impact. Resolve promptly before escalation during peak traffic.",
        "Low": "Low operational urgency. Schedule fix and verify no hidden systemic risk.",
    }

    return _normalize_analysis(
        {
            "summary": summary,
            "probable_causes": probable_causes,
            "troubleshooting_steps": troubleshooting_steps,
            "recommended_resolution": recommended_resolution,
            "preventive_measures": preventive_measures,
            "risk_assessment": risk_map.get(severity, "Assess customer impact and error budget burn rate."),
            "memory_context_used": memory_context,
        },
        similar_incidents=similar_incidents,
        model_used="local-memory-heuristic",
        analysis_source="Local Memory Fallback (Groq Unavailable)",
        error_notice=error_notice,
    )


def analyze_incident(
    title: str,
    description: str,
    category: str,
    severity: str,
    affected_service: str,
    tags: str,
    similar_incidents: list[dict[str, Any]],
    formatted_memory_context: str,
) -> dict[str, Any]:
    """Analyze an incident using Groq API + retrieved long-term memory context.

    Falls back honestly to a memory-based local heuristic if GROQ_API_KEY is unset
    or the Groq API call fails.
    """
    api_key = get_groq_api_key()
    model_name = get_groq_model()

    if not HAS_GROQ:
        return _build_local_fallback_analysis(
            title,
            description,
            category,
            severity,
            affected_service,
            similar_incidents,
            error_notice="groq SDK is not installed. Run `pip install groq` for live Groq AI analysis.",
        )

    if not api_key:
        return _build_local_fallback_analysis(
            title,
            description,
            category,
            severity,
            affected_service,
            similar_incidents,
            error_notice="GROQ_API_KEY is not set in environment (.env). Showing memory-powered local fallback analysis.",
        )

    prompt = f"""You are IncidentIQ, an expert Site Reliability Engineer (SRE) and incident commander.
Analyze the following NEW INCIDENT using the retrieved HISTORICAL RESOLVED INCIDENTS from long-term memory.
Ground your recommendations in what actually worked previously when relevant, and clearly explain why.
Be concrete, actionable, and concise.

=== NEW INCIDENT ===
Title: {title}
Category: {category}
Severity: {severity}
Affected Service: {affected_service or 'Not specified'}
Tags: {tags or 'None'}
Description:
{description}

=== LONG-TERM MEMORY: SIMILAR RESOLVED INCIDENTS ===
{formatted_memory_context}

Return STRICT JSON matching this exact schema (no markdown fences, no extra prose):
{{
  "summary": "Clear 2-3 sentence explanation of what is likely happening and why.",
  "risk_assessment": "1-2 sentences assessing urgency, blast radius, and user impact.",
  "probable_causes": [
    {{
      "cause": "Short title of probable cause",
      "confidence": "High | Medium | Low",
      "reasoning": "Evidence from description and/or historical incidents"
    }}
  ],
  "troubleshooting_steps": [
    {{
      "step": "Short step label",
      "action": "Specific command, query, or check to perform",
      "expected_outcome": "What confirms or rules out the hypothesis"
    }}
  ],
  "recommended_resolution": "Clear step-by-step recommended fix informed by historical resolutions.",
  "preventive_measures": [
    "Specific follow-up monitoring, architecture, or process improvement"
  ],
  "memory_context_used": [
    {{
      "incident_key": "INC-1001",
      "title": "Historical title",
      "match_percent": 75,
      "how_applied": "How this historical resolution shaped your diagnosis"
    }}
  ]
}}
"""

    try:
        client = Groq(api_key=api_key, timeout=45.0)
        response = client.chat.completions.create(
            model=model_name,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are IncidentIQ, an expert Site Reliability Engineer (SRE) and incident commander. "
                        "Always respond with a single valid JSON object matching the exact schema requested."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.25,
            response_format={"type": "json_object"},
        )
        choices = getattr(response, "choices", None) or []
        message = getattr(choices[0], "message", None) if choices else None
        raw_text = getattr(message, "content", "") or ""
        if not raw_text.strip():
            raise ValueError("Empty response received from Groq API.")
        parsed = _parse_json_response(raw_text)
        return _normalize_analysis(
            parsed,
            similar_incidents=similar_incidents,
            model_used=model_name,
            analysis_source=f"Groq Live ({model_name})",
            error_notice="",
        )
    except Exception as exc:
        err_msg = (
            f"Groq API call failed ({type(exc).__name__}: {_sanitize_error_text(str(exc))}). "
            "Showing memory-powered local fallback analysis."
        )
        return _build_local_fallback_analysis(
            title,
            description,
            category,
            severity,
            affected_service,
            similar_incidents,
            error_notice=err_msg,
        )
