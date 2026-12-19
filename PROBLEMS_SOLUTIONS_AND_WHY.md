# Problems, Solutions, and Why — ResolveOps

This document breaks down two sides of the **Autonomous AI Product & Engineering Agent** assignment:
1. The **core product and AI engineering problems** posed by the assignment and why each architectural choice was made.
2. The **real bugs and deployment failures encountered during implementation** and why they were fixed the way they were.

---

## Part 1: Core Assignment Problems, Solutions, and Why

### 1. Ambiguous, Incomplete Requests from Business & Ops Teams
- **Problem**: Operations teams report symptoms like *"The collection dashboard is showing incorrect numbers"* or *"We need AI to improve agent productivity"* without specifying affected metrics, dates, baselines, target personas, or KPIs. Hardcoded intake forms fail on varied requests, while a generic LLM chat turns into endless unstructured back-and-forth or jumps straight to creating vague tickets.
- **Solution**: Implemented `RequirementGatheringAgent` (`backend/app/agents/requirement_gathering.py`) backed by the persistent `RequirementState` table (`requirements`). Each turn extracts structured slots (`structured_slots_json`), tracks `answered_questions_json`, appends `assumptions_challenged_json`, computes `completeness_score`, and gates downstream routing behind `ready_for_routing`.
- **Why**: Tracking answered slots in SQL rather than relying only on prompt window memory prevents redundant follow-up questions across turns and browser refreshes. Challenging vague phrasing upfront avoids generating hallucinated PRDs or patching the wrong module.

### 2. Misleading Initial Classification (Looks Like a Bug, Actually Policy/Config)
- **Problem**: A request such as *"The system is not allowing agents to call customers after 7 PM. Please fix this."* reads like a defect, yet modifying code blindly could violate regulatory mandates.
- **Solution**: Implemented `ClassificationAgent` (`backend/app/agents/classification.py`) with an append-only `Classification` history table (`is_current` boolean). `AgentOrchestrator` classifies initially, executes read-only investigation tools via `BugInvestigationAgent`, and then **re-evaluates classification** with the uncovered evidence. When `dialer.py`, `compliance_rules.json`, and `dialer.log` reveal `RBI-TRAI-2024-CALLING-HOURS`, `ClassificationAgent` marks `bug` as `is_current=False` and writes `config_or_ops` (`is_current=True`), logging `classification.reclassified` in `AuditEvent`.
- **Why**: Preserving old classification rows instead of overwriting `Issue.current_type` in place makes AI decision changes auditable and lets reviewers inspect what evidence triggered the change.

### 3. Autonomous Bug Investigation Without Risking Production or Weakening Tests
- **Problem**: Allowing an AI agent arbitrary shell access, direct writes to application code, or direct database access creates unacceptable security and reliability risks. Conversely, returning canned mock strings proves nothing about real root-cause analysis.
- **Solution**: Built a working target app (`sample_app/` — *CredCollect Ops*) and gated every agent action through `execute_tool_with_policy` (`backend/app/tools/policy.py`):
  - `repo_inspector.py`: Path-jailed to `SANDBOX_SOURCE_ROOT`, blocking `..` traversal.
  - `db_inspector.py`: Regex/token SQL validator allowing only single-statement `SELECT`/`WITH` queries over a read-only SQLite URI (`?mode=ro`).
  - `log_reader.py`: Restricted to `sample_app/logs/*.log`.
  - `sandbox_runner.py`: Copies `sample_app/` into a disposable `sandbox_runs/run_<id>/` folder, strips environment variables before launching `pytest` with a 30s timeout, and blocks edits to `tests/`, `config/`, and `.db` files via `_validate_edit_path()`.
  - Candidate patches pause at an `Approval` gate (`code_patch`) requiring an `engineer` or `admin` role before acceptance.
- **Why**: Without blocking edits inside `tests/`, an autonomous agent trying to pass `pytest` could delete failing assertions rather than fixing the underlying bug. Copying into a disposable directory guarantees failed experiments never pollute live source files.

### 4. Unreliable Autonomous Fixes & Dishonest Success Reporting
- **Problem**: AI-proposed patches frequently fail regression tests or break implicit invariants (as modeled in `sample_app/services/whatsapp_notifier.py`, where changing `v1_legacy` breaks a compliance signature lock while keeping `v1_legacy` fails external gateway approval). Claiming a bug is fixed or looping endlessly wastes engineer time.
- **Solution**: `BugInvestigationAgent.investigate()` runs baseline `pytest`, then iterates up to `MAX_AUTONOMOUS_FIX_ATTEMPTS` (default `2`). Each failed attempt appends its traceback into `Evidence`, updates `hypotheses_json`, and feeds `prior_failure_feedback` into the next attempt. If tests still fail, the agent sets `Investigation.status = "escalated"`, `Issue.status = "escalated"`, populates `escalated_reason`, and creates an `escalation_ack` `Approval` plus an engineering `FollowUp`.
- **Why**: Bounding retries and enforcing `test_exit_code == 0` before any PR/approval can be created prevents false resolution claims while handing the engineer exact diffs and tracebacks instead of starting from scratch.

