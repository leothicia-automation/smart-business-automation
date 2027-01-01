from csv import writer as csv_writer
from datetime import datetime, timedelta, timezone
from io import StringIO
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any, Literal
from urllib.request import Request, urlopen

from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field

from app.copilot import router as copilot_router


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
DB = os.getenv("SMARTLEAD_DB", str(BASE_DIR / "requests.db"))
STATIC_DIR = Path(os.getenv("SMARTLEAD_STATIC_DIR", str(BASE_DIR / "static")))
N8N_URL = os.getenv("N8N_URL", "http://localhost:5678/webhook/new-request")
WEBHOOK_SECRET = os.getenv("N8N_WEBHOOK_SECRET", "")
API_KEY = os.getenv("SMARTLEAD_API_KEY", "")
OUTBOUND_WEBHOOK_URL = os.getenv("OUTBOUND_WEBHOOK_URL", "").strip()
OUTBOUND_WEBHOOK_TIMEOUT = float(os.getenv("OUTBOUND_WEBHOOK_TIMEOUT", "8"))

DEAL_CURRENCY = os.getenv("DEAL_CURRENCY", "EUR")
DEAL_CURRENCY_SYMBOL = os.getenv("DEAL_CURRENCY_SYMBOL", "€")

app = FastAPI(
    title="SmartLead AI Pro",
    description="Plateforme intelligente de qualification et de suivi commercial B2B",
    version="1.5.0",
)


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 30000")
    return conn


