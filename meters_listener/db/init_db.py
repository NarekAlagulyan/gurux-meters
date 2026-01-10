from __future__ import annotations

from pathlib import Path

from psycopg_pool import ConnectionPool


def init_db(*, pool: ConnectionPool, schema_path: str) -> None:
    """Apply the client-provided SQL schema to the configured database."""
    path = Path(schema_path).expanduser().resolve()
    sql = path.read_text(encoding="utf-8")
    with pool.connection() as conn:
        conn.execute(sql)
        conn.commit()
