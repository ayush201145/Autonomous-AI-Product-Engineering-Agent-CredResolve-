from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Optional


@dataclass
class CollectionSummary:
    business_date: str
    total_accounts_paid: int
    gross_collected: float
    reversed_amount: float
    net_collected: float


def get_dashboard_summary(conn: sqlite3.Connection, business_date: Optional[str] = None) -> CollectionSummary:
    """Compute collection totals shown on the operations dashboard.

    BUG-101: Currently includes 'REVERSED' transactions inside net_collected because
    the filter only excludes 'FAILED' rows, causing inflated dashboard totals compared
    to the settlement ledger.
    """
    cursor = conn.cursor()
    if business_date:
        cursor.execute(
            """
            SELECT account_id, amount, status
            FROM collection_payments
            WHERE payment_date = ?
            """,
            (business_date,),
        )
    else:
        cursor.execute("SELECT account_id, amount, status FROM collection_payments")

    rows = cursor.fetchall()
    paid_accounts = set()
    gross_collected = 0.0
    reversed_amount = 0.0
    net_collected = 0.0

    for account_id, amount, status in rows:
        if status == "FAILED":
            continue
        if status == "REVERSED":
            reversed_amount += float(amount)
        # Bug: REVERSED rows are still accumulated into net_collected and paid_accounts
        paid_accounts.add(account_id)
        gross_collected += float(amount)
        net_collected += float(amount)

    return CollectionSummary(
        business_date=business_date or "ALL",
        total_accounts_paid=len(paid_accounts),
        gross_collected=round(gross_collected, 2),
        reversed_amount=round(reversed_amount, 2),
        net_collected=round(net_collected, 2),
    )


def get_agent_collection_breakdown(conn: sqlite3.Connection, business_date: str) -> list[dict]:
    """Return per-agent valid collection totals for settled and partial payments."""
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT agent_id,
               COUNT(DISTINCT account_id) AS accounts,
               COALESCE(SUM(CASE WHEN status IN ('SETTLED', 'PARTIAL') THEN amount ELSE 0 END), 0) AS valid_total
        FROM collection_payments
        WHERE payment_date = ?
        GROUP BY agent_id
        ORDER BY agent_id
        """,
        (business_date,),
    )
    return [
        {"agent_id": row[0], "accounts": row[1], "valid_total": round(float(row[2]), 2)}
        for row in cursor.fetchall()
    ]
