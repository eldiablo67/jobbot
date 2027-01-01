import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "jobs.db"


def connect():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with connect() as con:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                url TEXT PRIMARY KEY,
                title TEXT,
                company TEXT,
                description TEXT,
                score INTEGER,
                reason TEXT,
                status TEXT DEFAULT 'new',
                added_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
            """
        )


def upsert_job(url, title, company, description):
    with connect() as con:
        con.execute(
            """
            INSERT INTO jobs (url, title, company, description)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(url) DO UPDATE SET
                title = excluded.title,
                company = excluded.company,
                description = excluded.description
            """,
            (url, title, company, description),
        )


def jobs_missing_score():
    with connect() as con:
        rows = con.execute(
            "SELECT url, title, company, description FROM jobs WHERE score IS NULL"
        ).fetchall()
    return rows


def set_score(url, score, reason):
    with connect() as con:
        con.execute(
            "UPDATE jobs SET score = ?, reason = ? WHERE url = ?",
            (score, reason, url),
        )


def mark(url, status):
    with connect() as con:
        con.execute("UPDATE jobs SET status = ? WHERE url = ?", (status, url))


def top_jobs(min_score=60, limit=10):
    with connect() as con:
        rows = con.execute(
            """
            SELECT url, title, company, score, reason, status
            FROM jobs WHERE score >= ?
            ORDER BY score DESC LIMIT ?
            """,
            (min_score, limit),
        ).fetchall()
    return rows


def summary():
    with connect() as con:
        total = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        scored = con.execute("SELECT COUNT(*) FROM jobs WHERE score IS NOT NULL").fetchone()[0]
        applied = con.execute("SELECT COUNT(*) FROM jobs WHERE status = 'applied'").fetchone()[0]
    return total, scored, applied