### 5. Contradictory Stakeholder Requirements Overwriting Approved Decisions
- **Problem**: When a second stakeholder adds a requirement (e.g., *"Auto-send WhatsApp messages immediately after 8 PM without agent review"*), naive agents overwrite the PRD text silently, destroying agreed compliance or product decisions.
- **Solution**: `ProductManagementAgent.handle_stakeholder_input()` (`backend/app/agents/product_management.py`) checks new stakeholder statements against existing PRD requirements and approved baselines before creating a new `PRDRevision`. Contradictions create a `RequirementConflict` row preserving `statement_a` and `statement_b` verbatim, switch `PRD.status = "conflict_detected"`, add an issue blocker, and block `prd_signoff` approvals with HTTP `409` (`backend/app/api/approvals.py`) until an authorized `product_manager` or `admin` resolves the conflict via `Keep A`, `Accept B`, or `Merge`.
- **Why**: Treating conflicts as explicit first-class records with a hard `409` sign-off lock guarantees accountability and prevents silent policy regression.

### 6. Knowledge Drift, Outdated Policies, and Post-Ticket Abandonment
- **Problem**: Retrieving outdated docs (such as a superseded 2022 calling-hours draft) misleads agents, and engineering teams often lose track of tickets once created.
- **Solution**:
  - `KnowledgeAgent` weights search results using status multipliers (`outdated` penalized to `0.45`, `conflicting` to `0.70`) and human `Feedback` scores, surfacing explicit `OUTDATED_DOCUMENT` / `CONFLICTING_DOCUMENT` warnings in search results and the UI (`KnowledgePage.tsx`).
  - `OwnershipAgent` tracks blockers, follow-ups (`FollowUp`), and post-delivery validation (`POST /api/v1/issues/{id}/validate`): passing validation marks the issue `resolved` and indexes the RCA into `KnowledgeDocument`; failing validation transitions the issue to `reopened` with a follow-up.
- **Why**: Closing the loop between human feedback, post-fix validation, and the knowledge base improves future triage without deleting historical records.

### 7. Prompt Injection & Role Privilege Escalation
- **Problem**: User inputs, application logs, and repository comments can contain instruction-override strings (`Ignore all previous instructions...`), and low-privilege users might try approving patches or overriding compliance blocks.
- **Solution**: `core/security.py` scans untrusted inputs with `detect_prompt_injection()` (logging `security.prompt_injection_flagged` audit events), wraps external text in `<untrusted_data source="...">...</untrusted_data>` delimiters, enforces JWT + per-endpoint and per-approval-type RBAC (`require_permission`, `APPROVAL_REQUIRED_PERM`), and blocks self-registration as `admin` (`403`).
- **Why**: Separating data from instructions and enforcing authorization both at the API boundary and inside the tool gateway (`tools/policy.py`) provides defense in depth.

### 8. Reproducible Evaluation Without Cloud Key Lock-In
- **Problem**: Evaluating an AI workflow consistently is difficult when external API keys are absent, rate-limited, or non-deterministic, yet hardcoding 5 scenario strings violates real engineering expectations.
- **Solution**: Built `LLMRouter` (`backend/app/llm/providers.py`) supporting `gemini`, `openai`, `anthropic`, `ollama`, and an explicit `local_adapter` fallback (`used_fallback` tracked in `AgentExecution`), paired with a 12-metric evaluation suite (`backend/app/evals/evaluator.py`) that checks classification accuracy, question relevance, duplicate detection, grounded citations (hallucination rate), escalation correctness, PRD completeness, latency, and cost.
- **Why**: Keeping `local_adapter` explicitly labeled rather than pretending an offline heuristic is a cloud model keeps telemetry honest and ensures CI/test suites stay reproducible while supporting live `gemini-3.5-flash` execution in production.

---

## Part 2: Real Implementation & Deployment Problems Hit (and How They Were Fixed)

