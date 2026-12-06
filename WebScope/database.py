from pathlib import Path
import sqlite3
import json
from datetime import datetime, timezone

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "webscope.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with get_connection() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS crawl_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_url TEXT NOT NULL,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            max_pages INTEGER NOT NULL,
            max_depth INTEGER NOT NULL,
            delay_seconds REAL NOT NULL,
            pages_seen INTEGER NOT NULL DEFAULT 0,
            pages_ok INTEGER NOT NULL DEFAULT 0,
            pages_failed INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS pages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            url TEXT NOT NULL,
            depth INTEGER NOT NULL,
            status_code INTEGER,
            title TEXT,
            description TEXT,
            text_content TEXT,
            html_bytes INTEGER,
            word_count INTEGER NOT NULL DEFAULT 0,
            fetched_at TEXT NOT NULL,
            error TEXT,
            UNIQUE(run_id, url),
            FOREIGN KEY(run_id) REFERENCES crawl_runs(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS links (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id INTEGER NOT NULL,
            source_url TEXT NOT NULL,
            target_url TEXT NOT NULL,
            link_text TEXT,
            is_internal INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY(run_id) REFERENCES crawl_runs(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_pages_run_id ON pages(run_id);
        CREATE INDEX IF NOT EXISTS idx_links_run_id ON links(run_id);
        """)
        # Safe schema migration for databases created by earlier WebScope versions.
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(crawl_runs)").fetchall()}
        if "status" not in columns:
            conn.execute("ALTER TABLE crawl_runs ADD COLUMN status TEXT")
        if "error_message" not in columns:
            conn.execute("ALTER TABLE crawl_runs ADD COLUMN error_message TEXT")
        conn.commit()


def create_run(start_url, max_pages, max_depth, delay_seconds):
    started_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        cur = conn.execute(
            """INSERT INTO crawl_runs
               (start_url, started_at, max_pages, max_depth, delay_seconds)
               VALUES (?, ?, ?, ?, ?)""",
            (start_url, started_at, max_pages, max_depth, delay_seconds),
        )
        conn.commit()
        return cur.lastrowid


def save_page(run_id, page):
    fetched_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO pages
               (run_id, url, depth, status_code, title, description,
                text_content, html_bytes, word_count, fetched_at, error)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                run_id, page["url"], page["depth"], page.get("status"),
                page.get("title", ""), page.get("description", ""),
                page.get("text", ""), page.get("bytes"),
                page.get("word_count", 0), fetched_at, page.get("error"),
            ),
        )
        conn.commit()


def save_links(run_id, source_url, links):
    with get_connection() as conn:
        conn.executemany(
            """INSERT INTO links
               (run_id, source_url, target_url, link_text, is_internal)
               VALUES (?, ?, ?, ?, ?)""",
            [
                (run_id, source_url, link["url"], link["text"],
                 1 if link["internal"] else 0)
                for link in links
            ],
        )
        conn.commit()


def finish_run(run_id, pages_seen, pages_ok, pages_failed, status=None, error_message=None):
    finished_at = datetime.now(timezone.utc).isoformat()
    with get_connection() as conn:
        conn.execute(
            """UPDATE crawl_runs
               SET finished_at=?, pages_seen=?, pages_ok=?, pages_failed=?,
                   status=COALESCE(?, status), error_message=?
               WHERE id=?""",
            (finished_at, pages_seen, pages_ok, pages_failed, status, error_message, run_id),
        )
        conn.commit()


def get_runs():
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM crawl_runs ORDER BY id DESC"
        ).fetchall()
        return [dict(row) for row in rows]


def get_pages(run_id):
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT url, depth, status_code, title, description,
                      html_bytes, word_count, fetched_at, error
               FROM pages WHERE run_id=? ORDER BY depth, url""",
            (run_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_links(run_id):
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT source_url, target_url, link_text, is_internal
               FROM links WHERE run_id=? ORDER BY source_url, target_url""",
            (run_id,),
        ).fetchall()
        return [dict(row) for row in rows]


def get_page_details(run_id, url):
    with get_connection() as conn:
        row = conn.execute(
            """SELECT * FROM pages WHERE run_id=? AND url=? LIMIT 1""",
            (run_id, url),
        ).fetchone()
        return dict(row) if row else None
