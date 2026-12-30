"""Dual-engine database layer: SQLite 3.49+ (WAL) and PostgreSQL 15+ (Agent 9)."""
from __future__ import annotations

import contextlib
import re
import sqlite3
import threading
from pathlib import Path
from typing import Any, Iterator

_INSERT_OR_IGNORE_RE = re.compile(r"^\s*INSERT\s+OR\s+IGNORE\s+INTO\s+", re.IGNORECASE)
_INSERT_RE = re.compile(r"^\s*INSERT\s+INTO\s+", re.IGNORECASE)
_RETURNING_RE = re.compile(r"\bRETURNING\b", re.IGNORECASE)
_IS_TRUE_BOOL_COLS = (
    "is_active",
    "is_public",
    "is_internal",
    "is_read",
    "email_verified",
    "mfa_enabled",
    "in_app_enabled",
    "email_enabled",
    "sms_enabled",
    "status_updates",
    "assignments",
    "comments",
)


def _adapt_sql_for_postgres(sql: str, *, expect_lastrowid: bool = False) -> str:
    """Translate portable SQLite-flavored SQL queries to PostgreSQL dialect."""
    out = sql.replace("?", "%s")
    if _INSERT_OR_IGNORE_RE.match(out):
        out = _INSERT_OR_IGNORE_RE.sub("INSERT INTO ", out)
        if "ON CONFLICT" not in out.upper():
            out = out.rstrip().rstrip(";") + " ON CONFLICT DO NOTHING"
    # Coerce SQLite strftime expressions if any remain
    out = out.replace("strftime('%Y-%m-%dT%H:%M:%SZ', 'now')", "NOW()")
    # Coerce SQLite 0/1 literals on known boolean columns when comparing directly
    for col in _IS_TRUE_BOOL_COLS:
        out = re.sub(rf"\b{col}\s*=\s*1\b", f"{col} = TRUE", out)
        out = re.sub(rf"\b{col}\s*=\s*0\b", f"{col} = FALSE", out)
    if expect_lastrowid and _INSERT_RE.match(out) and not _RETURNING_RE.search(out):
        # Only append RETURNING id when not an ON CONFLICT DO NOTHING junction table
        if "ON CONFLICT DO NOTHING" not in out.upper():
            out = out.rstrip().rstrip(";") + " RETURNING id"
    return out


class _PgCursorWrapper:
    def __init__(self, cur: Any, lastrowid: int | None = None):
        self._cur = cur
        self.lastrowid = lastrowid if lastrowid is not None else 0
        self.rowcount = getattr(cur, "rowcount", 0)

    def fetchone(self) -> Any:
        return self._cur.fetchone()

    def fetchall(self) -> list[Any]:
        return self._cur.fetchall()


class _PgConnWrapper:
    """Adapter presenting a SQLite-compatible .execute()/.in_transaction interface over psycopg/psycopg2."""

    def __init__(self, raw_conn: Any, is_psycopg3: bool):
        self._conn = raw_conn
        self._is_v3 = is_psycopg3
        self.in_transaction = False

    def execute(self, sql: str, params: tuple | list = ()) -> _PgCursorWrapper:
        expect_id = bool(_INSERT_RE.match(sql) and not _RETURNING_RE.search(sql) and "incident_upvotes" not in sql.lower() and "notification_preferences" not in sql.lower() and "schema_migrations" not in sql.lower())
        pg_sql = _adapt_sql_for_postgres(sql, expect_lastrowid=expect_id)
        pg_params = tuple(_coerce_pg_param(p) for p in params) if params else ()
        cur = self._conn.cursor()
        if pg_params:
            cur.execute(pg_sql, pg_params)
        else:
            cur.execute(pg_sql)
        last_id = None
        if expect_id and "RETURNING id" in pg_sql:
            row = cur.fetchone()
            if row is not None:
                last_id = row["id"] if isinstance(row, dict) else row[0]
        return _PgCursorWrapper(cur, last_id)

    def executescript(self, script: str) -> None:
        cur = self._conn.cursor()
        cur.execute(script)


def _coerce_pg_param(val: Any) -> Any:
    return val


def _row_to_dict(cur: Any, row: Any) -> dict[str, Any]:
    if isinstance(row, dict):
        return dict(row)
    if isinstance(row, sqlite3.Row):
        return dict(row)
    cols = [d[0] for d in (cur.description or [])]
    return dict(zip(cols, row))


def _load_postgres_driver():
    """Import psycopg (v3) or psycopg2 if installed."""
    try:
        import psycopg  # type: ignore
        from psycopg.rows import dict_row  # type: ignore

        return ("psycopg3", psycopg, dict_row)
    except ImportError:
        pass
    try:
        import psycopg2  # type: ignore
        import psycopg2.extras  # type: ignore

        return ("psycopg2", psycopg2, psycopg2.extras.RealDictCursor)
    except ImportError:
        return (None, None, None)


def postgres_driver_available() -> str | None:
    name, _, _ = _load_postgres_driver()
    return name


