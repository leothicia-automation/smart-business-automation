import json
import os
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2:latest")
OLLAMA_TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "60"))


def build_fallback_reply(question: str, context: dict[str, Any]) -> str:
    summary = context.get("summary", {})
    currency = summary.get("currency", "EUR")
    top_leads = summary.get("top_5_leads", [])

    lines = [
        "Mode secours actif (Ollama indisponible ou hors délai) — chiffres issus de SQLite :",
        f"- Prospects qualifiés : {summary.get('total_leads', 0)} (score moyen : {summary.get('average_score', 0)}/100)",
        f"- Pipeline ouvert : {summary.get('pipeline_open_value', 0)} {currency}",
        f"- CA gagné : {summary.get('won_revenue', 0)} {currency} (conversion : {summary.get('conversion_rate_pct', 0)}%)",
    ]

    if top_leads:
        lines.append("- Meilleurs prospects :")
        for lead in top_leads:
            lines.append(
                f"  • #{lead['request_id']} {lead['name']} ({lead['company']}) — "
                f"score {lead['score']}/100, {lead['sales_status']}, {lead['deal_value']} {currency}"
            )

    return "\n".join(lines)


def generate_copilot_reply(
    question: str,
    context: dict[str, Any],
    history: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    system_prompt = (
        "Tu es SmartLead AI Copilot, assistant commercial B2B factuel. "
        "Règles strictes : utilise UNIQUEMENT les données fournies dans le contexte CRM. "
        "N'invente jamais de chiffres, de montants, de statuts ou de prospects. "
        "Réponds en français, de manière concise, structurée et actionnable."
    )

    messages: list[dict[str, str]] = [
        {"role": "system", "content": system_prompt},
        {
            "role": "system",
            "content": "CONTEXTE CRM (SOURCE DE VÉRITÉ) :\n" + context.get("context_text", ""),
        },
    ]

    for turn in (history or [])[-6:]:
        role = turn.get("role")
        content = (turn.get("content") or "").strip()
        if role in {"user", "assistant"} and content:
            messages.append({"role": role, "content": content})

    messages.append({"role": "user", "content": question})

    payload = {
        "model": OLLAMA_MODEL,
        "messages": messages,
        "stream": False,
        "options": {
            "temperature": 0.2,
            "num_predict": 300,
        },
    }

    start = time.perf_counter()
    req = Request(
        f"{OLLAMA_BASE_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urlopen(req, timeout=OLLAMA_TIMEOUT_SECONDS) as resp:
            raw_body = resp.read().decode("utf-8")
        data = json.loads(raw_body)
        reply = (data.get("message") or {}).get("content", "").strip()
        latency_ms = round((time.perf_counter() - start) * 1000, 1)

        if not reply:
            return {
                "reply": build_fallback_reply(question, context),
                "model": OLLAMA_MODEL,
                "provider": "fallback",
                "latency_ms": latency_ms,
                "error": "Réponse vide d'Ollama.",
            }

        return {
            "reply": reply,
            "model": data.get("model") or OLLAMA_MODEL,
            "provider": "ollama",
            "latency_ms": latency_ms,
            "error": None,
        }
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        return {
            "reply": build_fallback_reply(question, context),
            "model": OLLAMA_MODEL,
            "provider": "fallback",
            "latency_ms": latency_ms,
            "error": str(exc),
        }

