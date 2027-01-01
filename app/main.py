import sqlite3
import json
from contextlib import closing
from pathlib import Path
from urllib.request import Request, urlopen
from typing import Literal

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, EmailStr, Field


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

BASE_DIR = Path(__file__).resolve().parent.parent
DB = str(BASE_DIR / "requests.db")
STATIC_DIR = BASE_DIR / "static"
N8N_URL = "http://localhost:5678/webhook/new-request"

DEAL_CURRENCY = "EUR"
DEAL_CURRENCY_SYMBOL = "€"

app = FastAPI(
    title="SmartLead AI Pro",
    description="Plateforme intelligente de qualification et de suivi commercial B2B",
    version="1.3.0"
)


# --------------------------------------------------
# DATABASE
# --------------------------------------------------

def init_db():
    with closing(sqlite3.connect(DB)) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                message TEXT NOT NULL
            )
        """)

        # Ajoute les colonnes manquantes sans effacer les données
        existing = {row[1] for row in db.execute("PRAGMA table_info(requests)")}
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
            "deal_value": "REAL NOT NULL DEFAULT 0"
        }
        for column, definition in columns.items():
            if column not in existing:
                db.execute(f"ALTER TABLE requests ADD COLUMN {column} {definition}")

        db.execute("""
            CREATE TABLE IF NOT EXISTS qualifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                qualification_json TEXT NOT NULL,
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (request_id) REFERENCES requests(id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS validation_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                validated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (request_id) REFERENCES requests(id)
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS sales_history (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                changed_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (request_id) REFERENCES requests(id)
            )
        """)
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


class ValidationDecision(BaseModel):
    validation_status: Literal["accepted", "rejected"]
    comment: str | None = Field(default=None, max_length=1000)


class SalesStatusDecision(BaseModel):
    sales_status: Literal["nouveau", "contacte", "negociation", "gagne", "perdu"]
    comment: str | None = Field(default=None, max_length=1000)


class DealValueDecision(BaseModel):
    deal_value: float = Field(ge=0, le=1000000000000)


# --------------------------------------------------
# OUTILS
# --------------------------------------------------

def get_prospect(db, request_id: int, must_be_qualified: bool = True):
    db.row_factory = sqlite3.Row
    prospect = db.execute(
        "SELECT * FROM requests WHERE id = ?", (request_id,)
    ).fetchone()

    if not prospect:
        raise HTTPException(status_code=404, detail="Prospect introuvable.")

    if must_be_qualified:
        qualified = db.execute(
            "SELECT id FROM qualifications WHERE request_id = ? LIMIT 1",
            (request_id,)
        ).fetchone()
        if not qualified:
            raise HTTPException(
                status_code=400,
                detail="Ce prospect n'a pas encore été qualifié par l'IA."
            )

    return prospect


# --------------------------------------------------
# N8N NOTIFICATION
# --------------------------------------------------

def update_n8n_status(request_id: int, n8n_status: str):
    with closing(sqlite3.connect(DB)) as db:
        db.execute(
            "UPDATE requests SET n8n_status = ? WHERE id = ?",
            (n8n_status, request_id)
        )
        db.commit()


def notify_n8n(data: dict):
    try:
        req = Request(
            N8N_URL,
            data=json.dumps(data).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST"
        )
        with urlopen(req, timeout=10):
            update_n8n_status(data["id"], "sent")
    except (OSError, ValueError) as error:
        print("Erreur de notification n8n :", error)
        update_n8n_status(data["id"], "error")


# --------------------------------------------------
# DEMANDES COMMERCIALES
# --------------------------------------------------

@app.post("/requests", status_code=201)
def create_request(request: QuoteRequest, tasks: BackgroundTasks):
    with closing(sqlite3.connect(DB)) as db:
        cursor = db.execute("""
            INSERT INTO requests (
                name, email, message, company,
                industry, employees, service_interest
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            request.name, str(request.email), request.message, request.company,
            request.industry, request.employees, request.service_interest
        ))
        request_id = cursor.lastrowid
        db.commit()

    data = request.model_dump(mode="json")
    data["id"] = request_id
    tasks.add_task(notify_n8n, data)

    return {
        "status": "saved",
        "id": request_id,
        "message": "Votre demande a bien été enregistrée."
    }


@app.get("/requests")
def get_requests():
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute("SELECT * FROM requests ORDER BY id DESC").fetchall()

    return {"total": len(rows), "requests": [dict(row) for row in rows]}


# --------------------------------------------------
# QUALIFICATIONS IA
# --------------------------------------------------