def init_db():
    with closing(get_db()) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                message TEXT NOT NULL
            )
        """)

        # Ajoute les colonnes manquantes sans effacer les données
        existing = {row["name"] for row in db.execute("PRAGMA table_info(requests)")}
        columns = {
            "company": "TEXT",
            "industry": "TEXT",
            "employees": "INTEGER",
            "service_interest": "TEXT",
            "status": "TEXT DEFAULT 'pending'",
            "n8n_status": "TEXT DEFAULT 'waiting'",
            "validation_status": "TEXT DEFAULT 'pending'",
            "validated_at": "DATETIME",
            "sales_status": "TEXT DEFAULT 'nouveau'",
            "deal_value": "REAL NOT NULL DEFAULT 0",
        }
        for column, definition in columns.items():
            if column not in existing:
                db.execute(f"ALTER TABLE requests ADD COLUMN {column} {definition}")

        db.execute("""
            CREATE TABLE IF NOT EXISTS qualifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                qualification_json TEXT NOT NULL,
                created_at DATETIME DEFAULT (datetime('now', '+3 hours')),
                FOREIGN KEY (request_id) REFERENCES requests(id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS validation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                comment TEXT,
                validated_at DATETIME DEFAULT (datetime('now', '+3 hours')),
                FOREIGN KEY (request_id) REFERENCES requests(id)
            )
        """)
        existing_val_cols = {
            row["name"] for row in db.execute("PRAGMA table_info(validation_history)")
        }
        if "comment" not in existing_val_cols:
            db.execute("ALTER TABLE validation_history ADD COLUMN comment TEXT")

        db.execute("""
            CREATE TABLE IF NOT EXISTS sales_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                comment TEXT,
                changed_at DATETIME DEFAULT (datetime('now', '+3 hours')),
                FOREIGN KEY (request_id) REFERENCES requests(id)
            )
        """)
        existing_sales_cols = {
            row["name"] for row in db.execute("PRAGMA table_info(sales_history)")
        }
        if "comment" not in existing_sales_cols:
            db.execute("ALTER TABLE sales_history ADD COLUMN comment TEXT")

        db.execute("""
            CREATE TABLE IF NOT EXISTS follow_ups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                due_at DATETIME NOT NULL,
                channel TEXT NOT NULL DEFAULT 'email',
                note TEXT,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at DATETIME DEFAULT (datetime('now', '+3 hours')),
                completed_at DATETIME,
                FOREIGN KEY (request_id) REFERENCES requests(id)
            )
        """)

        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_qualifications_request_id ON qualifications(request_id, id DESC)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_validation_history_request_id ON validation_history(request_id, id DESC)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_sales_history_request_id ON sales_history(request_id, id DESC)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_follow_ups_due_status ON follow_ups(status, due_at)"
        )
        db.execute(
            "CREATE INDEX IF NOT EXISTS idx_follow_ups_request_id ON follow_ups(request_id, id DESC)"
        )
        db.commit()


init_db()


# --------------------------------------------------
# DATA MODELS
# --------------------------------------------------

class QuoteRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    company: str | None = Field(default=None, max_length=150)
    industry: str | None = Field(default=None, max_length=100)
    employees: int | None = Field(default=None, ge=1, le=1000000)
    service_interest: str | None = Field(default=None, max_length=150)
    message: str = Field(min_length=10, max_length=2000)


class WebhookLeadPayload(QuoteRequest):
    source: str | None = Field(default="webhook", max_length=80)
    deal_value: float | None = Field(default=None, ge=0, le=1000000000000)


class QualificationPayload(BaseModel):
    request_id: int = Field(gt=0)
    qualification: dict[str, Any]


class ValidationDecision(BaseModel):
    validation_status: Literal["accepted", "rejected"]
    comment: str | None = Field(default=None, max_length=1000)


class SalesStatusDecision(BaseModel):
    sales_status: Literal["nouveau", "contacte", "negociation", "gagne", "perdu"]
    comment: str | None = Field(default=None, max_length=1000)


class DealValueDecision(BaseModel):
    deal_value: float = Field(ge=0, le=1000000000000)


class SendDraftPayload(BaseModel):
    subject: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=10000)
    target_sales_status: Literal["nouveau", "contacte", "negociation", "gagne", "perdu"] = "contacte"


class FollowUpCreate(BaseModel):
    request_id: int = Field(gt=0)
    days_offset: int = Field(default=3, ge=0, le=90)
    channel: Literal["email", "call", "linkedin", "whatsapp"] = "email"
    note: str | None = Field(default=None, max_length=1000)


# --------------------------------------------------
# OUTILS
# --------------------------------------------------

def verify_api_key(x_api_key: str | None):
    if API_KEY and x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Clé API invalide ou manquante.")


def get_prospect(db: sqlite3.Connection, request_id: int, must_be_qualified: bool = True):
    prospect = db.execute(
        "SELECT * FROM requests WHERE id = ?", (request_id,)
    ).fetchone()

    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect introuvable.")

    if must_be_qualified:
        qualified = db.execute(
            "SELECT id FROM qualifications WHERE request_id = ? LIMIT 1",
            (request_id,),
        ).fetchone()
        if not qualified:
            raise HTTPException(
                status_code=400,
                detail="Ce prospect n'a pas encore été qualifié par l'IA.",
            )

    return prospect


def eat_now_str(days_offset: int = 0) -> str:
    eat_tz = timezone(timedelta(hours=3))
    target = datetime.now(eat_tz) + timedelta(days=days_offset)
    return target.strftime("%Y-%m-%d %H:%M:%S")


# --------------------------------------------------
# N8N NOTIFICATION
# --------------------------------------------------

def update_n8n_status(request_id: int, n8n_status: str):
    with closing(get_db()) as db:
        db.execute(
            "UPDATE requests SET n8n_status = ? WHERE id = ?",
            (n8n_status, request_id),
        )
        db.commit()


def notify_n8n(data: dict):
    headers = {"Content-Type": "application/json"}
    if WEBHOOK_SECRET:
        headers["X-Webhook-Secret"] = WEBHOOK_SECRET

    try:
        req = Request(
            N8N_URL,
            data=json.dumps(data).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urlopen(req, timeout=10):
            update_n8n_status(data["id"], "sent")
    except (OSError, ValueError) as error:
        print("Erreur de notification n8n :", error)
        update_n8n_status(data["id"], "error")


def dispatch_outbound_draft(payload: dict[str, Any]) -> tuple[str, str]:
    if not OUTBOUND_WEBHOOK_URL:
        return "local_logged", "Envoi journalisé en local (OUTBOUND_WEBHOOK_URL non configuré)."

    headers = {"Content-Type": "application/json"}
    if WEBHOOK_SECRET:
        headers["X-Webhook-Secret"] = WEBHOOK_SECRET

    try:
        req = Request(
            OUTBOUND_WEBHOOK_URL,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urlopen(req, timeout=OUTBOUND_WEBHOOK_TIMEOUT):
            return "webhook_sent", "Brouillon transmis au webhook sortant."
    except (OSError, ValueError) as error:
        raise HTTPException(
            status_code=502,
            detail=f"Échec d'envoi vers le webhook sortant : {error}",
        ) from error


# --------------------------------------------------
# DEMANDES COMMERCIALES & INTAKE ENTREPRISE
# --------------------------------------------------

@app.post("/requests", status_code=201)
def create_request(request: QuoteRequest, tasks: BackgroundTasks):
    with closing(get_db()) as db:
        cursor = db.execute(
            """
            INSERT INTO requests (
                name, email, message, company,
                industry, employees, service_interest
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                request.name,
                str(request.email),
                request.message,
                request.company,
                request.industry,
                request.employees,
                request.service_interest,
            ),
        )
        request_id = cursor.lastrowid
        db.commit()

    data = request.model_dump(mode="json")
    data["id"] = request_id
    tasks.add_task(notify_n8n, data)

    return {
        "status": "saved",
        "id": request_id,
        "message": "Votre demande a bien été enregistrée.",
    }


