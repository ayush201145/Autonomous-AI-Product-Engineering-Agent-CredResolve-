from __future__ import annotations

from sample_app.services.report_exporter import export_collections_csv


def test_export_collections_csv_formats_rows() -> None:
    csv_text = export_collections_csv(
        [
            {
                "account_id": "ACC-1001",
                "agent_id": "AG-101",
                "amount": 45000.0,
                "status": "SETTLED",
                "payment_date": "2026-12-12",
            }
        ]
    )
    lines = csv_text.strip().splitlines()
    assert lines[0] == "account_id,agent_id,amount,status,payment_date"
    assert "ACC-1001,AG-101,45000.0,SETTLED,2026-12-12" in lines[1]
