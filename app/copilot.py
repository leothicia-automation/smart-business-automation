import json
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Literal
from urllib.request import Request, urlopen

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.copilot_memory_service import list_copilot_messages, save_copilot_message
from app.copilot_service import answer_copilot_question
from app.crm_data_service import build_copilot_context

BASE_DIR = Path(__file__).resolve().parent.parent
DB = os.getenv("SMARTLEAD_DB", str(BASE_DIR / "requests.db"))
DEAL_CURRENCY = os.getenv("DEAL_CURRENCY", "EUR")
DEAL_CURRENCY_SYMBOL = os.getenv("DEAL_CURRENCY_SYMBOL", "€")

PIPELINE_SUMMARY_RE = re.compile(
    r"\b("
    r"top|meilleur(?:s)?|classement|pipeline|portefeuille|"
    r"sant[ée]\s+commerciale|taux\s+de\s+conversion|valeur\s+totale|"
    r"r[ée]sum[ée]\s+(?:du\s+)?pipeline|5\s+meilleurs"
    r")\b",
    re.IGNORECASE,
)

router = APIRouter(prefix="/copilot", tags=["AI Sales Copilot"])


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def _format_amount(amount: float) -> str:
    return f"{amount:,.2f}".replace(",", " ").replace(".", ",")


def build_sqlite_pipeline_summary(db: sqlite3.Connection, limit: int = 5) -> str:
    rows = db.execute(
        """
        SELECT
            r.id,
            r.name,
            r.email,
            r.company,
            r.industry,
            r.employees,
            r.sales_status,
            r.validation_status,
            r.deal_value,
            q.qualification_json
        FROM requests r
        LEFT JOIN qualifications q
          ON q.id = (
              SELECT id
              FROM qualifications
              WHERE request_id = r.id
              ORDER BY id DESC
              LIMIT 1
          )
        ORDER BY r.id ASC
        """
    ).fetchall()

    if not rows:
        return "Aucun prospect enregistré dans la base SQLite (requests.db)."

    enriched: list[dict[str, Any]] = []
    total_pipeline = 0.0
    won_value = 0.0
    scores: list[float] = []

    for row in rows:
        score: int | None = None
        if row["qualification_json"]:
            try:
                parsed = json.loads(row["qualification_json"])
                raw_score = parsed.get("score")
                if isinstance(raw_score, (int, float)):
                    score = int(raw_score)
                    scores.append(float(score))
            except (ValueError, TypeError):
                score = None

        deal_val = float(row["deal_value"] or 0.0)
        sales_status = (row["sales_status"] or "nouveau").strip()
        total_pipeline += deal_val
        if sales_status == "gagne":
            won_value += deal_val

        enriched.append(
            {
                "id": row["id"],
                "name": row["name"],
                "company": row["company"] or "Entreprise non renseignée",
                "industry": row["industry"] or "Secteur non renseigné",
                "sales_status": sales_status,
                "validation_status": row["validation_status"] or "pending",
                "deal_value": deal_val,
                "score": score,
            }
        )

    ranked = sorted(
        enriched,
        key=lambda item: (
            item["score"] if item["score"] is not None else -1,
            item["deal_value"],
            -item["id"],
        ),
        reverse=True,
    )[: max(1, min(limit, len(enriched)))]

    avg_score_txt = (
        f"{sum(scores) / len(scores):.1f}/100".replace(".", ",")
        if scores
        else "N/A"
    )

    lines = [
        f"Synthèse SQLite vérifiée ({len(enriched)} prospects, pipeline total : {_format_amount(total_pipeline)} {DEAL_CURRENCY_SYMBOL}, gagné : {_format_amount(won_value)} {DEAL_CURRENCY_SYMBOL}, score moyen : {avg_score_txt}) :",
        "",
    ]
    for rank, lead in enumerate(ranked, start=1):
        score_txt = f"{lead['score']}/100" if lead["score"] is not None else "N/A"
        lines.append(
            f"{rank}. [ID {lead['id']}] {lead['name']} ({lead['company']}, {lead['industry']}) "
            f"— Score : {score_txt} | Statut : {lead['sales_status']} | "
            f"Valeur : {_format_amount(lead['deal_value'])} {DEAL_CURRENCY_SYMBOL}"
        )

    return "\n".join(lines)


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class CopilotChatRequest(BaseModel):
    question: str = Field(min_length=2, max_length=1000)
    request_id: int | None = Field(default=None, gt=0)
    kind: str = Field(default="chat", max_length=32)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
    limit: int = Field(default=15, ge=1, le=50)


@router.get("/health")
def copilot_health() -> dict[str, Any]:
    model = os.getenv("OLLAMA_MODEL", "llama3.2:latest")
    base_url = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
    try:
        req = Request(f"{base_url.rstrip('/')}/api/tags", method="GET")
        with urlopen(req, timeout=3) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        models = [m.get("name", "") for m in payload.get("models", [])]
        online = any(m == model or m.startswith(f"{model}:") for m in models)
        return {
            "provider": "ollama" if online else "fallback",
            "model": model,
            "online": online,
        }
    except (OSError, ValueError):
        return {
            "provider": "fallback",
            "model": model,
            "online": False,
        }


@router.get("/context")
def get_copilot_context(request_id: int | None = None, limit: int = 15):
    with closing(get_db()) as db:
        ctx = build_copilot_context(
            db,
            request_id=request_id,
            limit=limit,
            currency=DEAL_CURRENCY,
        )
        if request_id is not None and not ctx["leads"]:
            raise HTTPException(
                status_code=404,
                detail="Aucune qualification trouvée pour ce prospect.",
            )
        return ctx


@router.post("/chat")
def copilot_chat(payload: CopilotChatRequest) -> dict[str, Any]:
    with closing(get_db()) as db:
        try:
            msg_kind = payload.kind
            q_lower = payload.question.lower()
            if msg_kind == "chat" and any(
                k in q_lower for k in ("relance", "brouillon", "suivi post-signature", "email")
            ):
                msg_kind = "draft"

            if msg_kind != "draft" and PIPELINE_SUMMARY_RE.search(payload.question):
                answer = build_sqlite_pipeline_summary(db, limit=min(payload.limit, 5))
                result: dict[str, Any] = {
                    "answer": answer,
                    "provider": "sqlite",
                    "model": "requests.db",
                    "request_id": payload.request_id,
                }
            else:
                result = answer_copilot_question(
                    db=db,
                    question=payload.question,
                    request_id=payload.request_id,
                    history=[m.model_dump() for m in payload.history],
                    currency=DEAL_CURRENCY,
                    limit=payload.limit,
                )
                result.setdefault("provider", "ollama")

            provider = result.get("provider")
            save_copilot_message(
                payload.request_id,
                "user",
                payload.question,
                kind=msg_kind,
                provider=provider,
            )
            save_copilot_message(
                payload.request_id,
                "assistant",
                result.get("answer", ""),
                kind=msg_kind,
                provider=provider,
            )
            return result
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/history/{request_id}")
def get_copilot_history(
    request_id: int, limit: int = Query(default=20, ge=1, le=100)
) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "messages": list_copilot_messages(request_id=request_id, limit=limit),
    }