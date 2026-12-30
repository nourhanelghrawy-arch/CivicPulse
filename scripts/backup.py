#!/usr/bin/env python3
"""Safe online SQLite backup & integrity verification tool for CivicPulse."""
from __future__ import annotations

import argparse
import datetime as dt
import os
import sqlite3
import sys
from pathlib import Path


def backup_database(db_path: Path, backup_dir: Path) -> Path:
    if not db_path.exists():
        raise FileNotFoundError(f"Database file not found: {db_path}")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = backup_dir / f"civicpulse-{stamp}.db"

    src = sqlite3.connect(str(db_path), timeout=30.0)
    dst = sqlite3.connect(str(target), timeout=30.0)
    try:
        src.backup(dst)
        check = dst.execute("PRAGMA integrity_check;").fetchone()
        if not check or check[0] != "ok":
            raise RuntimeError(f"Backup integrity check failed: {check}")
        counts = {
            tbl: dst.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            for tbl in ("users", "incidents", "incident_photos", "audit_logs")
        }
        print(f"BACKUP_OK path={target} size={target.stat().st_size} counts={counts}")
    finally:
        dst.close()
        src.close()
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="CivicPulse online SQLite backup")
    parser.add_argument(
        "--db",
        default=os.environ.get("CIVICPULSE_DB_PATH", "data/civicpulse.db"),
        help="Path to SQLite database",
    )
    parser.add_argument(
        "--out",
        default="data/backups",
        help="Directory for backup files",
    )
    args = parser.parse_args()
    try:
        backup_database(Path(args.db), Path(args.out))
        return 0
    except Exception as exc:
        print(f"BACKUP_FAILED error={exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
