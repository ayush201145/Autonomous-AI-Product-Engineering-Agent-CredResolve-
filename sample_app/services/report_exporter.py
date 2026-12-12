from __future__ import annotations

import csv
import io
from typing import Any


def export_collections_csv(rows: list[dict[str, Any]]) -> str:
    """Export collection records into CSV text for operations download."""
    output = io.StringIO()
    fieldnames = ["account_id", "agent_id", "amount", "status", "payment_date"]
    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: row.get(key, "") for key in fieldnames})
    return output.getvalue()
