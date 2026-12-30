"""SQLite 3.49+ database layer with WAL mode, migrations, and thread safety (Agent 9)."""
from __future__ import annotations

import contextlib
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterator


class Database:
    """Thread-safe SQLite manager using thread-local connections in WAL mode."""

    def __init__(self, db_path: Path, migrations_dir: Path):
        self.db_path = Path(db_path)
        self.migrations_dir = Path(migrations_dir)
        self._local = threading.local()
        self._write_lock = threading.RLock()
        self._conns: list[sqlite3.Connection] = []
        self._conns_lock = threading.Lock()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def _new_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA busy_timeout = 10000;")
        conn.execute("PRAGMA temp_store = MEMORY;")
        conn.execute("PRAGMA cache_size = -16000;")
        with self._conns_lock:
            self._conns.append(conn)
        return conn

    def get_conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = self._new_conn()
            self._local.conn = conn
        return conn

    def close_all(self) -> None:
        with self._conns_lock:
            for conn in self._conns:
                try:
                    conn.close()
                except Exception:
                    pass
            self._conns.clear()
        self._local = threading.local()

    def migrate(self) -> list[str]:
        """Run all unapplied .sql files in migrations_dir in sorted order."""
        applied: list[str] = []
        conn = self.get_conn()
        with self._write_lock:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
                )
                """
            )
            existing = {
                row["version"]
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }
            for sql_file in sorted(self.migrations_dir.glob("*.sql")):
                version = sql_file.stem
                if version in existing:
                    continue
                script = sql_file.read_text(encoding="utf-8")
                # executescript() manages its own implicit commit in Python sqlite3
                conn.executescript(script)
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (?)",
                    (version,),
                )
                applied.append(version)
        return applied

    @contextlib.contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = self.get_conn()
        with self._write_lock:
            in_tx = conn.in_transaction
            if not in_tx:
                conn.execute("BEGIN IMMEDIATE;")
            try:
                yield conn
                if not in_tx:
                    conn.execute("COMMIT;")
            except Exception:
                if not in_tx and conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise

    def query_all(self, sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
        cur = self.get_conn().execute(sql, params)
        return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
        cur = self.get_conn().execute(sql, params)
        row = cur.fetchone()
        return dict(row) if row is not None else None

    def execute(self, sql: str, params: tuple | list = ()) -> int:
        with self.transaction() as conn:
            cur = conn.execute(sql, params)
            return int(cur.lastrowid or 0)

    def execute_rowcount(self, sql: str, params: tuple | list = ()) -> int:
        with self.transaction() as conn:
            cur = conn.execute(sql, params)
            return int(cur.rowcount or 0)

    def ping(self) -> bool:
        row = self.query_one("SELECT 1 AS ok")
        return bool(row and row["ok"] == 1)

    def get_applied_migrations(self) -> list[str]:
        rows = self.query_all("SELECT version FROM schema_migrations ORDER BY version")
        return [r["version"] for r in rows]