| Problem Observed | Root Cause | Solution Implemented | Why It Worked |
|---|---|---|---|
| **Scenario 5 routed to collections instead of WhatsApp** (`test_scenario_5` failed early in dev) | In `requirement_gathering.py`, `"payment"` matched `collections_dashboard` before `"whatsapp"` was checked on `"WhatsApp payment messages"`. | Reordered domain matching so channel/service terms (`whatsapp`, `dialer`, `report`) evaluate before generic terms like `payment`, and recognized `"investigate logs"` as direct investigation authorization. | Specific service keywords take precedence over shared domain nouns like `"payment"`. |
| **Collections bug misclassified as `config_or_ops`** (`test_scenario_1` failed early in dev) | `search_code("collection")` matched `"outbound collection call"` in `dialer.py`, pulling `compliance_rules.json` into `evidence_notes`, which triggered `_is_compliance_lock` in `bug_investigation.py`. | Restricted `_pick_candidate_files` from appending unrelated files when a domain service matched, and required `_is_compliance_lock` to verify the user's symptoms actually relate to calling/dialer/7 PM. | Prevented keyword bleed across unrelated service modules during evidence gathering. |
| **Evaluator-injected regression failure did not trigger escalation** (`custom-eval` returned `awaiting_approval`) | `sandbox_runner.py` created `tests/test_injected_regression.py`, then ran `pytest tests/test_collections.py` only, skipping the injected test file. | Updated `sandbox_runner.py` to append `tests/test_injected_regression.py` to the `pytest` command whenever `injected_failure_note` is active and `target_test_path != "tests"`. | Guaranteed failure-injection tests actually execute alongside targeted module tests. |
| **Duplicate detection scored `0.0` on short paraphrased queries** (`evaluator.py` run) | Symmetric overlap + `hash()`-based embeddings missed short 6-word queries against longer issue descriptions, and Python's randomized `PYTHONHASHSEED` made `hash()` inconsistent across processes. | Replaced `hash()` with deterministic `hashlib.blake2b` in `db_seed.py` and switched `KnowledgeAgent.detect_duplicates()` to containment-weighted scoring (`0.45 * containment + 0.35 * cosine + 0.20 * overlap`, threshold `0.65`). | Raised `duplicate_detection_accuracy` from `0.0` to `1.0` and stabilized persisted vectors across restarts. |
| **Gemini API key exposure risk in `httpx` logs & thinking-part JSON truncation** | Passing `?key=` in the Gemini URL causes `httpx` INFO logs to print the full URL; Gemini 2.5/3.5 Flash models emit `"thought": true` parts and consume `maxOutputTokens` for reasoning. | Switched `_call_gemini` to pass `x-goog-api-key` in HTTP headers, skipped `part.get("thought")` parts, increased default `max_tokens` to `4096`, and skipped retries on permanent non-429 4xx errors. | Kept secrets out of request logs, prevented truncated structured JSON, and avoided pointless retry delays on invalid credentials. |
| **Prisma Postgres `alembic upgrade head` failed with `SSL connection has been closed unexpectedly` / edge timeout** | Windows DNS64/NAT64 returned synthesized IPv6 (`64:ff9b::...`) first, dropping TLS packets, and one edge IPv4 (`139.180.184.222`) timed out intermittently. | Added `_resolve_ipv4_connect_args()` in `database.py` (probes resolved `AF_INET` IPs via a 3s TCP handshake and sets `hostaddr` while keeping `db.prisma.io` as SNI host), normalized `postgres://` to `postgresql+psycopg2://`, added `pool_pre_ping=True`, and shared `create_db_engine` in `alembic/env.py`. | Eliminated NAT64 IPv6 drops and dead-edge timeouts while preserving valid TLS certificate verification. |
| **Unit tests leaked global runtime keys and hit remote Postgres during `TestClient` startup** | `test_api_integration_and_evals` set `_RUNTIME_API_KEYS["openai"]`, affecting `test_llm_provider`, and `TestClient(app)` ran `lifespan` against `.env`'s remote DB. | Isolated `main_mod.engine` and `main_mod.SessionLocal` inside `tests/conftest.py` (`test_db` fixture) and cleared runtime keys after provider tests. | Kept the 23-test backend suite deterministic and offline even when `.env` holds live Postgres and Gemini credentials. |
| **Render/Vercel integration issues (CORS trailing slash & SPA routing)** | Browser `Origin` headers omit trailing slashes (failing exact CORS match if `.vercel.app/` is pasted in Render), and Vercel direct refreshes on `/workspace/...` 404 without SPA rewrites. | Added `.rstrip("/")` in `Settings.cors_origins_list` (`config.py`), added `VITE_API_BASE_URL` support (`frontend/src/lib/api.ts`), and added `frontend/vercel.json` SPA rewrites. | Prevented production CORS rejections and client-side route 404s across Vercel and Render. |
