from __future__ import annotations

import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "credcollect_ops.db"


def ensure_sample_db(db_path: Path | None = None) -> Path:
    """Create and seed the CredCollect Ops operational SQLite database idempotently."""
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(target))
    try:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS collection_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                agent_id TEXT NOT NULL,
                amount REAL NOT NULL,
                status TEXT NOT NULL,
                payment_date TEXT NOT NULL,
                gateway_ref TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS dialer_call_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                agent_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                attempt_hour_ist INTEGER NOT NULL,
                outcome TEXT NOT NULL,
                policy_code TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS whatsapp_delivery_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                account_id TEXT NOT NULL,
                template_version TEXT NOT NULL,
                status TEXT NOT NULL,
                error_message TEXT,
                created_at TEXT NOT NULL
            );
            """
        )

        cur.execute("SELECT COUNT(*) FROM collection_payments")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                """
                INSERT INTO collection_payments (account_id, agent_id, amount, status, payment_date, gateway_ref)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    ("ACC-1001", "AG-101", 45000.00, "SETTLED", "2026-12-12", "GW-9001"),
                    ("ACC-1002", "AG-102", 38500.00, "SETTLED", "2026-12-12", "GW-9002"),
                    ("ACC-1003", "AG-101", 40000.00, "PARTIAL", "2026-12-12", "GW-9003"),
                    ("ACC-1004", "AG-103", 15000.00, "REVERSED", "2026-12-12", "GW-9004"),
                    ("ACC-1005", "AG-102", 10000.00, "REVERSED", "2026-12-12", "GW-9005"),
                    ("ACC-1006", "AG-104", 12000.00, "FAILED", "2026-12-12", "GW-9006"),
                ],
            )

        cur.execute("SELECT COUNT(*) FROM dialer_call_attempts")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                """
                INSERT INTO dialer_call_attempts (agent_id, account_id, attempt_hour_ist, outcome, policy_code, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    ("AG-101", "ACC-1001", 11, "CONNECTED", None, "2026-12-12T11:15:00+05:30"),
                    ("AG-104", "ACC-1009", 19, "BLOCKED_COMPLIANCE", "RBI-TRAI-2024-CALLING-HOURS", "2026-12-12T19:14:00+05:30"),
                    ("AG-105", "ACC-1010", 20, "BLOCKED_COMPLIANCE", "RBI-TRAI-2024-CALLING-HOURS", "2026-12-12T20:03:00+05:30"),
                ],
            )

        cur.execute("SELECT COUNT(*) FROM whatsapp_delivery_logs")
        if cur.fetchone()[0] == 0:
            cur.executemany(
                """
                INSERT INTO whatsapp_delivery_logs (account_id, template_version, status, error_message, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                [
                    ("ACC-1001", "v1_legacy", "FAILED", "Meta template v1_legacy deprecated; requires v2_verified", "2026-12-12T10:30:00+05:30"),
                    ("ACC-1002", "v1_legacy", "FAILED", "Meta template v1_legacy deprecated; requires v2_verified", "2026-12-12T10:31:00+05:30"),
                ],
            )

        conn.commit()
    finally:
        conn.close()
    return target


if __name__ == "__main__":
    path = ensure_sample_db()
    print(f"Seeded sample DB at {path}")
