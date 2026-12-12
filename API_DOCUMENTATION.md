# API Documentation

Base URL (local dev): `http://127.0.0.1:8000/api/v1`  
Interactive Swagger docs when the backend is running: `http://127.0.0.1:8000/docs`

All endpoints except `/health`, `/auth/login`, and `/auth/register` require a bearer JWT token in the `Authorization: Bearer <token>` header.

## Health
- `GET /health` — Returns service status, active `APP_ENV`, and configured `LLM_PROVIDER`.

## Authentication (`/auth`)
- `POST /auth/login` — Body: `{ email, password }`. Returns `{ access_token, token_type, user }`.
- `POST /auth/register` — Body: `{ email, full_name, password, role_name }`. Allows self-registration for `ops_analyst`, `product_manager`, and `engineer`; rejects `admin` (`403`).
- `GET /auth/me` — Returns current user profile and effective permission list.

## Dashboard (`/dashboard`)
- `GET /dashboard/summary` — Returns open request counts, bug/feature breakdown, pending approvals, open PRD conflicts, AI token/cost/latency totals, and recent `AuditEvent` records.

## Conversations & AI Request Workspace (`/conversations`)
- `GET /conversations?skip=0&limit=30` — Lists organization-scoped conversations with linked issue keys and workflow stages.
- `POST /conversations` — Body: `{ title, initial_message?, scenario_tag?, failure_injection_mode? }`. Creates a conversation and runs the first orchestrator turn if `initial_message` is provided.
- `GET /conversations/{id}` — Returns full message history, `RequirementState`, linked `Issue`, `Classification` history, `Evidence`, `AgentExecution`, and `ToolExecution` logs.
- `POST /conversations/{id}/messages` — Body: `{ content, stakeholder_name?, failure_injection_mode? }`. Appends a user or stakeholder message and triggers the orchestrator.

## Issues, Investigations & Ownership (`/issues`)
- `GET /issues?status=&issue_type=&priority=&q=&skip=0&limit=40` — Filtered paginated issue list.
- `GET /issues/{id}` — Full issue detail including expected vs. actual behavior, hypotheses, proposed unified diffs, pytest output, tickets, approvals, follow-ups, and issue audit logs.
- `PATCH /issues/{id}/status` — Requires `issues:write`. Updates status, assignee, blockers, or dependencies.
- `POST /issues/{id}/validate` — Requires `issues:write`. Body: `{ validation_passed, note }`. Marks issue `resolved` and indexes RCA into `KnowledgeDocument` when `true`, or reopens the issue (`status="reopened"`) when `false`.
- `POST /issues/{id}/followups` — Creates a pending follow-up reminder on the issue.
- `POST /issues/{id}/reinvestigate` — Requires `investigations:run`. Re-runs `BugInvestigationAgent` in a fresh sandbox copy, with optional `failure_injection_mode`.
- `POST /issues/{id}/tickets/{ticket_id}/status` — Requires `tickets:write`. Transitions engineering ticket status (`backlog`, `ready`, `in_progress`, `blocked`, `in_review`, `done`).

## Product Requirements & Conflict Resolution (`/prds`)
- `GET /prds` — Lists PRDs with version numbers and open conflict counts.
- `GET /prds/{id}` — Full PRD fields, `PRDRevision` history, `RequirementConflict` items, and linked engineering `Ticket` records.
- `POST /prds/{id}/stakeholder-input` — Body: `{ stakeholder_name, statement }`. Detects contradictions against existing PRD decisions; raises a `RequirementConflict` instead of overwriting agreed sections.
- `POST /prds/{id}/conflicts/{conflict_id}/resolve` — Requires `conflicts:resolve` (`product_manager` or `admin`). Body: `{ resolution_choice: "keep_a" | "accept_b" | "merge", merged_statement?, resolution_note }`. Records a new `PRDRevision`.

## Human Approvals (`/approvals`)
- `GET /approvals?status=` — Lists approval gates (`code_patch`, `pr_creation`, `prd_signoff`, `conflict_resolution`, `compliance_override`, `escalation_ack`).
- `POST /approvals/{id}/decide` — Body: `{ decision: "approved" | "rejected", note }`. Enforces role permissions per approval type and blocks `prd_signoff` if open conflicts remain (`409`).

## Knowledge Base & Feedback (`/knowledge`)
- `GET /knowledge?q=&doc_type=&status=&include_outdated=true` — Metadata-filtered hybrid search across past bugs, docs, PRDs, and business rules.
- `POST /knowledge` — Requires `knowledge:write`. Creates a new knowledge document with deterministic local vector indexing.
- `POST /knowledge/feedback` — Requires `feedback:write`. Body: `{ rating: "helpful" | "incorrect" | "outdated", correction_text, knowledge_doc_id?, issue_id?, classification_id? }`. Adjusts document ranking/status.
- `GET /knowledge/feedback` — Lists recent feedback entries.

## Mandatory Scenarios & Live Evaluation (`/scenarios`)
- `GET /scenarios` — Lists the 5 assignment demonstration scenarios.
- `POST /scenarios/{scenario_id}/run` — Body: `{ mode: "first_turn" | "full" }`. Creates a conversation and executes the real agent pipeline.
- `POST /scenarios/custom-eval` — Body: `{ title, initial_prompt, followup_prompt?, stakeholder_name?, contradictory_prompt?, failure_injection_mode? }`. Executes unseen prompts live.

## Administration (`/admin`)
- `GET /admin/users`, `GET /admin/roles`, `PATCH /admin/users/{id}/role` — Requires `admin:users`.
- `GET /admin/provider`, `PUT /admin/provider` — Requires `admin:providers`. Configures runtime LLM provider/model and optional in-memory API key; never returns secret values.
- `GET /admin/audit-logs?action=&skip=0&limit=50` — Requires `admin:audit`.
- `POST /admin/evaluations/run`, `GET /admin/evaluations/latest` — Requires `admin:evals`. Runs the automated AI evaluation suite in an isolated DB.
