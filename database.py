import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "jobs.db"


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")  # allow concurrent reads
    return conn


def get_setting(key: str) -> str:
    with get_conn() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return row["value"] if row else "true"


def set_setting(key: str, value: str):
    with get_conn() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, value)
        )


def init_db():
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS resume (
            id          INTEGER PRIMARY KEY,
            raw_text    TEXT NOT NULL,
            filename    TEXT,
            uploaded_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS jobs (
            id                      INTEGER PRIMARY KEY AUTOINCREMENT,
            source                  TEXT NOT NULL,
            job_id                  TEXT NOT NULL,
            title                   TEXT,
            company                 TEXT,
            location                TEXT,
            description             TEXT,
            url                     TEXT,
            is_easy_apply           INTEGER DEFAULT 0,
            date_posted             TEXT,
            score                   INTEGER,
            score_explanation       TEXT,
            suggested_cover_letter  TEXT,
            status                  TEXT DEFAULT 'new',
            scraped_at              TEXT,
            applied_at              TEXT,
            UNIQUE(source, job_id)
        );

        CREATE TABLE IF NOT EXISTS scan_log (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at  TEXT,
            finished_at TEXT,
            jobs_found  INTEGER DEFAULT 0,
            jobs_new    INTEGER DEFAULT 0,
            error       TEXT
        );

        CREATE TABLE IF NOT EXISTS score_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id     INTEGER,
            scored_at  TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        INSERT OR IGNORE INTO settings (key, value) VALUES ('scan_enabled', 'true');
        INSERT OR IGNORE INTO settings (key, value) VALUES ('score_enabled', 'true');
        """)
