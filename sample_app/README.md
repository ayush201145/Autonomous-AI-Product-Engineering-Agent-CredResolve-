# CredCollect Ops (`sample_app`)

Target fintech collections and dialer application used as the sandbox repository for autonomous bug investigation, compliance verification, patch testing, and regression checks.

## Modules

- `services/collections.py` — Collection dashboard summary and per-agent breakdown. Contains an intentional defect (`BUG-101`) where `REVERSED` rows are excluded from neither `net_collected` nor `paid_accounts`.
- `services/dialer.py` — Outbound calling gate enforcing `RBI-TRAI-2024-CALLING-HOURS` (`09:00–19:00 IST`) and DND flags from `config/compliance_rules.json`.
- `services/whatsapp_notifier.py` — Payment reminder dispatcher with a multi-constraint defect (`BUG-204`) involving quiet hours, duplicate accounts, and an external template approval dependency (`v1_legacy` vs `v2_verified`).
- `services/report_exporter.py` — CSV export helper.
- `db/init_sample_db.py` — Idempotent seed script creating `credcollect_ops.db`.
- `logs/app.log`, `logs/dialer.log` — Structured runtime logs used by investigation tools.
