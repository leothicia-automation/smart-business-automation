
import sqlite3
import json
from contextlib import closing
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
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
                message TEXT NOT NULL,
                company TEXT,
                industry TEXT,
                employees INTEGER,
                service_interest TEXT,
                status TEXT DEFAULT 'pending',
                n8n_status TEXT DEFAULT 'waiting',
                validation_status TEXT DEFAULT 'pending',
                validated_at DATETIME,
                sales_status TEXT DEFAULT 'nouveau',
                deal_value REAL NOT NULL DEFAULT 0
            )
        """)

        existing = {
            row[1] for row in db.execute("PRAGMA table_info(requests)")
        }

        new_columns = {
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

        for column, definition in new_columns.items():

            if column not in existing:
                db.execute(
                    f"ALTER TABLE requests ADD COLUMN {column} {definition}"
                )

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
    sales_status: Literal[
        "nouveau",
        "contacte",
        "negociation",
        "gagne",
        "perdu"
    ]
    comment: str | None = Field(default=None, max_length=1000)


class DealValueDecision(BaseModel):
    deal_value: float = Field(ge=0, le=1000000000000)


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

    request_id = data["id"]

    try:

        payload = json.dumps(data).encode("utf-8")

        req = Request(
            N8N_URL,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        with urlopen(req, timeout=10) as response:

            if 200 <= response.status < 300:
                update_n8n_status(request_id, "sent")
            else:
                update_n8n_status(request_id, "error")

    except (URLError, HTTPError, OSError, ValueError) as error:

        print("Erreur de notification n8n :", error)
        update_n8n_status(request_id, "error")


# --------------------------------------------------
# CREATE COMMERCIAL REQUEST
# --------------------------------------------------

@app.post("/requests", status_code=201)
def create_request(request: QuoteRequest, tasks: BackgroundTasks):

    with closing(sqlite3.connect(DB)) as db:

        cursor = db.execute("""
            INSERT INTO requests (
                name,
                email,
                message,
                company,
                industry,
                employees,
                service_interest
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            request.name,
            str(request.email),
            request.message,
            request.company,
            request.industry,
            request.employees,
            request.service_interest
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


# --------------------------------------------------
# SAVE AI QUALIFICATION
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

        request_exists = db.execute(
            "SELECT id FROM requests WHERE id = ?",
            (request_id,)
        ).fetchone()

        if not request_exists:

            raise HTTPException(
                status_code=404,
                detail="Demande introuvable."
            )

        db.execute("""
            INSERT INTO qualifications (
                request_id,
                qualification_json
            )
            VALUES (?, ?)
        """, (
            request_id,
            json.dumps(qualification, ensure_ascii=False)
        ))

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


# --------------------------------------------------
# GET ALL REQUESTS
# --------------------------------------------------

@app.get("/requests")
def get_requests():

    with closing(sqlite3.connect(DB)) as db:

        db.row_factory = sqlite3.Row

        rows = db.execute("""
            SELECT *
            FROM requests
            ORDER BY id DESC
        """).fetchall()

    return {
        "total": len(rows),
        "requests": [dict(row) for row in rows]
    }


# --------------------------------------------------
# GET ALL AI QUALIFICATIONS
# --------------------------------------------------

@app.get("/qualifications")
def get_qualifications():

    with closing(sqlite3.connect(DB)) as db:

        db.row_factory = sqlite3.Row

        rows = db.execute("""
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
                r.status,
                r.validation_status,
                r.validated_at,
                r.sales_status,
                r.deal_value
            FROM qualifications q
            JOIN requests r ON r.id = q.request_id
            ORDER BY q.id DESC
        """).fetchall()

    results = []

    for row in rows:

        item = dict(row)

        item["qualification"] = json.loads(
            item.pop("qualification_json")
        )

        results.append(item)

    return {
        "total": len(results),
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "qualifications": results
    }


# --------------------------------------------------
# GET ONE QUALIFICATION
# --------------------------------------------------

@app.get("/qualifications/{request_id}")
def get_qualification(request_id: int):

    with closing(sqlite3.connect(DB)) as db:

        db.row_factory = sqlite3.Row

        row = db.execute("""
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
            WHERE q.request_id = ?
            ORDER BY q.id DESC
            LIMIT 1
        """, (request_id,)).fetchone()

    if not row:

        raise HTTPException(
            status_code=404,
            detail="Aucune qualification trouvée pour cette demande."
        )

    result = dict(row)

    result["qualification"] = json.loads(
        result.pop("qualification_json")
    )

    result["currency"] = DEAL_CURRENCY
    result["currency_symbol"] = DEAL_CURRENCY_SYMBOL

    return result


# --------------------------------------------------
# HUMAN VALIDATION: ACCEPT OR REJECT
# --------------------------------------------------

@app.patch("/qualifications/{request_id}/validation")
def validate_qualification(
    request_id: int,
    decision: ValidationDecision
):

    with closing(sqlite3.connect(DB)) as db:

        db.row_factory = sqlite3.Row

        request = db.execute("""
            SELECT id, validation_status
            FROM requests
            WHERE id = ?
        """, (request_id,)).fetchone()

        if not request:

            raise HTTPException(
                status_code=404,
                detail="Prospect introuvable."
            )

        has_qualification = db.execute("""
            SELECT id
            FROM qualifications
            WHERE request_id = ?
            LIMIT 1
        """, (request_id,)).fetchone()

        if not has_qualification:

            raise HTTPException(
                status_code=400,
                detail="Ce prospect n'a pas encore été analysé par l'IA."
            )

        previous_status = request["validation_status"]
        new_status = decision.validation_status

        db.execute("""
            UPDATE requests
            SET validation_status = ?,
                validated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        """, (new_status, request_id))

        db.execute("""
            INSERT INTO validation_history (
                request_id,
                previous_status,
                new_status
            )
            VALUES (?, ?, ?)
        """, (request_id, previous_status, new_status))

        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "previous_status": previous_status,
        "validation_status": new_status,
        "comment": decision.comment,
        "message": (
            "Prospect accepté."
            if new_status == "accepted"
            else "Prospect rejeté."
        )
    }


