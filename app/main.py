import sqlite3
from contextlib import closing

from fastapi import FastAPI
from pydantic import BaseModel, EmailStr, Field

app = FastAPI(title="Smart Business Automation")
DB = "requests.db"

# Crée le tableau s'il n'existe pas encore
with closing(sqlite3.connect(DB)) as db, db:
    db.execute("CREATE TABLE IF NOT EXISTS requests (id INTEGER PRIMARY KEY, name TEXT, email TEXT, message TEXT)")

class QuoteRequest(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    message: str = Field(min_length=10, max_length=2000)

@app.post("/requests", status_code=201)
def create_request(request: QuoteRequest):
    with closing(sqlite3.connect(DB)) as db, db:
        cursor = db.execute(
            "INSERT INTO requests (name, email, message) VALUES (?, ?, ?)",
            (request.name, request.email, request.message),
        )
    return {"status": "saved", "id": cursor.lastrowid}