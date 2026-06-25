import os
import sqlite3


_db_path: str = ""


def configure(db_path: str, uploads_dir: str):
    global _db_path
    _db_path = db_path
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    os.makedirs(uploads_dir, exist_ok=True)


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(_db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _migrate(conn):
    """Run incremental schema migrations."""
    try:
        conn.execute("ALTER TABLE documents ADD COLUMN deleted_at TEXT")
    except Exception:
        pass  # column already exists
    try:
        conn.execute("ALTER TABLE documents ADD COLUMN preview_path TEXT")
    except Exception:
        pass


def init_db():
    with get_conn() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS documents (
                doc_id       TEXT PRIMARY KEY,
                file_name    TEXT NOT NULL,
                content_type TEXT DEFAULT 'text/plain',
                file_path    TEXT,
                chunk_count  INTEGER DEFAULT 0,
                uploaded_at  TEXT NOT NULL,
                deleted_at   TEXT,
                preview_path TEXT
            );

            CREATE TABLE IF NOT EXISTS chat_sessions (
                session_id TEXT PRIMARY KEY,
                title      TEXT DEFAULT 'Cuộc trò chuyện mới',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role       TEXT NOT NULL,
                content    TEXT NOT NULL,
                sources    TEXT DEFAULT '[]',
                metrics    TEXT DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY (session_id) REFERENCES chat_sessions(session_id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS graph_jobs (
                doc_id              TEXT PRIMARY KEY,
                file_name           TEXT NOT NULL,
                status              TEXT NOT NULL DEFAULT 'pending',
                total_chunks        INTEGER DEFAULT 0,
                processed_chunks    INTEGER DEFAULT 0,
                entities_extracted  INTEGER DEFAULT 0,
                relations_extracted INTEGER DEFAULT 0,
                started_at          TEXT,
                finished_at         TEXT,
                error               TEXT
            );
        """)
        _migrate(conn)
