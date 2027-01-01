import json
import os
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

router = APIRouter(prefix="/copilot", tags=["AI Sales Copilot"])


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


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
            result = answer_copilot_question(
                db=db,
                question=payload.question,
                request_id=payload.request_id,
                history=[m.model_dump() for m in payload.history],
                currency=DEAL_CURRENCY,
                limit=payload.limit,
            )
            msg_kind = payload.kind
            if msg_kind == "chat" and any(k in payload.question.lower() for k in ("relance", "brouillon", "suivi post-signature", "email")):
                msg_kind = "draft"
            save_copilot_message(payload.request_id, "user", payload.question, kind=msg_kind, provider=result.get("provider"))
            save_copilot_message(payload.request_id, "assistant", result.get("answer", ""), kind=msg_kind, provider=result.get("provider"))
            return result
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/history/{request_id}")
def get_copilot_history(request_id: int, limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
    return {
        "request_id": request_id,
        "messages": list_copilot_messages(request_id=request_id, limit=limit),
    }
