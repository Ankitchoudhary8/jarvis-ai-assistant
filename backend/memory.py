"""JARVIS local, single-user memory storage. No network calls."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "jarvis_memory.db"


@contextmanager
def _connection():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init_db():
    with _connection() as conn:
        conn.execute("""CREATE TABLE IF NOT EXISTS memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fact TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")
        conn.execute("""CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
            content TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )""")


def add_memory(fact: str):
    fact = fact.strip()
    if not 1 <= len(fact) <= 500:
        raise ValueError("Memory must be 1 to 500 characters.")
    with _connection() as conn:
        conn.execute("INSERT OR IGNORE INTO memories(fact) VALUES (?)", (fact,))
        row = conn.execute("SELECT * FROM memories WHERE fact = ?", (fact,)).fetchone()
        return dict(row)


def list_memories():
    with _connection() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM memories ORDER BY id")]


def delete_memory(memory_id: int):
    with _connection() as conn:
        return conn.execute("DELETE FROM memories WHERE id = ?", (memory_id,)).rowcount > 0


def clear_memories():
    with _connection() as conn:
        conn.execute("DELETE FROM memories")


def save_exchange(user_message: str, assistant_reply: str):
    with _connection() as conn:
        conn.executemany("INSERT INTO conversations(role, content) VALUES (?, ?)",
                         [("user", user_message), ("assistant", assistant_reply)])


def recent_history(limit: int = 20):
    limit = max(1, min(int(limit), 200))
    with _connection() as conn:
        rows = conn.execute("SELECT role, content FROM conversations ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(row) for row in reversed(rows)]


def clear_history():
    with _connection() as conn:
        conn.execute("DELETE FROM conversations")


if __name__ == "__main__":
    init_db()
    print("JARVIS memory database ready.")
    print(f"Saved memories: {len(list_memories())}")
