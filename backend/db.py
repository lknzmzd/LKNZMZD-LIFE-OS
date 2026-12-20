"""Transactional PostgreSQL connections and schema migrations."""
import os
from contextlib import contextmanager
import psycopg
from psycopg.rows import dict_row
from backend.finance_schema import FINANCE_MIGRATION

MIGRATIONS = (
    """
    CREATE TABLE owner_account (
        id INTEGER PRIMARY KEY CHECK(id=1), email TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY, owner_id INTEGER NOT NULL REFERENCES owner_account(id) ON DELETE CASCADE,
        expires_at TIMESTAMPTZ NOT NULL
    );
    CREATE INDEX sessions_expiry ON sessions(expires_at);
    CREATE TABLE tasks (
        id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
        owner_id INTEGER NOT NULL REFERENCES owner_account(id) ON DELETE CASCADE,
        title TEXT NOT NULL CHECK(char_length(btrim(title)) BETWEEN 1 AND 120),
        priority TEXT NOT NULL CHECK(priority IN ('Normal','High')),
        done BOOLEAN NOT NULL DEFAULT FALSE
    );
    CREATE TABLE login_throttle (
        id INTEGER PRIMARY KEY CHECK(id=1), window_start TIMESTAMPTZ NOT NULL DEFAULT now(),
        failures INTEGER NOT NULL DEFAULT 0 CHECK(failures>=0)
    );
    INSERT INTO login_throttle(id) VALUES (1);
    """,
    FINANCE_MIGRATION,
)


@contextmanager
def connection():
    with psycopg.connect(os.getenv("LIFEOS_DATABASE_URL", ""), row_factory=dict_row, connect_timeout=5) as conn:
        yield conn


def migrate():
    with connection() as conn:
        conn.execute("SELECT pg_advisory_xact_lock(75203402)")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_versions(version INTEGER PRIMARY KEY)")
        applied = {r["version"] for r in conn.execute("SELECT version FROM schema_versions")}
        if applied != set(range(1, max(applied, default=0)+1)) or max(applied, default=0)>len(MIGRATIONS):
            raise RuntimeError("Unsupported migration history")
        for version, sql in enumerate(MIGRATIONS, 1):
            if version not in applied:
                conn.execute(sql)
                conn.execute("INSERT INTO schema_versions(version) VALUES (%s)", (version,))