# --------------------------------------------------
# VALIDATION HISTORY
# --------------------------------------------------

@app.get("/qualifications/{request_id}/history")
def get_validation_history(request_id: int):

    with closing(sqlite3.connect(DB)) as db:

        db.row_factory = sqlite3.Row

        rows = db.execute("""
            SELECT *
            FROM validation_history
            WHERE request_id = ?
            ORDER BY id DESC
        """, (request_id,)).fetchall()

    return {
        "request_id": request_id,
        "total": len(rows),
        "history": [dict(row) for row in rows]
    }


# --------------------------------------------------
# UPDATE COMMERCIAL SALES STATUS
# --------------------------------------------------

@app.patch("/qualifications/{request_id}/sales-status")
def update_sales_status(
    request_id: int,
    decision: SalesStatusDecision
):

    with closing(sqlite3.connect(DB)) as db:

        db.row_factory = sqlite3.Row

        request = db.execute("""
            SELECT id, sales_status
            FROM requests
            WHERE id = ?
        """, (request_id,)).fetchone()

        if not request:

            raise HTTPException(
                status_code=404,
                detail="Prospect introuvable."
            )

        has_qualification = db.execute("""
            SELECT id
            FROM qualifications
            WHERE request_id = ?
            LIMIT 1
        """, (request_id,)).fetchone()

        if not has_qualification:

            raise HTTPException(
                status_code=400,
                detail="Ce prospect n'a pas encore été qualifié par l'IA."
            )

        previous_status = request["sales_status"] or "nouveau"
        new_status = decision.sales_status

        db.execute("""
            UPDATE requests
            SET sales_status = ?
            WHERE id = ?
        """, (new_status, request_id))

        db.execute("""
            INSERT INTO sales_history (
                request_id,
                previous_status,
                new_status
            )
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


# --------------------------------------------------
# UPDATE DEAL VALUE IN EURO
# --------------------------------------------------

@app.patch("/qualifications/{request_id}/deal-value")
def update_deal_value(
    request_id: int,
    decision: DealValueDecision
):

    with closing(sqlite3.connect(DB)) as db:

        request = db.execute("""
            SELECT id
            FROM requests
            WHERE id = ?
        """, (request_id,)).fetchone()

        if not request:

            raise HTTPException(
                status_code=404,
                detail="Prospect introuvable."
            )

        has_qualification = db.execute("""
            SELECT id
            FROM qualifications
            WHERE request_id = ?
            LIMIT 1
        """, (request_id,)).fetchone()

        if not has_qualification:

            raise HTTPException(
                status_code=400,
                detail="Ce prospect n'a pas encore été qualifié par l'IA."
            )

        db.execute("""
            UPDATE requests
            SET deal_value = ?
            WHERE id = ?
        """, (decision.deal_value, request_id))

        db.commit()

    return {
        "status": "success",
        "request_id": request_id,
        "deal_value": decision.deal_value,
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "message": "Valeur commerciale mise à jour avec succès."
    }


# --------------------------------------------------
# COMMERCIAL SALES HISTORY
# --------------------------------------------------

@app.get("/qualifications/{request_id}/sales-history")
def get_sales_history(request_id: int):

    with closing(sqlite3.connect(DB)) as db:

        db.row_factory = sqlite3.Row

        request = db.execute("""
            SELECT id
            FROM requests
            WHERE id = ?
        """, (request_id,)).fetchone()

        if not request:

            raise HTTPException(
                status_code=404,
                detail="Prospect introuvable."
            )

        rows = db.execute("""
            SELECT *
            FROM sales_history
            WHERE request_id = ?
            ORDER BY id DESC
        """, (request_id,)).fetchall()

    return {
        "request_id": request_id,
        "total": len(rows),
        "history": [dict(row) for row in rows]
    }


# --------------------------------------------------
# HOME
# --------------------------------------------------

@app.get("/")
def home():

    return {
        "application": "SmartLead AI Pro",
        "status": "running",
        "version": "1.3.0",
        "currency": DEAL_CURRENCY,
        "currency_symbol": DEAL_CURRENCY_SYMBOL,
        "features": [
            "Gestion des demandes commerciales",
            "Qualification automatique par IA",
            "Enregistrement SQLite",
            "Consultation des prospects",
            "Consultation des analyses IA",
            "Validation humaine des prospects",
            "Historique des validations",
            "Suivi du cycle commercial",
            "Historique du suivi commercial",
            "Estimation de la valeur commerciale en euros",
            "Mise à jour de la valeur des opportunités",
            "Export CSV",
            "Tableau de bord commercial"
        ]
    }


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

if not STATIC_DIR.exists():

    raise RuntimeError(
        f"Le dossier static est introuvable : {STATIC_DIR}"
    )


app.mount(
    "/static",
    StaticFiles(directory=str(STATIC_DIR)),
    name="static"
)


@app.get("/dashboard")
def dashboard():

    return FileResponse(str(STATIC_DIR / "index.html"))
