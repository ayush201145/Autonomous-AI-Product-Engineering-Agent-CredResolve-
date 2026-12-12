from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from app.core.config import settings

FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|PRAGMA|ATTACH|DETACH|VACUUM|REINDEX|BEGIN|COMMIT|ROLLBACK)\b",
    re.IGNORECASE,
)


def _ensure_sample_db_exists() -> Path:
    db_path = (settings.resolved_sandbox_source / "db" / "credcollect_ops.db").resolve()
    if not db_path.exists():
        root_parent = str(settings.resolved_sandbox_source.resolve().parent)
        if root_parent not in sys.path:
            sys.path.insert(0, root_parent)
        from sample_app.db.init_sample_db import ensure_sample_db

        ensure_sample_db(db_path)
    return db_path


def validate_readonly_sql(sql: str) -> str:
    cleaned = sql.strip()
    if not cleaned:
        raise ValueError("SQL query cannot be empty")
    # Strip single trailing semicolon, disallow multi-statement chaining
    if cleaned.endswith(";"):
        cleaned = cleaned[:-1].strip()
    if ";" in cleaned:
        raise ValueError("Multiple SQL statements are prohibited in read-only inspector")
    if not re.match(r"^(SELECT|WITH)\b", cleaned, re.IGNORECASE):
        raise ValueError("Only SELECT or WITH queries are permitted")
    if FORBIDDEN_SQL_RE.search(cleaned):
        raise ValueError("Disallowed SQL keyword detected in read-only query")
    return cleaned


def query_readonly_db(sql: str, max_rows: int = 100) -> dict[str, Any]:
    safe_sql = validate_readonly_sql(sql)
    db_path = _ensure_sample_db_exists()
    uri = f"file:{db_path.as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        cur = conn.cursor()
        cur.execute(safe_sql)
        columns = [desc[0] for desc in cur.description] if cur.description else []
        rows = [dict(zip(columns, r)) for r in cur.fetchmany(max_rows)]
        return {
            "sql": safe_sql,
            "columns": columns,
            "rows": rows,
            "row_count": len(rows),
            "summary": f"Read-only query returned {len(rows)} rows",
        }
    finally:
        conn.close()