@app.post("/webhooks/lead", status_code=201)
def ingest_webhook_lead(
    payload: WebhookLeadPayload,
    tasks: BackgroundTasks,
    x_api_key: str | None = Header(default=None),
):
    verify_api_key(x_api_key)

    normalized_email = str(payload.email).strip().lower()
    with closing(get_db()) as db:
        existing = db.execute(
            "SELECT id, deal_value FROM requests WHERE lower(email) = ? ORDER BY id ASC LIMIT 1",
            (normalized_email,),
        ).fetchone()

        if existing:
            request_id = existing["id"]
            merged_deal_value = (
                payload.deal_value
                if payload.deal_value is not None
                else existing["deal_value"]
            )
            db.execute(
                """
                UPDATE requests
                SET name = COALESCE(?, name),
                    company = COALESCE(?, company),
                    industry = COALESCE(?, industry),
                    employees = COALESCE(?, employees),
                    service_interest = COALESCE(?, service_interest),
                    deal_value = ?
                WHERE id = ?
                """,
                (
                    payload.name,
                    payload.company,
                    payload.industry,
                    payload.employees,
                    payload.service_interest,
                    merged_deal_value,
                    request_id,
                ),
            )
            db.commit()
            deduplicated = True
        else:
            cursor = db.execute(
                """
                INSERT INTO requests (
                    name, email, message, company,
                    industry, employees, service_interest, deal_value
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.name,
                    normalized_email,
                    payload.message,
                    payload.company,
                    payload.industry,
                    payload.employees,
                    payload.service_interest,
                    payload.deal_value or 0,
                ),
            )
            request_id = cursor.lastrowid
            db.commit()
            deduplicated = False

    data = payload.model_dump(mode="json")
    data["id"] = request_id
    tasks.add_task(notify_n8n, data)

    return {
        "status": "deduplicated_updated" if deduplicated else "created",
        "request_id": request_id,
        "source": payload.source or "webhook",
        "deduplicated": deduplicated,
    }


@app.get("/requests")
def get_requests():
    with closing(get_db()) as db:
        rows = db.execute("SELECT * FROM requests ORDER BY id DESC").fetchall()

    return {"total": len(rows), "requests": [dict(row) for row in rows]}


@app.get("/export/csv")
def export_pipeline_csv(
    sales_status: Literal["all", "nouveau", "contacte", "negociation", "gagne", "perdu"] = Query(default="all")
):
    query = """
        SELECT
            r.id,
            r.name,
            r.email,
            r.company,
            r.industry,
            r.employees,
            r.service_interest,
            r.sales_status,
            r.validation_status,
            r.deal_value,
            q.qualification_json
        FROM requests r
        LEFT JOIN qualifications q
            ON q.id = (
                SELECT MAX(id) FROM qualifications WHERE request_id = r.id
            )
    """
    params: list[Any] = []
    if sales_status != "all":
        query += " WHERE r.sales_status = ?"
        params.append(sales_status)
    query += " ORDER BY r.deal_value DESC, r.id DESC"

    with closing(get_db()) as db:
        rows = db.execute(query, params).fetchall()

    buffer = StringIO()
    buffer.write("\ufeff")
    writer = csv_writer(buffer, delimiter=";")
    writer.writerow([
        "id",
        "nom",
        "email",
        "entreprise",
        "secteur",
        "effectif",
        "service",
        "statut_commercial",
        "validation_humaine",
        "score_ia",
        f"valeur_{DEAL_CURRENCY.lower()}",
    ])

    for row in rows:
        score = ""
        if row["qualification_json"]:
            try:
                q_data = json.loads(row["qualification_json"])
                score = q_data.get("score", "")
            except (json.JSONDecodeError, TypeError):
                score = ""
        writer.writerow([
            row["id"],
            row["name"],
            row["email"],
            row["company"] or "",
            row["industry"] or "",
            row["employees"] or "",
            row["service_interest"] or "",
            row["sales_status"] or "nouveau",
            row["validation_status"] or "pending",
            score,
            row["deal_value"] or 0,
        ])

    filename = f"smartlead_pipeline_{sales_status}_{datetime.now().strftime('%Y%m%d')}.csv"
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# --------------------------------------------------
# QUALIFICATIONS IA
# --------------------------------------------------

@app.post("/qualification")
def save_qualification(
    payload: QualificationPayload,
    x_webhook_secret: str | None = Header(default=None),
):
    if WEBHOOK_SECRET and x_webhook_secret != WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="Secret webhook invalide.")

    serialized = json.dumps(payload.qualification, ensure_ascii=False)
    if len(serialized.encode("utf-8")) > 200_000:
        raise HTTPException(status_code=413, detail="Qualification trop volumineuse.")

    with closing(get_db()) as db:
        get_prospect(db, payload.request_id, must_be_qualified=False)
        db.execute(
            "INSERT INTO qualifications (request_id, qualification_json) VALUES (?, ?)",
            (payload.request_id, serialized),
        )
        db.execute(
            """
            UPDATE requests
            SET status = 'qualified',
                validation_status = 'pending',
                validated_at = NULL
            WHERE id = ?
            """,
            (payload.request_id,),
        )
        db.commit()

    return {
        "status": "success",
        "request_id": payload.request_id,
        "message": "Qualification IA enregistrée.",
    }


QUALIFICATION_SELECT = """
    SELECT
        q.id AS qualification_id,
        q.request_id,
        q.qualification_json,
        q.created_at,
        r.name,
        r.email,
        r.company,
        r.industry,
        r.employees,
        r.service_interest,
        r.message,
        r.status,
        r.validation_status,
        r.validated_at,
        r.sales_status,
        r.deal_value
    FROM qualifications q
    JOIN requests r ON r.id = q.request_id
"""


def to_result(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    item["qualification"] = json.loads(item.pop("qualification_json"))
    return item


@app.get("/qualifications")
def get_qualifications():
    with closing(get_db()) as db:
        rows = db.execute(
            QUALIFICATION_SELECT
            + """
            WHERE q.id IN (
                SELECT MAX(id) FROM qualifications GROUP BY request_id
            )
            ORDER BY q.id DESC
            """
        ).fetchall()

    return {
        "total": len(rows),
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "qualifications": [to_result(row) for row in rows],
    }


@app.get("/qualifications/{request_id}")
def get_qualification(request_id: int):
    with closing(get_db()) as db:
        row = db.execute(
            QUALIFICATION_SELECT
            + """
            WHERE q.request_id = ?
            ORDER BY q.id DESC
            LIMIT 1
            """,
            (request_id,),
        ).fetchone()

    if not row:
        raise HTTPException(
            status_code=404,
            detail="Aucune qualification trouvée pour cette demande.",
        )

    result = to_result(row)
    result["currency"] = DEAL_CURRENCY
    result["currency_symbol"] = DEAL_CURRENCY_SYMBOL
    return result


# --------------------------------------------------
# VALIDATION HUMAINE
# --------------------------------------------------

@app.patch("/qualifications/{request_id}/validation")
def validate_qualification(request_id: int, decision: ValidationDecision):
    with closing(get_db()) as db:
        previous_status = get_prospect(db, request_id)["validation_status"]
        new_status = decision.validation_status
        db.execute(
            """
            UPDATE requests
            SET validation_status = ?, validated_at = datetime('now', '+3 hours')
            WHERE id = ?
            """,
            (new_status, request_id),
        )
        db.execute(
            """
            INSERT INTO validation_history (request_id, previous_status, new_status, comment)
            VALUES (?, ?, ?, ?)
            """,
            (request_id, previous_status, new_status, decision.comment),
        )
        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "previous_status": previous_status,
        "validation_status": new_status,
        "comment": decision.comment,
        "message": "Prospect accepté." if new_status == "accepted" else "Prospect rejeté.",
    }


@app.get("/qualifications/{request_id}/history")
def get_validation_history(request_id: int):
    with closing(get_db()) as db:
        rows = db.execute(
            "SELECT * FROM validation_history WHERE request_id = ? ORDER BY id DESC",
            (request_id,),
        ).fetchall()

    return {
        "request_id": request_id,
        "total": len(rows),
        "history": [dict(row) for row in rows],
    }


# --------------------------------------------------
# SUIVI COMMERCIAL
# --------------------------------------------------

@app.post("/qualifications/{request_id}/send-draft")
def send_validated_draft(request_id: int, payload: SendDraftPayload):
    with closing(get_db()) as db:
        prospect = get_prospect(db, request_id)
        latest_q = db.execute(
            """
            SELECT qualification_json
            FROM qualifications
            WHERE request_id = ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (request_id,),
        ).fetchone()

        draft_email: dict[str, Any] = {}
        if latest_q and latest_q["qualification_json"]:
            try:
                q_data = json.loads(latest_q["qualification_json"])
                if isinstance(q_data.get("draft_email"), dict):
                    draft_email = q_data["draft_email"]
            except (json.JSONDecodeError, TypeError):
                draft_email = {}

        subject = (payload.subject or str(draft_email.get("subject") or "")).strip()
        body = (payload.body or str(draft_email.get("body") or "")).strip()
        if not subject and not body:
            raise HTTPException(
                status_code=400,
                detail="Aucun brouillon d'e-mail disponible pour ce prospect.",
            )

        outbound_payload = {
            "request_id": request_id,
            "name": prospect["name"],
            "email": prospect["email"],
            "company": prospect["company"],
            "subject": subject,
            "body": body,
            "target_sales_status": payload.target_sales_status,
            "sent_at": eat_now_str(0),
        }
        delivery_mode, delivery_message = dispatch_outbound_draft(outbound_payload)

        previous_status = prospect["sales_status"] or "nouveau"
        new_status = payload.target_sales_status
        comment = f"Brouillon envoyé ({delivery_mode}) : {subject[:120]}" if subject else f"Brouillon envoyé ({delivery_mode})"

        db.execute(
            "UPDATE requests SET sales_status = ? WHERE id = ?",
            (new_status, request_id),
        )
        db.execute(
            """
            INSERT INTO sales_history (request_id, previous_status, new_status, comment)
            VALUES (?, ?, ?, ?)
            """,
            (request_id, previous_status, new_status, comment),
        )
        db.commit()

    return {
        "status": "sent",
        "request_id": request_id,
        "delivery_mode": delivery_mode,
        "previous_status": previous_status,
        "sales_status": new_status,
        "message": f"{delivery_message} Statut mis à jour en {new_status}.",
    }


