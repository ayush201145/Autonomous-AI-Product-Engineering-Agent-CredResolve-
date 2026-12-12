# Testing & AI Evaluation

## 1. Automated Test Suites

### Backend Suite (22 tests)
Run from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
Coverage across 5 test files:
- `tests/test_db_and_auth.py` — Seeding, PBKDF2-SHA256 hashing, JWT login/register/me, RBAC matrix, prompt-injection detection & data wrapping.
- `tests/test_llm_provider.py` — Explicit `local_adapter` identity, honest missing-credential failure, mocked HTTP transport tests for OpenAI & Gemini tool calling + structured JSON validation.
- `tests/test_sandbox_tools.py` — Path-traversal blocking, read-only SQLite mutation rejection, log filtering, test-file tampering protection inside `sandbox_runner`, real `collections.py` sandbox patch validation, and tool RBAC denial.
- `tests/test_agents_and_scenarios.py` — End-to-end agent behavior across Scenarios 1–5, duplicate detection, and issue reopening.
- `tests/test_api_integration_and_evals.py` — HTTP API lifecycle, approval RBAC enforcement, open-conflict sign-off blocking (`409`), failure injection escalation, knowledge feedback, and the AI evaluation endpoint.

### Sample App Baseline Suite (`sample_app/tests/`)
Run from repo root:
```powershell
backend\.venv\Scripts\python.exe -m pytest sample_app\tests -v
```
Expected baseline: **7 passed, 2 intentional failures** (`test_dashboard_summary_excludes_reversed_payments` reproduces BUG-101 for Scenario 1; `test_dispatch_requires_approved_gateway_template_and_dedup` reproduces BUG-204 for Scenario 5).

### Frontend Suite (Vitest + TypeScript Build)
Run from `frontend/`:
```powershell
npm test
npm run build
```

## 2. AI Quality Evaluation Framework (`backend/app/evals/evaluator.py`)

Triggerable via UI (**Administration -> AI Evaluation Suite**), API (`POST /api/v1/admin/evaluations/run`), or CLI:
```powershell
cd backend
.\.venv\Scripts\python.exe -c "import json; from app.evals.evaluator import run_ai_evaluation_suite; print(json.dumps(run_ai_evaluation_suite(), indent=2))"
```

Observed run results (`local_adapter`, isolated in-memory SQLite DB):
- `classification_correctness`: `1.0` (4/4)
- `question_relevance`: `1.0`
- `requirement_completeness_avg`: `0.87`
- `duplicate_detection_accuracy`: `1.0`
- `evidence_quality_avg`: `1.0`
- `root_cause_analysis_quality`: `1.0`
- `prd_completeness`: `1.0`
- `tool_execution_correctness`: `1.0`
- `hallucination_rate`: `0.0` (0 ungrounded citations)
- `escalation_correctness`: `1.0`
- `conflict_preservation_pass`: `true`
- `workflow_completion_rate`: `1.0`
- `avg_agent_latency_ms`: `247`
- `total_estimated_cost_usd`: `0.0`
- `total_suite_duration_ms`: `3873`

> Note: Cloud providers (`openai`, `gemini`, `anthropic`) were verified via `httpx.MockTransport` HTTP contract tests rather than live external billing calls because no cloud API keys were provided in the workspace environment.
