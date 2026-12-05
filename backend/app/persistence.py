from __future__ import annotations

import json
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Iterator

SCHEMA_VERSION = 1


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds")


def connect(database_path: str | Path) -> sqlite3.Connection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA busy_timeout = 30000")
    return connection


@contextmanager
def _connection(database_path: str | Path) -> Iterator[sqlite3.Connection]:
    db = connect(database_path)
    try:
        yield db
    finally:
        db.close()


def initialize_database(database_path: str | Path) -> None:
    """Idempotently migrate the original unversioned schema to version 1."""
    with _connection(database_path) as db:
        try:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS analyses (
                    id TEXT PRIMARY KEY,
                    status TEXT NOT NULL CHECK(status IN ('queued','processing','succeeded','failed','cancelled')),
                    input_type TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                    finished_at TEXT, file_count INTEGER NOT NULL, processed_count INTEGER NOT NULL DEFAULT 0,
                    error_code TEXT, error_message TEXT, results_json TEXT,
                    lease_token TEXT, lease_expires_at TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_analyses_created ON analyses(created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_analyses_status ON analyses(status, created_at);
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL
                );
            """)
            db.execute("BEGIN IMMEDIATE")
            # SQLite CREATE TABLE IF NOT EXISTS does not add columns to PR #7's schema.
            columns = {row[1] for row in db.execute("PRAGMA table_info(analyses)")}
            for name in ("lease_token", "lease_expires_at"):
                if name not in columns:
                    db.execute(f"ALTER TABLE analyses ADD COLUMN {name} TEXT")
            db.execute(
                "INSERT OR IGNORE INTO app_settings(key,value,updated_at) VALUES('history_retention_days','30',?)",
                (utc_now(),),
            )
            db.execute(
                "INSERT OR IGNORE INTO schema_migrations(version,applied_at) VALUES(?,?)", (SCHEMA_VERSION, utc_now())
            )
            db.execute("COMMIT")
        except Exception:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise


def create_analysis(database_path: str | Path, analysis_id: str, input_type: str, file_count: int) -> None:
    now = utc_now()
    with _connection(database_path) as db:
        db.execute(
            "INSERT INTO analyses(id,status,input_type,created_at,updated_at,file_count) VALUES(?,?,?,?,?,?)",
            (analysis_id, "queued", input_type, now, now, file_count),
        )


def get_analysis(database_path: str | Path, analysis_id: str) -> dict[str, Any] | None:
    with _connection(database_path) as db:
        row = db.execute("SELECT * FROM analyses WHERE id=?", (analysis_id,)).fetchone()
        return dict(row) if row else None


def list_analyses(database_path: str | Path, limit: int, offset: int) -> tuple[list[dict], int]:
    with _connection(database_path) as db:
        total = db.execute("SELECT COUNT(*) FROM analyses").fetchone()[0]
        rows = db.execute(
            "SELECT id,status,input_type,created_at,updated_at,finished_at,file_count,processed_count,"
            "error_code,error_message,results_json FROM analyses ORDER BY created_at DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [dict(row) for row in rows], int(total)


def claim_next_analysis(database_path: str | Path, lease_seconds: int = 600) -> tuple[str, str] | None:
    """Atomically claim a job; workers must heartbeat using the returned fencing token."""
    import uuid

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    db = connect(database_path)
    try:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT id FROM analyses WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
        if not row:
            db.execute("COMMIT")
            return None
        now = datetime.now(UTC)
        token = str(uuid.uuid4())
        expiry = (now + timedelta(seconds=lease_seconds)).isoformat(timespec="microseconds")
        db.execute(
            "UPDATE analyses SET status='processing',updated_at=?,lease_token=?,lease_expires_at=? "
            "WHERE id=? AND status='queued'",
            (now.isoformat(timespec="microseconds"), token, expiry, row["id"]),
        )
        db.execute("COMMIT")
        return row["id"], token
    except Exception:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        db.close()


def heartbeat_analysis(database_path: str | Path, analysis_id: str, lease_token: str, lease_seconds: int = 600) -> bool:
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    now = datetime.now(UTC)
    expiry = (now + timedelta(seconds=lease_seconds)).isoformat(timespec="microseconds")
    with _connection(database_path) as db:
        cursor = db.execute(
            "UPDATE analyses SET updated_at=?,lease_expires_at=? WHERE id=? AND status='processing' "
            "AND lease_token=? AND lease_expires_at>?",
            (
                now.isoformat(timespec="microseconds"),
                expiry,
                analysis_id,
                lease_token,
                now.isoformat(timespec="microseconds"),
            ),
        )
        return cursor.rowcount == 1


def update_progress(database_path: str | Path, analysis_id: str, processed: int, lease_token: str) -> bool:
    with _connection(database_path) as db:
        cursor = db.execute(
            "UPDATE analyses SET processed_count=?,updated_at=? WHERE id=? AND status='processing' "
            "AND lease_token=? AND lease_expires_at>?",
            (processed, utc_now(), analysis_id, lease_token, utc_now()),
        )
        return cursor.rowcount == 1


def finish_analysis(database_path: str | Path, analysis_id: str, results: list[dict], lease_token: str) -> bool:
    now = utc_now()
    with _connection(database_path) as db:
        cursor = db.execute(
            "UPDATE analyses SET status='succeeded',processed_count=file_count,updated_at=?,finished_at=?,"
            "results_json=?,error_code=NULL,error_message=NULL,lease_token=NULL,lease_expires_at=NULL "
            "WHERE id=? AND status='processing' AND lease_token=? AND lease_expires_at>?",
            (now, now, json.dumps(results, ensure_ascii=False), analysis_id, lease_token, now),
        )
        return cursor.rowcount == 1


def fail_analysis(
    database_path: str | Path, analysis_id: str, error_code: str, error_message: str, lease_token: str
) -> bool:
    now = utc_now()
    with _connection(database_path) as db:
        cursor = db.execute(
            "UPDATE analyses SET status='failed',updated_at=?,finished_at=?,error_code=?,error_message=?,"
            "lease_token=NULL,lease_expires_at=NULL WHERE id=? AND status='processing' "
            "AND lease_token=? AND lease_expires_at>?",
            (now, now, error_code, error_message[:500], analysis_id, lease_token, now),
        )
        return cursor.rowcount == 1


def delete_analysis(database_path: str | Path, analysis_id: str) -> bool:
    with _connection(database_path) as db:
        cursor = db.execute("DELETE FROM analyses WHERE id=? AND status!='processing'", (analysis_id,))
        return cursor.rowcount > 0


def get_setting(database_path: str | Path, key: str, default: str) -> str:
    with _connection(database_path) as db:
        row = db.execute("SELECT value FROM app_settings WHERE key=?", (key,)).fetchone()
        return str(row["value"]) if row else default


def set_setting(database_path: str | Path, key: str, value: str) -> None:
    with _connection(database_path) as db:
        db.execute(
            "INSERT INTO app_settings(key,value,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
            (key, value, utc_now()),
        )


def cleanup_expired_analyses(database_path: str | Path, jobs_dir: str | Path, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    with _connection(database_path) as db:
        raw_days = db.execute("SELECT value FROM app_settings WHERE key='history_retention_days'").fetchone()
        try:
            retention_days = min(max(int(raw_days["value"]) if raw_days else 30, 1), 365)
        except (TypeError, ValueError):
            retention_days = 30
        cutoff = (now - timedelta(days=retention_days)).isoformat(timespec="seconds")
        rows = db.execute(
            "SELECT id FROM analyses WHERE status IN ('succeeded','failed','cancelled') "
            "AND finished_at IS NOT NULL AND finished_at < ?",
            (cutoff,),
        ).fetchall()
        expired_ids = [row["id"] for row in rows]
        if expired_ids:
            db.executemany("DELETE FROM analyses WHERE id=?", [(item,) for item in expired_ids])
        known_ids = {row[0] for row in db.execute("SELECT id FROM analyses").fetchall()}
    root = Path(jobs_dir)
    if root.is_dir():
        cutoff_epoch = (now - timedelta(days=retention_days)).timestamp()
        for child in root.iterdir():
            try:
                if child.is_dir() and child.name not in known_ids and child.stat().st_mtime < cutoff_epoch:
                    shutil.rmtree(child, ignore_errors=True)
            except OSError:
                continue
        for item in expired_ids:
            shutil.rmtree(root / item, ignore_errors=True)
    return len(expired_ids)


def reconcile_orphaned_job_directories(
    database_path: str | Path,
    jobs_dir: str | Path,
    now: datetime | None = None,
    grace_period: timedelta = timedelta(hours=1),
) -> int:
    """Remove untracked job directories left by a crash after the file rename."""
    if grace_period.total_seconds() <= 0:
        raise ValueError("grace_period must be positive")
    now = now or datetime.now(UTC)
    cutoff = (now - grace_period).timestamp()
    with _connection(database_path) as db:
        known_ids = {row[0] for row in db.execute("SELECT id FROM analyses").fetchall()}
    root = Path(jobs_dir)
    if not root.is_dir():
        return 0
    removed = 0
    for child in root.iterdir():
        try:
            if (
                child.is_dir()
                and not child.is_symlink()
                and child.name not in known_ids
                and child.stat().st_mtime < cutoff
            ):
                shutil.rmtree(child)
                removed += 1
        except OSError:
            continue
    return removed


def recover_stale_analyses(database_path: str | Path, now: datetime | None = None) -> int:
    """Requeue only jobs whose explicit lease expired; heartbeat renews live jobs."""
    now = now or datetime.now(UTC)
    stamp = now.isoformat(timespec="microseconds")
    with _connection(database_path) as db:
        cursor = db.execute(
            "UPDATE analyses SET status='queued',updated_at=?,lease_token=NULL,lease_expires_at=NULL,"
            "error_code=NULL,error_message=NULL WHERE status='processing' "
            "AND lease_expires_at IS NOT NULL AND lease_expires_at < ?",
            (stamp, stamp),
        )
        return cursor.rowcount