@app.patch("/qualifications/{request_id}/sales-status")
def update_sales_status(request_id: int, decision: SalesStatusDecision):
    with closing(get_db()) as db:
        previous_status = get_prospect(db, request_id)["sales_status"] or "nouveau"
        new_status = decision.sales_status
        db.execute(
            "UPDATE requests SET sales_status = ? WHERE id = ?",
            (new_status, request_id),
        )
        db.execute(
            """
            INSERT INTO sales_history (request_id, previous_status, new_status, comment)
            VALUES (?, ?, ?, ?)
            """,
            (request_id, previous_status, new_status, decision.comment),
        )
        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "previous_status": previous_status,
        "sales_status": new_status,
        "comment": decision.comment,
        "message": "Statut commercial mis à jour avec succès.",
    }


@app.patch("/qualifications/{request_id}/deal-value")
def update_deal_value(request_id: int, decision: DealValueDecision):
    with closing(get_db()) as db:
        get_prospect(db, request_id)
        db.execute(
            "UPDATE requests SET deal_value = ? WHERE id = ?",
            (decision.deal_value, request_id),
        )
        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "deal_value": decision.deal_value,
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "message": "Valeur commerciale mise à jour avec succès.",
    }


@app.get("/qualifications/{request_id}/sales-history")
def get_sales_history(request_id: int):
    with closing(get_db()) as db:
        get_prospect(db, request_id, must_be_qualified=False)
        rows = db.execute(
            "SELECT * FROM sales_history WHERE request_id = ? ORDER BY id DESC",
            (request_id,),
        ).fetchall()

    return {
        "request_id": request_id,
        "total": len(rows),
        "history": [dict(row) for row in rows],
    }


