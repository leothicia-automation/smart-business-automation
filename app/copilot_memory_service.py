import sqlite3
from pathlib import Path

DB_PATH = Path("requests.db")


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_copilot_memory() -> None:
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS copilot_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER,
                role TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'chat',
                content TEXT NOT NULL,
                provider TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
            """
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_copilot_req ON copilot_messages(request_id, id DESC)"
        )
        conn.commit()


def save_copilot_message(
    request_id: int | None,
    role: str,
    content: str,
    kind: str = "chat",
    provider: str | None = None,
) -> None:
    init_copilot_memory()
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO copilot_messages (request_id, role, kind, content, provider)
            VALUES (?, ?, ?, ?, ?)
            """,
            (request_id, role, kind, content, provider),
        )
        conn.commit()


def list_copilot_messages(request_id: int, limit: int = 20) -> list[dict]:
    init_copilot_memory()
    with _connect() as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT id, request_id, role, kind, content, provider, created_at
            FROM copilot_messages
            WHERE request_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (request_id, limit),
        ).fetchall()
        return [dict(r) for r in reversed(rows)]