#!/usr/bin/env python3
"""Verified database restore tool for SQLite and PostgreSQL backups (Agent 9 & Agent 13)."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _verify_manifest(backup_file: Path) -> None:
    manifest_path = Path(str(backup_file) + ".manifest.json")
    if not manifest_path.exists():
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual = _sha256_file(backup_file)
    if actual != manifest.get("sha256"):
        raise RuntimeError(f"Checksum mismatch! expected={manifest.get('sha256')} actual={actual}")


def restore_sqlite(backup_file: Path, target_db: Path) -> None:
    if not backup_file.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_file}")
    _verify_manifest(backup_file)
    # Verify backup DB integrity before replacing target
    src = sqlite3.connect(str(backup_file), timeout=30.0)
    try:
        chk = src.execute("PRAGMA integrity_check;").fetchone()
        if not chk or chk[0] != "ok":
            raise RuntimeError(f"Source backup failed integrity check: {chk}")
        target_db.parent.mkdir(parents=True, exist_ok=True)
        # Safety copy of existing DB
        if target_db.exists():
            shutil.copy2(target_db, Path(str(target_db) + ".pre-restore"))
        dst = sqlite3.connect(str(target_db), timeout=30.0)
        try:
            src.backup(dst)
            chk2 = dst.execute("PRAGMA integrity_check;").fetchone()
            if not chk2 or chk2[0] != "ok":
                raise RuntimeError(f"Restored DB failed integrity check: {chk2}")
            counts = {
                tbl: dst.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
                for tbl in ("users", "incidents", "incident_photos", "audit_logs")
            }
        finally:
            dst.close()
    finally:
        src.close()
    print(f"RESTORE_OK engine=sqlite target={target_db} counts={counts}")


def restore_postgres(backup_file: Path, database_url: str) -> None:
    if not backup_file.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_file}")
    _verify_manifest(backup_file)
    pg_restore = shutil.which("pg_restore")
    if not pg_restore:
        raise RuntimeError("pg_restore not found on PATH. Install postgresql-client.")
    proc = subprocess.run(
        [pg_restore, "--clean", "--if-exists", "--no-owner", "--dbname", database_url, str(backup_file)],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"pg_restore failed: {proc.stderr.strip()}")
    print(f"RESTORE_OK engine=postgres source={backup_file}")


def main() -> int:
    parser = argparse.ArgumentParser(description="CivicPulse verified restore tool")
    parser.add_argument("--from", dest="backup_file", required=True, help="Path to backup .db or .dump file")
    parser.add_argument("--db", default=os.environ.get("CIVICPULSE_DB_PATH", "data/civicpulse.db"))
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    args = parser.parse_args()
    try:
        bf = Path(args.backup_file)
        if args.database_url.startswith(("postgres://", "postgresql://")) or bf.suffix == ".dump":
            if not args.database_url:
                raise ValueError("--database-url or DATABASE_URL is required for PostgreSQL restore.")
            restore_postgres(bf, args.database_url)
        else:
            restore_sqlite(bf, Path(args.db))
        return 0
    except Exception as exc:
        print(f"RESTORE_FAILED error={exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
