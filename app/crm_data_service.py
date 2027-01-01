import json
import sqlite3
from typing import Any

OPEN_SALES_STATUSES = {"nouveau", "contacte", "negociation"}


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        return max(0.0, float(value or default))
    except (TypeError, ValueError):
        return default


def _parse_qualification_json(raw: Any) -> dict[str, Any]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}
    return {}


def fetch_copilot_leads(
    db: sqlite3.Connection,
    request_id: int | None = None,
    limit: int = 15,
) -> list[dict[str, Any]]:
    sql = """
        SELECT
            q.request_id,
            q.qualification_json,
            q.created_at AS qualified_at,
            r.name,
            r.email,
            r.company,
            r.industry,
            r.employees,
            r.service_interest,
            r.message,
            r.validation_status,
            r.sales_status,
            r.deal_value
        FROM qualifications q
        JOIN requests r ON r.id = q.request_id
        WHERE q.id IN (
            SELECT MAX(id) FROM qualifications GROUP BY request_id
        )
    """
    params: list[Any] = []
    if request_id is not None:
        sql += " AND q.request_id = ?"
        params.append(request_id)

    rows = db.execute(sql, params).fetchall()
    leads: list[dict[str, Any]] = []

    for row in rows:
        item = dict(row)
        qual = _parse_qualification_json(item.get("qualification_json"))
        score = int(round(_safe_float(qual.get("score"))))
        deal_value = _safe_float(item.get("deal_value"))

        leads.append({
            "request_id": item["request_id"],
            "name": item.get("name") or qual.get("prospect_name") or "Non renseigné",
            "email": item.get("email") or qual.get("email") or "",
            "company": item.get("company") or qual.get("company") or "Non renseignée",
            "industry": item.get("industry") or qual.get("industry") or "Non renseigné",
            "employees": item.get("employees"),
            "service_interest": item.get("service_interest") or "",
            "score": score,
            "priority": str(qual.get("priority") or "Normale"),
            "commercial_potential": str(qual.get("commercial_potential") or "Moyen"),
            "validation_status": str(item.get("validation_status") or "pending").lower(),
            "sales_status": str(item.get("sales_status") or "nouveau").lower(),
            "deal_value": deal_value,
            "main_need": str(qual.get("main_need") or ""),
            "score_justification": str(qual.get("score_justification") or ""),
            "next_action": str(qual.get("next_action") or ""),
            "missing_information": qual.get("missing_information") or [],
            "qualified_at": item.get("qualified_at"),
        })

    leads.sort(key=lambda lead: (lead["score"], lead["deal_value"]), reverse=True)
    return leads if request_id is not None else leads[:limit]


def build_crm_summary(leads: list[dict[str, Any]], currency: str = "EUR") -> dict[str, Any]:
    total = len(leads)
    avg_score = round(sum(l["score"] for l in leads) / total, 1) if total else 0.0
    pipeline_value = sum(
        l["deal_value"] for l in leads if l["sales_status"] in OPEN_SALES_STATUSES
    )
    won_leads = [l for l in leads if l["sales_status"] == "gagne"]
    lost_leads = [l for l in leads if l["sales_status"] == "perdu"]
    won_revenue = sum(l["deal_value"] for l in won_leads)
    closed = len(won_leads) + len(lost_leads)
    conversion_rate = round((len(won_leads) / closed) * 100, 1) if closed else 0.0

    return {
        "total_leads": total,
        "average_score": avg_score,
        "pipeline_open_value": round(pipeline_value, 2),
        "won_revenue": round(won_revenue, 2),
        "currency": currency,
        "won_count": len(won_leads),
        "lost_count": len(lost_leads),
        "conversion_rate_pct": conversion_rate,
        "urgent_count": sum(
            1 for l in leads if l["priority"].strip().lower() == "urgente"
        ),
        "pending_validation_count": sum(
            1 for l in leads if l["validation_status"] == "pending"
        ),
        "top_5_leads": [
            {
                "request_id": l["request_id"],
                "name": l["name"],
                "company": l["company"],
                "score": l["score"],
                "priority": l["priority"],
                "validation_status": l["validation_status"],
                "sales_status": l["sales_status"],
                "deal_value": l["deal_value"],
            }
            for l in leads[:5]
        ],
    }


def build_copilot_context(
    db: sqlite3.Connection,
    request_id: int | None = None,
    limit: int = 15,
    currency: str = "EUR",
) -> dict[str, Any]:
    all_leads = fetch_copilot_leads(db, request_id=None, limit=1000)
    summary = build_crm_summary(all_leads, currency=currency)

    if request_id is not None:
        focus_leads = fetch_copilot_leads(db, request_id=request_id, limit=1)
    else:
        focus_leads = all_leads[:limit]

    lines = [
        f"Total prospects: {summary['total_leads']} | Score moyen: {summary['average_score']}/100",
        f"Pipeline ouvert: {summary['pipeline_open_value']} {currency} | CA gagné: {summary['won_revenue']} {currency}",
        f"Gagnés: {summary['won_count']} | Perdus: {summary['lost_count']} | Conversion: {summary['conversion_rate_pct']}%",
        "",
        "Prospects sélectionnés :",
    ]
    for lead in focus_leads:
        lines.append(
            f"- [ID {lead['request_id']}] {lead['name']} ({lead['company']}, {lead['industry']}) | "
            f"Score: {lead['score']}/100 | Priorité: {lead['priority']} | "
            f"Validation: {lead['validation_status']} | Suivi: {lead['sales_status']} | "
            f"Montant: {lead['deal_value']} {currency} | Besoin: {lead['main_need']} | "
            f"Action: {lead['next_action']}"
        )

    return {
        "summary": summary,
        "leads": focus_leads,
        "context_text": "\n".join(lines),
    }

def get_pipeline_summary_sqlite(db_path: str = "requests.db") -> dict:
    import sqlite3
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        total_row = conn.execute(
            "SELECT COUNT(*) AS count, COALESCE(SUM(deal_value), 0) AS total_value FROM requests"
        ).fetchone()
        top_rows = conn.execute(
            """
            SELECT id AS request_id, name, company, sales_status, COALESCE(deal_value, 0) AS deal_value
            FROM requests
            ORDER BY COALESCE(deal_value, 0) DESC, id DESC
            LIMIT 5
            """
        ).fetchall()
    return {
        "count": total_row["count"] if total_row else 0,
        "total_value": float(total_row["total_value"] or 0),
        "top_5": [dict(r) for r in top_rows],
    }

def format_pipeline_summary_md(db_path: str = "requests.db") -> str:
    summary = get_pipeline_summary_sqlite(db_path=db_path)
    lines = [
        f"Pipeline actif : {summary['count']} prospects — valeur totale : {summary['total_value']:,.0f}",
        "",
        "Top 5 prospects :",
    ]
    for row in summary["top_5"]:
        lines.append(
            f"- #{row['request_id']} {row['name']} ({row['company']}) — {row['sales_status']} — {float(row['deal_value']):,.0f}"
        )
    return "\n".join(lines)
