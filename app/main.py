import sqlite3
from contextlib import closing
from urllib.request import Request, urlopen

from fastapi import BackgroundTasks, FastAPI
from pydantic import BaseModel, EmailStr, Field

app = FastAPI(title="Smart Business Automation")
DB = "requests.db"
N8N_URL = "http://localhost:5678/webhook/new-request"

with closing(sqlite3.connect(DB)) as db, db:
    db.execute("CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, name TEXT, email TEXT, message TEXT)")

class QuoteRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    message: str = Field(min_length=10, max_length=2000)

# Nouveau : sonne chez n8n
def notify_n8n(data: str):
    try:
        req = Request(N8N_URL, data=data.encode(), headers={"Content-Type": "application/json"})
        urlopen(req, timeout=5)
    except OSError as error:
        print("n8n injoignable :", error)

@app.post("/requests", status_code=201)
def create_request(request: QuoteRequest, tasks: BackgroundTasks):
    with closing(sqlite3.connect(DB)) as db, db:
        cursor = db.execute(
            "INSERT INTO requests (name, email, message) VALUES (?, ?, ?)",
            (request.name, request.email, request.message),
        )
    # Nouveau : après la réponse, on prévient n8n
    tasks.add_task(notify_n8n, request.model_dump_json())
    return {"status": "saved", "id": cursor.lastrowid}