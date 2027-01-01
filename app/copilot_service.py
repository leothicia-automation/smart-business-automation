import sqlite3
from typing import Any

from app.crm_data_service import format_pipeline_summary_md,  build_copilot_context
from app.ollama_service import build_fallback_reply, generate_copilot_reply


def _extract_referenced_leads(
    reply: str,
    leads: list[dict[str, Any]],
    fallback_top: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    text = (reply or "").lower()
    matched: list[dict[str, Any]] = []

    for lead in leads:
        name = (lead.get("name") or "").lower()
        company = (lead.get("company") or "").lower()
        req_id = f"#{lead['request_id']}"
        id_tag = f"id {lead['request_id']}"

        if (
            req_id in text
            or id_tag in text
            or (name and name != "non renseigné" and name in text)
            or (company and company != "non renseignée" and company in text)
        ):
            matched.append({
                "request_id": lead["request_id"],
                "name": lead["name"],
                "company": lead["company"],
                "score": lead["score"],
                "priority": lead["priority"],
                "validation_status": lead["validation_status"],
                "sales_status": lead["sales_status"],
                "deal_value": lead["deal_value"],
                "next_action": lead.get("next_action", ""),
            })

    return matched[:5] if matched else fallback_top[:5]


def answer_copilot_question(
    db: sqlite3.Connection,
    question: str,
    request_id: int | None = None,
    history: list[dict[str, str]] | None = None,
    currency: str = "EUR",
    limit: int = 15,
) -> dict[str, Any]:
    clean_question = (question or "").strip()
    if not clean_question:
        raise ValueError("La question ne peut pas être vide.")

    q_norm = clean_question.lower()
    if request_id is None and any(k in q_norm for k in ("pipeline", "top 5", "top5", "valeur totale")):
        return {
            "answer": format_pipeline_summary_md(),
            "provider": "sqlite",
            "model": "requests.db",
        }

    context = build_copilot_context(
        db,
        request_id=request_id,
        limit=limit,
        currency=currency,
    )

    llm_result = generate_copilot_reply(
        question=clean_question,
        context=context,
        history=history,
    )

    referenced_leads = _extract_referenced_leads(
        reply=llm_result["reply"],
        leads=context["leads"],
        fallback_top=context["summary"].get("top_5_leads", []),
    )

    return {
        "question": clean_question,
        "reply": llm_result["reply"],
        "answer": (llm_result.get("reply") or build_fallback_reply(clean_question, context)),
        "model": llm_result["model"],
        "provider": llm_result["provider"],
        "latency_ms": llm_result["latency_ms"],
        "error": llm_result["error"],
        "summary": context["summary"],
        "referenced_leads": referenced_leads,
    }