@app.post("/qualification")
def save_qualification(payload: dict):
    request_id = payload.get("request_id")
    qualification = payload.get("qualification")

    if not request_id or not isinstance(qualification, dict):
        raise HTTPException(
            status_code=400,
            detail="request_id et qualification sont obligatoires"
        )

    with closing(sqlite3.connect(DB)) as db:
        get_prospect(db, request_id, must_be_qualified=False)
        db.execute(
            "INSERT INTO qualifications (request_id, qualification_json) VALUES (?, ?)",
            (request_id, json.dumps(qualification, ensure_ascii=False))
        )
        db.execute("""
            UPDATE requests
            SET status = 'qualified',
                validation_status = 'pending',
                validated_at = NULL
            WHERE id = ?
        """, (request_id,))
        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "message": "Qualification IA enregistrée."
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


def to_result(row):
    item = dict(row)
    item["qualification"] = json.loads(item.pop("qualification_json"))
    return item


@app.get("/qualifications")
def get_qualifications():
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        # Seulement la dernière analyse de chaque prospect (pas de doublons)
        rows = db.execute(QUALIFICATION_SELECT + """
            WHERE q.id IN (
                SELECT MAX(id) FROM qualifications GROUP BY request_id
            )
            ORDER BY q.id DESC
        """).fetchall()

    return {
        "total": len(rows),
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "qualifications": [to_result(row) for row in rows]
    }


@app.get("/qualifications/{request_id}")
def get_qualification(request_id: int):
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        row = db.execute(QUALIFICATION_SELECT + """
            WHERE q.request_id = ?
            ORDER BY q.id DESC
            LIMIT 1
        """, (request_id,)).fetchone()

    if not row:
        raise HTTPException(
            status_code=404,
            detail="Aucune qualification trouvée pour cette demande."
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
    with closing(sqlite3.connect(DB)) as db:
        previous_status = get_prospect(db, request_id)["validation_status"]
        new_status = decision.validation_status
        db.execute("""
            UPDATE requests
            SET validation_status = ?, validated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (new_status, request_id))
        db.execute("""
            INSERT INTO validation_history (request_id, previous_status, new_status)
            VALUES (?, ?, ?)
        """, (request_id, previous_status, new_status))
        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "previous_status": previous_status,
        "validation_status": new_status,
        "comment": decision.comment,
        "message": "Prospect accepté." if new_status == "accepted" else "Prospect rejeté."
    }


@app.get("/qualifications/{request_id}/history")
def get_validation_history(request_id: int):
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory = sqlite3.Row
        rows = db.execute(
            "SELECT * FROM validation_history WHERE request_id = ? ORDER BY id DESC",
            (request_id,)
        ).fetchall()

    return {
        "request_id": request_id,
        "total": len(rows),
        "history": [dict(row) for row in rows]
    }


# --------------------------------------------------
# SUIVI COMMERCIAL
# --------------------------------------------------

@app.patch("/qualifications/{request_id}/sales-status")
def update_sales_status(request_id: int, decision: SalesStatusDecision):
    with closing(sqlite3.connect(DB)) as db:
        previous_status = get_prospect(db, request_id)["sales_status"] or "nouveau"
        new_status = decision.sales_status
        db.execute(
            "UPDATE requests SET sales_status = ? WHERE id = ?",
            (new_status, request_id)
        )
        db.execute("""
            INSERT INTO sales_history (request_id, previous_status, new_status)
            VALUES (?, ?, ?)
        """, (request_id, previous_status, new_status))
        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "previous_status": previous_status,
        "sales_status": new_status,
        "comment": decision.comment,
        "message": "Statut commercial mis à jour avec succès."
    }


@app.patch("/qualifications/{request_id}/deal-value")
def update_deal_value(request_id: int, decision: DealValueDecision):
    with closing(sqlite3.connect(DB)) as db:
        get_prospect(db, request_id)
        db.execute(
            "UPDATE requests SET deal_value = ? WHERE id = ?",
            (decision.deal_value, request_id)
        )
        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "deal_value": decision.deal_value,
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "message": "Valeur commerciale mise à jour avec succès."
    }


@app.get("/qualifications/{request_id}/sales-history")
def get_sales_history(request_id: int):
    with closing(sqlite3.connect(DB)) as db:
        get_prospect(db, request_id, must_be_qualified=False)
        rows = db.execute(
            "SELECT * FROM sales_history WHERE request_id = ? ORDER BY id DESC",
            (request_id,)
        ).fetchall()

    return {
        "request_id": request_id,
        "total": len(rows),
        "history": [dict(row) for row in rows]
    }


# --------------------------------------------------
# ACCUEIL ET TABLEAU DE BORD
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "application": "SmartLead AI Pro",
        "status": "running",
        "version": "1.3.0",
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL
    }


if not STATIC_DIR.exists():
    raise RuntimeError(f"Le dossier static est introuvable : {STATIC_DIR}")

app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/dashboard")
def dashboard():
    return FileResponse(str(STATIC_DIR / "index.html"))