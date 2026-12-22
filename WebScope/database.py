"""ذخیره‌سازی SQLite."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("WEBSCOPE_DB") or Path(__file__).resolve().parent / "data" / "webscope.db")


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:  # commit / rollback
            yield conn
    finally:
        conn.close()


def _now():
    return datetime.now(timezone.utc).isoformat()


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS crawl_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            start_url TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
            max_pages INTEGER NOT NULL, max_depth INTEGER NOT NULL, delay_seconds REAL NOT NULL,
            pages_seen INTEGER NOT NULL DEFAULT 0, pages_ok INTEGER NOT NULL DEFAULT 0,
            pages_failed INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS pages (
            id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL,
            url TEXT NOT NULL, depth INTEGER NOT NULL, status_code INTEGER,
            title TEXT, description TEXT, text_content TEXT, html_bytes INTEGER,
            word_count INTEGER NOT NULL DEFAULT 0, fetched_at TEXT NOT NULL, error TEXT,
            UNIQUE(run_id, url),
            FOREIGN KEY(run_id) REFERENCES crawl_runs(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS links (
            id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER NOT NULL,
            source_url TEXT NOT NULL, target_url TEXT NOT NULL, link_text TEXT,
            is_internal INTEGER NOT NULL DEFAULT 1,
            FOREIGN KEY(run_id) REFERENCES crawl_runs(id) ON DELETE CASCADE
        );
        CREATE INDEX IF NOT EXISTS idx_pages_run_id ON pages(run_id);
        CREATE INDEX IF NOT EXISTS idx_links_run_id ON links(run_id);
        """)
        # مهاجرت دیتابیس‌های نسخه‌های قبلی
        for table, column in (("crawl_runs", "status"), ("crawl_runs", "error_message"),
                              ("crawl_runs", "owner"), ("pages", "seo_json")):
            if column not in {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")


def close_stale_runs():
    """اجراهایی که با بسته‌شدن برنامه نیمه‌کاره مانده‌اند."""
    with connect() as conn:
        conn.execute(
            """UPDATE crawl_runs SET finished_at=?, status='failed',
               error_message='برنامه پیش از پایان اجرا متوقف شد.' WHERE finished_at IS NULL""",
            (_now(),))


def create_run(start_url, max_pages, max_depth, delay_seconds, owner=None):
    with connect() as conn:
        return conn.execute(
            """INSERT INTO crawl_runs
               (start_url, started_at, max_pages, max_depth, delay_seconds, owner)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (start_url, _now(), max_pages, max_depth, delay_seconds, owner)).lastrowid


def save_page(run_id, page):
    """صفحه و لینک‌هایش را در یک تراکنش ذخیره می‌کند."""
    with connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO pages (run_id, url, depth, status_code, title, description,
               text_content, html_bytes, word_count, fetched_at, error, seo_json)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (run_id, page["url"], page["depth"], page.get("status"), page.get("title", ""),
             page.get("description", ""), page.get("text", ""), page.get("bytes"),
             page.get("word_count", 0), _now(), page.get("error"),
             json.dumps(page.get("seo") or {}, ensure_ascii=False)))
        conn.executemany(
            "INSERT INTO links (run_id, source_url, target_url, link_text, is_internal) VALUES (?, ?, ?, ?, ?)",
            [(run_id, page["url"], l["url"], l["text"], int(l["internal"])) for l in page.get("links") or []])


def finish_run(run_id, status, error_message=None):
    """آمار را از صفحات واقعاً ذخیره‌شده محاسبه می‌کند."""
    with connect() as conn:
        conn.execute(
            """UPDATE crawl_runs SET finished_at=?, status=?, error_message=?,
               pages_seen=(SELECT COUNT(*) FROM pages WHERE run_id=?),
               pages_ok=(SELECT COUNT(*) FROM pages WHERE run_id=? AND error IS NULL),
               pages_failed=(SELECT COUNT(*) FROM pages WHERE run_id=? AND error IS NOT NULL)
               WHERE id=?""",
            (_now(), status, error_message, run_id, run_id, run_id, run_id))


def get_runs(owner=None, limit=200):
    where, args = ("WHERE owner=?", [owner]) if owner else ("", [])
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            f"SELECT * FROM crawl_runs {where} ORDER BY id DESC LIMIT ?", args + [limit])]


def delete_run(run_id, owner=None):
    with connect() as conn:
        if owner:
            conn.execute("DELETE FROM crawl_runs WHERE id=? AND owner=?", (run_id, owner))
        else:
            conn.execute("DELETE FROM crawl_runs WHERE id=?", (run_id,))


def get_pages(run_id):
    with connect() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT url, depth, status_code AS status, title, description, text_content AS text,
               html_bytes AS bytes, word_count, error, seo_json FROM pages WHERE run_id=? ORDER BY id""",
            (run_id,))]
    for row in rows:
        row["seo"] = json.loads(row.pop("seo_json") or "{}")
    return rows


def get_links(run_id):
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            """SELECT source_url, target_url AS url, link_text AS text, is_internal AS internal
               FROM links WHERE run_id=? ORDER BY id""", (run_id,))]