class Database:
    """Thread-safe dual-engine database manager supporting SQLite (WAL) and PostgreSQL."""

    def __init__(
        self,
        db_path: Path,
        migrations_dir: Path,
        *,
        database_url: str = "",
        pg_migrations_dir: Path | None = None,
    ):
        self.db_path = Path(db_path)
        self.database_url = (database_url or "").strip()
        self.is_postgres = self.database_url.startswith(("postgres://", "postgresql://"))
        self.dialect = "postgres" if self.is_postgres else "sqlite"
        self.migrations_dir = Path(pg_migrations_dir if (self.is_postgres and pg_migrations_dir) else migrations_dir)
        self._local = threading.local()
        self._write_lock = threading.RLock()
        self._conns: list[Any] = []
        self._conns_lock = threading.Lock()
        self._pg_driver_name: str | None = None
        self._pg_mod: Any = None
        self._pg_row_factory: Any = None

        if self.is_postgres:
            name, mod, rf = _load_postgres_driver()
            if not name:
                raise RuntimeError(
                    "DATABASE_URL is set to PostgreSQL, but neither 'psycopg' (v3) nor 'psycopg2' is installed. "
                    "Install with: pip install -r requirements-prod.txt"
                )
            self._pg_driver_name = name
            self._pg_mod = mod
            self._pg_row_factory = rf
        else:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

    # --- Portable SQL expression helpers ---
    def expr_hours_between(self, later_col: str, earlier_col: str) -> str:
        if self.is_postgres:
            return f"EXTRACT(EPOCH FROM ({later_col} - {earlier_col})) / 3600.0"
        return f"(julianday({later_col}) - julianday({earlier_col})) * 24.0"

    def expr_date_str(self, col: str) -> str:
        if self.is_postgres:
            return f"to_char({col} AT TIME ZONE 'UTC', 'YYYY-MM-DD')"
        return f"substr({col}, 1, 10)"

    def expr_bool(self, val: bool) -> Any:
        if self.is_postgres:
            return bool(val)
        return 1 if val else 0

    def _new_conn(self) -> Any:
        if self.is_postgres:
            if self._pg_driver_name == "psycopg3":
                conn = self._pg_mod.connect(
                    self.database_url,
                    autocommit=True,
                    row_factory=self._pg_row_factory,
                    connect_timeout=10,
                )
            else:
                conn = self._pg_mod.connect(
                    self.database_url,
                    cursor_factory=self._pg_row_factory,
                    connect_timeout=10,
                )
                conn.autocommit = True
            with self._conns_lock:
                self._conns.append(conn)
            return conn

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

    def get_conn(self) -> Any:
        conn = getattr(self._local, "conn", None)
        if conn is not None and self.is_postgres:
            if getattr(conn, "closed", False):
                conn = None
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
            if self.is_postgres:
                cur = conn.cursor()
                cur.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version TEXT PRIMARY KEY,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                    )
                    """
                )
                cur.execute("SELECT version FROM schema_migrations")
                existing = {
                    (r["version"] if isinstance(r, dict) else r[0]) for r in cur.fetchall()
                }
                for sql_file in sorted(self.migrations_dir.glob("*.sql")):
                    version = sql_file.stem
                    if version in existing:
                        continue
                    script = sql_file.read_text(encoding="utf-8")
                    conn.autocommit = False
                    try:
                        cur.execute(script)
                        cur.execute(
                            "INSERT INTO schema_migrations (version) VALUES (%s) ON CONFLICT DO NOTHING",
                            (version,),
                        )
                        conn.commit()
                        applied.append(version)
                    except Exception:
                        conn.rollback()
                        raise
                    finally:
                        conn.autocommit = True
                return applied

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
                conn.executescript(script)
                conn.execute("PRAGMA foreign_keys = ON;")
                conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (?)",
                    (version,),
                )
                applied.append(version)
        return applied

    @contextlib.contextmanager
    def transaction(self) -> Iterator[Any]:
        conn = self.get_conn()
        if self.is_postgres:
            wrapper = getattr(self._local, "pg_wrapper", None)
            nested = wrapper is not None and wrapper.in_transaction
            if not nested:
                wrapper = _PgConnWrapper(conn, self._pg_driver_name == "psycopg3")
                wrapper.in_transaction = True
                self._local.pg_wrapper = wrapper
                conn.autocommit = False
            try:
                yield wrapper
                if not nested:
                    conn.commit()
            except Exception:
                if not nested:
                    conn.rollback()
                raise
            finally:
                if not nested:
                    wrapper.in_transaction = False
                    conn.autocommit = True
                    self._local.pg_wrapper = None
            return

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
        if self.is_postgres:
            pg_sql = _adapt_sql_for_postgres(sql, expect_lastrowid=False)
            cur = self.get_conn().cursor()
            if params:
                cur.execute(pg_sql, tuple(params))
            else:
                cur.execute(pg_sql)
            return [_row_to_dict(cur, r) for r in cur.fetchall()]
        cur = self.get_conn().execute(sql, params)
        return [dict(row) for row in cur.fetchall()]

    def query_one(self, sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
        if self.is_postgres:
            pg_sql = _adapt_sql_for_postgres(sql, expect_lastrowid=False)
            cur = self.get_conn().cursor()
            if params:
                cur.execute(pg_sql, tuple(params))
            else:
                cur.execute(pg_sql)
            row = cur.fetchone()
            return _row_to_dict(cur, row) if row is not None else None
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
        try:
            row = self.query_one("SELECT 1 AS ok")
            return bool(row and row["ok"] == 1)
        except Exception:
            return False

    def get_applied_migrations(self) -> list[str]:
        rows = self.query_all("SELECT version FROM schema_migrations ORDER BY version")
        return [r["version"] for r in rows]
