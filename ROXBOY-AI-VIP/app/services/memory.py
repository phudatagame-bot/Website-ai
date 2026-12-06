import sqlite3
from pathlib import Path
from app.config import ROOT, DATABASE_PATH

def _connect():
    path = Path(DATABASE_PATH)
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with _connect() as db:
        db.execute('''CREATE TABLE IF NOT EXISTS conversations (
            id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('''CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL,
            role TEXT NOT NULL, content TEXT NOT NULL, provider TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(conversation_id) REFERENCES conversations(id))''')

def create_conversation(cid: str, title: str):
    with _connect() as db:
        db.execute("INSERT OR IGNORE INTO conversations(id,title) VALUES(?,?)", (cid, title[:100]))

def add_message(cid: str, role: str, content: str, provider: str | None = None):
    with _connect() as db:
        db.execute("INSERT INTO messages(conversation_id,role,content,provider) VALUES(?,?,?,?)",
                   (cid, role, content[:50000], provider))
        db.execute("UPDATE conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?", (cid,))

def get_messages(cid: str, limit: int = 20):
    with _connect() as db:
        rows = db.execute("SELECT role,content FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
                          (cid, limit)).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]

def list_conversations(limit: int = 30):
    with _connect() as db:
        rows = db.execute("SELECT id,title,created_at,updated_at FROM conversations ORDER BY updated_at DESC LIMIT ?",
                          (limit,)).fetchall()
    return [dict(r) for r in rows]


def delete_conversation(cid: str) -> bool:
    with _connect() as db:
        db.execute("DELETE FROM messages WHERE conversation_id=?", (cid,))
        cur = db.execute("DELETE FROM conversations WHERE id=?", (cid,))
        return cur.rowcount > 0
