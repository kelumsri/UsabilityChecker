"""SQLite online backup and restore utilities (FR-030, NFR-009)."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path


def create_backup(db_path: str, backup_dir: str, prefix: str = "usabilitycheck_backup") -> Path:
    """Create a consistent SQLite backup using the SQLite backup API."""
    src_path = Path(db_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"Database file not found: {src_path}")

    dest_dir = Path(backup_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest_path = dest_dir / f"{prefix}_{stamp}.db"

    src_conn = sqlite3.connect(str(src_path))
    dest_conn = sqlite3.connect(str(dest_path))
    try:
        src_conn.backup(dest_conn)
    finally:
        dest_conn.close()
        src_conn.close()
    return dest_path


def restore_backup(backup_path: str, db_path: str) -> Path:
    """Restore a SQLite backup file safely after running an integrity check."""
    src_path = Path(backup_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"Backup file not found: {src_path}")

    # Verify backup integrity before overwriting target database.
    check_conn = sqlite3.connect(str(src_path))
    try:
        result = check_conn.execute("PRAGMA integrity_check;").fetchone()
        if not result or result[0] != "ok":
            raise ValueError(f"Backup integrity check failed: {result}")
    finally:
        check_conn.close()

    dest_path = Path(db_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)

    src_conn = sqlite3.connect(str(src_path))
    dest_conn = sqlite3.connect(str(dest_path))
    try:
        src_conn.backup(dest_conn)
    finally:
        dest_conn.close()
        src_conn.close()
    return dest_path
