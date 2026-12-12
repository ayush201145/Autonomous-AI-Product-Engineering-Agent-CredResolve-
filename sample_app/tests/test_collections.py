from __future__ import annotations

import sqlite3
from pathlib import Path

from sample_app.db.init_sample_db import ensure_sample_db
from sample_app.services.collections import get_agent_collection_breakdown, get_dashboard_summary


def _make_db(tmp_path: Path) -> sqlite3.Connection:
    db_file = ensure_sample_db(tmp_path / "test_ops.db")
    return sqlite3.connect(str(db_file))


def test_agent_breakdown_excludes_reversed_and_failed(tmp_path: Path) -> None:
    conn = _make_db(tmp_path)
    try:
        rows = get_agent_collection_breakdown(conn, "2026-12-12")
        by_agent = {r["agent_id"]: r["valid_total"] for r in rows}
        assert by_agent["AG-101"] == 85000.0
        assert by_agent["AG-102"] == 38500.0
        assert by_agent["AG-103"] == 0.0
    finally:
        conn.close()


def test_dashboard_summary_excludes_reversed_payments(tmp_path: Path) -> None:
    conn = _make_db(tmp_path)
    try:
        summary = get_dashboard_summary(conn, "2026-12-12")
        assert summary.reversed_amount == 25000.0
        assert summary.net_collected == 123500.0
        assert summary.total_accounts_paid == 3
    finally:
        conn.close()