# --------------------------------------------------
# RELANCES PLANIFIÉES
# --------------------------------------------------

@app.post("/follow-ups", status_code=201)
def create_follow_up(payload: FollowUpCreate):
    with closing(get_db()) as db:
        lead = get_prospect(db, payload.request_id, must_be_qualified=False)

        duplicates = db.execute(
            """
            SELECT id, sales_status
            FROM requests
            WHERE lower(email) = lower(?) AND id != ?
            ORDER BY id ASC
            """,
            (lead["email"], lead["id"]),
        ).fetchall()

        existing = db.execute(
            """
            SELECT id, due_at
            FROM follow_ups
            WHERE request_id = ? AND status = 'pending'
            ORDER BY id DESC
            LIMIT 1
            """,
            (payload.request_id,),
        ).fetchone()
        if existing:
            raise HTTPException(
                status_code=409,
                detail=f"Une relance est déjà planifiée (#{existing['id']} pour le {existing['due_at']}).",
            )

        due_at = eat_now_str(payload.days_offset)
        cursor = db.execute(
            """
            INSERT INTO follow_ups (request_id, due_at, channel, note)
            VALUES (?, ?, ?, ?)
            """,
            (payload.request_id, due_at, payload.channel, payload.note),
        )
        db.commit()
        follow_up_id = cursor.lastrowid

    return {
        "status": "scheduled",
        "id": follow_up_id,
        "request_id": payload.request_id,
        "due_at": due_at,
        "channel": payload.channel,
        "note": payload.note,
        "follow_up_status": "pending",
        "duplicate_lead_ids": [row["id"] for row in duplicates],
    }


