# ResolveOps — Autonomous AI Product & Engineering Agent

ResolveOps is an internal engineering and product operations platform built for the **Autonomous AI Product & Engineering Agent** assignment (`AI Engg Assignment - 2026-27.pdf`).

Instead of treating natural-language requests from business or operations teams like raw chat prompts or immediate Jira tickets, ResolveOps coordinates specialized agents over persistent SQL state and a permission-checked sandbox to gather missing context, classify and reclassify requests from evidence, reproduce and patch bugs safely, write versioned PRDs without silently overwriting stakeholder decisions, and maintain issue ownership through approval and validation.

---

## Problem Being Solved

Operations and business teams commonly submit incomplete reports such as *"The collection dashboard is showing incorrect numbers"*, *"The system won't let agents call after 7 PM"*, or *"We need AI to improve agent productivity."* Manually triaging these messages creates back-and-forth interruptions for product managers and engineers. ResolveOps automates the intake, triage, investigation, PRD drafting, and follow-up loop while keeping humans in control of code merges, PRD sign-offs, conflict resolutions, and compliance exceptions.

## What the Application Actually Does

- **Context-Aware Intake (`RequirementGatheringAgent`)**: Extracts structured requirement slots across turns, challenges vague statements, tracks answered slots so questions are never repeated, and routes only when completeness crosses threshold.
- **Evidence-Driven Classification (`ClassificationAgent`)**: Categorizes requests into `bug`, `new_feature`, `enhancement`, `config_or_ops`, or `duplicate`, explains its reasoning, and stores full reclassification history when later tool evidence contradicts the initial label.
- **Sandboxed Bug Investigation (`BugInvestigationAgent`)**: Queries `sample_app/` logs, reads files through path-jailed tools, runs read-only SQLite queries, reproduces failures in an isolated copy of `sample_app/`, generates diffs, runs `pytest` inside the sandbox (blocking any edits to `tests/`), revisits hypotheses if tests fail, and escalates with tracebacks if tests still do not pass.
- **Product Management & Conflict Protection (`ProductManagementAgent`)**: Inspects existing capabilities in the Knowledge Base and repository, generates structured PRDs with alternatives, edge cases, acceptance criteria, metrics, and engineering tickets, and detects contradictory stakeholder statements—preserving both sides in `requirement_conflicts` rather than silently overwriting approved specs.
- **Ownership & Continuous Learning (`OwnershipAgent`, `KnowledgeAgent`)**: Tracks issue statuses, blockers, follow-ups, pending approvals, resolution validation, issue reopening, hybrid search with metadata filters (`verified`, `outdated`, `conflicting`), duplicate detection, and human feedback scoring.

## Architecture Overview

Detailed module communication and diagram live in [ARCHITECTURE.md](ARCHITECTURE.md). Engineering trade-offs are recorded in [DECISION_LOG.md](DECISION_LOG.md), problem-solution rationale in [PROBLEMS_SOLUTIONS_AND_WHY.md](PROBLEMS_SOLUTIONS_AND_WHY.md), and milestone progress in [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md).

```text
React + Vite UI  --->  FastAPI + JWT Auth + RBAC  --->  AgentOrchestrator
                                                              |
      +--------------------+--------------------+-------------+-------------+
      |                    |                    |                           |
Req Gathering      Classification       Bug Investigation         Product Mgmt / Ownership
                                                |
                              Permission-Checked Tool Gateway
                        (Path-Jailed Repo | Read-Only SQL | Logs | Disposable Pytest Sandbox)
```

## Technology Stack

- **Backend**: Python 3.11, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, PyJWT, `httpx`, `pytest`.
- **LLM Layer**: Configurable `LLMRouter` (`local_adapter`, `openai`, `gemini`, `anthropic`, `ollama`) with Pydantic structured-output validation, retries, and token/cost/latency tracking.
- **Database**: SQLite default (`backend/data/resolveops.db`, WAL + foreign keys) for zero-config execution; PostgreSQL + `pgvector` ready via `DATABASE_URL` and `docker-compose.yml`.
- **Frontend**: React 19, TypeScript, Vite, Tailwind CSS v4, Lucide icons, Vitest + Testing Library.
- **Sample Target System**: `sample_app/` (`CredCollect Ops`) — Python services, `compliance_rules.json`, operational SQLite database, runtime logs, and pytest suite.

## Project Directory Structure

```text
credResolve/
├── backend/
│   ├── alembic/                  # Database migrations
│   ├── app/
│   │   ├── agents/               # Requirement, Classification, Bug, PM, Knowledge, Ownership, Orchestrator
│   │   ├── api/                  # FastAPI routers (auth, dashboard, conversations, issues, prds, approvals, knowledge, scenarios, admin)
│   │   ├── core/                 # Settings, DB engine, PBKDF2/JWT auth, RBAC, prompt-injection guard
│   │   ├── evals/                # 12-metric AI evaluation harness
│   │   ├── llm/                  # Multi-provider LLM router and schema validation
│   │   ├── models/               # 22 SQLAlchemy ORM tables
│   │   └── tools/                # Policy gateway, repo/log/SQL inspectors, disposable sandbox runner
│   ├── tests/                    # 22 unit, security, agent, API integration, and eval tests
│   └── Dockerfile
├── frontend/
│   ├── src/
│   │   ├── components/           # Layout shell, status badges
│   │   ├── context/              # AuthContext + RBAC helper
│   │   ├── pages/                # Dashboard, Workspace, Investigation, PRDs, Workflows, Knowledge, Scenario Lab, Admin
│   │   └── types/                # TypeScript API contracts
│   └── Dockerfile
├── sample_app/                   # Target CredCollect Ops codebase, logs, DB seeder, and tests
├── docker-compose.yml
├── .env.example
└── *.md                          # Architecture, API, Schema, Setup, Testing, Security, Limitations, Audit docs
```

