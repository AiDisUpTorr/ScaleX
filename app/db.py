import json
import os
import shutil
import sqlite3
from datetime import datetime

DB_PATH = os.getenv("DB_PATH", "/app/data/simulator.db")
BACKUP_PATH = os.getenv("BACKUP_PATH", "/app/data/simulator_backup.db")
UPLOAD_DIR = os.getenv("UPLOAD_DIR", "/app/data/uploads")


def get_conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            username TEXT PRIMARY KEY,
            role TEXT NOT NULL,
            display_name TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS files (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner TEXT NOT NULL,
            filename TEXT NOT NULL,
            size_bytes INTEGER NOT NULL,
            upload_ms REAL NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS event_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_type TEXT NOT NULL,
            actor TEXT NOT NULL,
            details TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mode TEXT NOT NULL,
            autoscaling_enabled INTEGER NOT NULL,
            rps REAL NOT NULL,
            avg_queue_delay_ms REAL NOT NULL,
            active_workers INTEGER NOT NULL,
            instance_hours REAL NOT NULL,
            recorded_at TEXT NOT NULL
        )
    """)

    seed_users = [
        ("student1", "student", "Alex Student"),
        ("faculty1", "faculty", "Dr. Sam Faculty"),
        ("admin1", "admin", "Jordan Admin"),
    ]
    cur.executemany(
        "INSERT OR IGNORE INTO users (username, role, display_name) VALUES (?, ?, ?)",
        seed_users,
    )
    conn.commit()
    conn.close()


def log_event(event_type: str, actor: str, details: str):
    conn = get_conn()
    conn.execute(
        "INSERT INTO event_logs (event_type, actor, details, created_at) VALUES (?, ?, ?, ?)",
        (event_type, actor, details, datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def record_metric(
    mode: str,
    autoscaling_enabled: bool,
    rps: float,
    avg_queue_delay_ms: float,
    active_workers: int,
    instance_hours: float,
):
    conn = get_conn()
    conn.execute(
        """
        INSERT INTO metrics
        (mode, autoscaling_enabled, rps, avg_queue_delay_ms, active_workers, instance_hours, recorded_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            mode,
            1 if autoscaling_enabled else 0,
            rps,
            avg_queue_delay_ms,
            active_workers,
            instance_hours,
            datetime.utcnow().isoformat(),
        ),
    )
    conn.commit()
    conn.close()


def export_backup() -> str:
    conn = get_conn()
    b_conn = sqlite3.connect(BACKUP_PATH)
    conn.backup(b_conn)
    b_conn.close()
    conn.close()
    log_event("BACKUP_EXPORT", "admin1", f"Exported SQLite snapshot to {BACKUP_PATH}")
    return BACKUP_PATH


def restore_backup() -> bool:
    if not os.path.exists(BACKUP_PATH):
        return False
    shutil.copyfile(BACKUP_PATH, DB_PATH)
    log_event("BACKUP_RESTORE", "admin1", f"Restored database from {BACKUP_PATH}")
    return True


def export_logs_json() -> str:
    conn = get_conn()
    rows = [dict(r) for r in conn.execute("SELECT * FROM event_logs ORDER BY id DESC").fetchall()]
    conn.close()
    return json.dumps(rows, indent=2)