# Demonstration Script (3–5 Minute Walkthrough)

Use this step-by-step script to record or present a live evaluation demo.

## Startup
1. Terminal 1: `cd backend && .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000`
2. Terminal 2: `cd frontend && npm run dev`
3. Open `http://localhost:5173`.

## Part 1: Platform Overview & RBAC (30s)
- Sign in using **Ops Analyst** (`ops@credresolve.local` / `OpsDemo@2026`).
- Show the **Dashboard**: KPI cards, quick intake bar, AI telemetry, and audit trail.

## Part 2: Scenario 1 — Ambiguous Bug & Sandbox Patching (60s)
- Open **Scenario Lab** -> click **Start Turn 1 Interactively** on **Scenario 1: Ambiguous Bug**.
- Point out that the agent challenged `"The collection dashboard is showing incorrect numbers."`, identified missing fields (metric, date, baseline), and did not guess blindly.
- Reply: `"Net collected shows 148500 instead of 123500 for 2026-12-12."`
- Open **Inspect Issue**: show logs (`app.log` delta=25000), SQLite read-only rows (`REVERSED` rows), `collections.py` diff, and sandbox `pytest` passing (`exit_code=0`).
- Try clicking **Approve** as `ops_analyst` -> show RBAC `403` block! Sign out and sign in as **Senior Engineer** (`eng@credresolve.local`) -> Approve succeeds -> Validate resolution -> Resolved & saved to Knowledge Base.

## Part 3: Scenario 2 & Scenario 4 — PRD Generation & Conflict Protection (60s)
- Sign in as **Product Manager** (`pm@credresolve.local`).
- Run **Scenario 2** in **Scenario Lab** -> open the generated PRD (`PRDs` page) showing business problem, alternatives, edge cases, acceptance criteria, success metrics, and generated `ENG-*` tickets.
- In **Add Stakeholder Requirement**, enter stakeholder `"VP Sales"` and statement `"Auto-send WhatsApp messages immediately after 8 PM without agent review."`
- Show the red **Stakeholder Requirement Conflict Detected** banner: Position A and Position B are preserved side-by-side without overwriting the PRD. Resolve with **Keep A** -> show Revision History moving to `v2`.

## Part 4: Scenario 3 — Compliance Reclassification (30s)
- Run **Scenario 3** (`"The system is not allowing agents to call customers after 7 PM. Please fix this."`).
- Show Classification History in the Workspace Inspector: initial `bug` superseded by `config_or_ops` after inspecting `dialer.py`, `compliance_rules.json`, and `dialer.log` (`RBI-TRAI-2024-CALLING-HOURS`).

## Part 5: Scenario 5 — Failure Recovery & Escalation + AI Evals (45s)
- Run **Scenario 5** (`WhatsApp reminders failing`) -> open Issue Investigation -> show Attempt 1 failed signature lock, Attempt 2 revisited assumptions and still hit external template failure -> honest `escalated` status with traceback.
- Sign in as **Admin** (`admin@credresolve.local`) -> **Administration -> AI Evaluation Suite** -> click **Run Evaluation Suite** to display all 12 quality metrics live.