## Database Design Overview

Workflow state is persisted across 22 tables (`organizations`, `roles`, `users`, `conversations`, `messages`, `requirements`, `issues`, `classifications`, `investigations`, `evidence`, `prds`, `prd_revisions`, `requirement_conflicts`, `tickets`, `approvals`, `agent_executions`, `tool_executions`, `knowledge_documents`, `feedback`, `audit_events`, `provider_configs`, `follow_ups`). Full table descriptions are in [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md).

## Installation, Configuration & Running Locally

Full step-by-step instructions are in [SETUP.md](SETUP.md). Quick start:

```powershell
# 1. Configure environment (defaults to Gemini 2.5 Flash; add GEMINI_API_KEY in .env)
copy .env.example .env

# 2. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\python.exe ..\sample_app\db\init_sample_db.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000

# 3. Frontend (in a second terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`. Seeded RBAC demo accounts (`OpsDemo@2026`, `PmDemo@2026`, `EngDemo@2026`, `AdminDemo@2026`) can be selected directly from the Sign In page.

## Testing & AI Evaluation

Detailed commands and observed outputs are in [TESTING.md](TESTING.md):
- **Backend suite**: `cd backend && .\.venv\Scripts\python.exe -m pytest -v` (`22 passed`)
- **Sample app baseline**: `backend\.venv\Scripts\python.exe -m pytest sample_app\tests -v` (`7 passed, 2 intentional failures` reproducing BUG-101 and BUG-204)
- **Frontend suite & build**: `cd frontend && npm test && npm run build` (`2 passed`, clean production bundle)
- **AI eval suite**: Trigger in **Administration -> AI Evaluation Suite** or via Python (`classification_correctness: 1.0`, `hallucination_rate: 0.0`, `escalation_correctness: 1.0`, `duplicate_detection_accuracy: 1.0`).

## Mandatory Demonstration Scenarios

All 5 assignment scenarios run end-to-end in the **Scenario Lab** (`/scenarios`) without hardcoded outputs:
1. **Ambiguous Bug**: `"The collection dashboard is showing incorrect numbers."` -> asks targeted follow-up, inspects `app.log` + SQLite + `collections.py`, patches `REVERSED` aggregation bug in sandbox, passes `pytest`, requests Engineer PR approval.
2. **Ambiguous Requirement**: `"We need AI to improve agent productivity."` -> challenges vague goal, gathers workflow/KPI context, generates structured PRD v1 + engineering tickets.
3. **Incorrect Initial Classification**: `"The system is not allowing agents to call customers after 7 PM. Please fix this."` -> inspects `dialer.py`, `compliance_rules.json`, and `dialer.log`, uncovers `RBI-TRAI-2024-CALLING-HOURS`, reclassifies from `bug` to `config_or_ops`, refuses unauthorized bypass.
4. **Conflicting Information**: Conflicting stakeholder input (`"Auto-send WhatsApp messages immediately after 8 PM without agent review."`) is preserved side-by-side in `requirement_conflicts`, blocks PRD sign-off (`409`), and creates PRD v2 only after explicit resolution.
5. **Failed Autonomous Resolution**: WhatsApp delivery investigation hits conflicting compliance signature lock (`test_legacy_caller_signature_preserves_default_v1`) and external gateway rejection, revisits hypothesis on Attempt 2, avoids claiming success, and escalates with tracebacks.

## Frontend Views

The UI includes 8 operational pages: **Dashboard**, **AI Request Workspace** (chat + live requirement/classification/tool inspector), **Issue Investigation** (diff + pytest output + approval/validate/reopen controls), **Product Requirements** (PRD sections + conflict resolution + revisions), **Workflow Management**, **Knowledge Base**, **Scenario Lab**, and **Administration** (RBAC, AI provider config, eval runner, audit logs). Walk-through steps for recording a demo video are in [DEMO_SCRIPT.md](DEMO_SCRIPT.md).

## Deployment

See `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile`, and [SETUP.md](SETUP.md) for containerized PostgreSQL + pgvector + FastAPI + Nginx deployment.

## Current Limitations & Future Improvements

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for current limitations (offline `local_adapter` vs. cloud key requirement, SQLite vector scoring vs. native `pgvector`, draft PR metadata vs. remote GitHub API push, synchronous request turns) and [AUDIT_COMPLIANCE.md](AUDIT_COMPLIANCE.md) for the full requirement-by-requirement compliance matrix. Future improvements include Celery/ARQ async job workers for long investigations, native `pgvector` HNSW indexes in Postgres, and GitHub App integration for opening real repository pull requests after approval.