@app.get("/follow-ups")
def list_follow_ups(status: Literal["pending", "done", "all"] = "pending"):
    query = """
        SELECT
            f.id,
            f.request_id,
            f.due_at,
            f.channel,
            f.note,
            f.status,
            f.created_at,
            f.completed_at,
            r.name,
            r.email,
            r.company,
            r.sales_status,
            r.deal_value
        FROM follow_ups f
        JOIN requests r ON r.id = f.request_id
    """
    params: list[Any] = []
    if status != "all":
        query += " WHERE f.status = ?"
        params.append(status)
    query += " ORDER BY f.due_at ASC, f.id DESC"

    with closing(get_db()) as db:
        rows = db.execute(query, params).fetchall()

    return {
        "total": len(rows),
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "follow_ups": [dict(row) for row in rows],
    }


@app.get("/follow-ups/due")
def list_due_follow_ups():
    now_eat = eat_now_str(0)
    with closing(get_db()) as db:
        rows = db.execute(
            """
            SELECT
                f.id,
                f.request_id,
                f.due_at,
                f.channel,
                f.note,
                f.status,
                f.created_at,
                r.name,
                r.email,
                r.company,
                r.sales_status,
                r.deal_value
            FROM follow_ups f
            JOIN requests r ON r.id = f.request_id
            WHERE f.status = 'pending'
              AND f.due_at <= ?
            ORDER BY f.due_at ASC, f.id DESC
            """,
            (now_eat,),
        ).fetchall()

    return {
        "total": len(rows),
        "as_of": now_eat,
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "follow_ups": [dict(row) for row in rows],
    }


@app.patch("/follow-ups/{follow_up_id}/done")
def complete_follow_up(follow_up_id: int):
    completed_at = eat_now_str(0)
    with closing(get_db()) as db:
        cursor = db.execute(
            """
            UPDATE follow_ups
            SET status = 'done', completed_at = ?
            WHERE id = ? AND status = 'pending'
            """,
            (completed_at, follow_up_id),
        )
        db.commit()

    if cursor.rowcount == 0:
        raise HTTPException(
            status_code=404,
            detail="Relance introuvable ou déjà traitée.",
        )

    return {
        "status": "success",
        "id": follow_up_id,
        "follow_up_status": "done",
        "completed_at": completed_at,
    }


@app.delete("/follow-ups/{follow_up_id}")
def delete_follow_up(follow_up_id: int):
    with closing(get_db()) as db:
        cursor = db.execute("DELETE FROM follow_ups WHERE id = ?", (follow_up_id,))
        db.commit()

    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Relance introuvable.")

    return {"status": "deleted", "id": follow_up_id}


# --------------------------------------------------
# ACCUEIL ET TABLEAU DE BORD
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "application": "SmartLead AI Pro",
        "status": "running",
        "version": "1.5.0",
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
    }


app.include_router(copilot_router)

if not STATIC_DIR.exists():
    raise RuntimeError(f"Le dossier static est introuvable : {STATIC_DIR}")

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/dashboard")
def dashboard():
    return FileResponse(str(STATIC_DIR / "index.html"))