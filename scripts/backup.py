#!/usr/bin/env python3
"""Safe online backup & integrity verification tool for SQLite and PostgreSQL (Agent 9 & Agent 13)."""
from __future__ import annotations

import argparse
import datetime as dt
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


def backup_sqlite(db_path: Path, backup_dir: Path) -> Path:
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
    finally:
        dst.close()
        src.close()

    manifest = {
        "engine": "sqlite",
        "file": target.name,
        "size_bytes": target.stat().st_size,
        "sha256": _sha256_file(target),
        "counts": counts,
        "created_at": stamp,
    }
    target.with_suffix(".db.manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"BACKUP_OK engine=sqlite path={target} size={manifest['size_bytes']} sha256={manifest['sha256'][:16]}... counts={counts}")
    return target


def backup_postgres(database_url: str, backup_dir: Path) -> Path:
    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        raise RuntimeError("pg_dump not found on PATH. Install postgresql-client to back up PostgreSQL.")
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    target = backup_dir / f"civicpulse-pg-{stamp}.dump"
    proc = subprocess.run(
        [pg_dump, "--format=custom", "--no-owner", "--file", str(target), database_url],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"pg_dump failed: {proc.stderr.strip()}")
    manifest = {
        "engine": "postgres",
        "file": target.name,
        "size_bytes": target.stat().st_size,
        "sha256": _sha256_file(target),
        "created_at": stamp,
    }
    target.with_suffix(".dump.manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"BACKUP_OK engine=postgres path={target} size={manifest['size_bytes']} sha256={manifest['sha256'][:16]}...")
    return target


def prune_old_backups(backup_dir: Path, keep_last: int) -> int:
    if keep_last <= 0 or not backup_dir.exists():
        return 0
    files = sorted(
        [p for p in backup_dir.iterdir() if p.is_file() and (p.suffix in (".db", ".dump"))],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    removed = 0
    for old in files[keep_last:]:
        old.unlink(missing_ok=True)
        Path(str(old) + ".manifest.json").unlink(missing_ok=True)
        removed += 1
    return removed


def main() -> int:
    parser = argparse.ArgumentParser(description="CivicPulse online backup (SQLite / PostgreSQL)")
    parser.add_argument("--db", default=os.environ.get("CIVICPULSE_DB_PATH", "data/civicpulse.db"))
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--out", default="data/backups")
    parser.add_argument("--keep", type=int, default=14, help="Retain latest N backups (0 = disable pruning)")
    args = parser.parse_args()
    try:
        if args.database_url.startswith(("postgres://", "postgresql://")):
            backup_postgres(args.database_url, Path(args.out))
        else:
            backup_sqlite(Path(args.db), Path(args.out))
        removed = prune_old_backups(Path(args.out), args.keep)
        if removed:
            print(f"BACKUP_PRUNED count={removed}")
        return 0
    except Exception as exc:
        print(f"BACKUP_FAILED error={exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
