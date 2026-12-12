# Assignment Requirement Audit Compliance Table

Honest verification against every requirement in `AI Engg Assignment - 2026-27.pdf`.

| Requirement | Implementation | Test Evidence | Status |
|---|---|---|---|
| Natural-language intake without rigid forms | `api/conversations.py`, `WorkspacePage.tsx`, `DashboardPage.tsx` | `test_api_integration_and_evals.py` | Complete |
| Intelligent requirement gathering (context, non-redundant Qs, challenge assumptions, completeness gate) | `agents/requirement_gathering.py`, `RequirementState` table | `test_agents_and_scenarios.py` | Complete |
| 5-way classification + rationale + reclassification history | `agents/classification.py`, `Classification` table | `test_scenario_3_incorrect_initial_classification_reclassifies_compliance` | Complete |
| Autonomous bug investigation across logs, SQLite DB, source code, and tests | `agents/bug_investigation.py`, `tools/{log_reader,db_inspector,repo_inspector}.py`, `sample_app/` | `test_sandbox_tools.py`, `test_agents_and_scenarios.py` | Complete |
| Controlled sandbox patching + test validation + no test tampering | `tools/sandbox_runner.py` (disposable copy, stripped env, timeout, `tests/` write-block) | `test_sandbox_prevent_test_tampering_and_validates_collections_fix` | Complete |
| Pull request creation for human review | `Investigation.pr_reference`, unified diff + `code_patch` `Approval` gate | `test_full_api_bug_lifecycle_and_rbac_approvals` | Partially complete (local draft PR & diff stored; live GitHub push intentionally gated) |
| Autonomous PM behavior + structured PRD + engineering tickets | `agents/product_management.py`, `PRD`, `Ticket`, `PRDsPage.tsx` | `test_scenario_2_and_4_ambiguous_requirement_prd_and_conflict` | Complete |
| PRD evolution + stakeholder conflict preservation without silent overwrites | `PRDRevision`, `RequirementConflict`, `conflicts:resolve` gate, `409` sign-off block | `test_prd_conflict_blocks_approval_until_resolved` | Complete |
| Post-ticket ownership, blockers, follow-ups, validation, and reopening | `agents/ownership.py`, `FollowUp`, `api/issues.py`, `WorkflowsPage.tsx` | `test_ownership_reopening_and_knowledge_feedback` | Complete |
| Knowledge retrieval, metadata filtering, outdated/conflicting tags, human feedback | `agents/knowledge.py`, `KnowledgeDocument`, `Feedback`, `KnowledgePage.tsx` | `test_scenarios_3_5_custom_failure_injection_and_knowledge` | Complete |
| Real LLM provider abstraction, tool calling, structured JSON, token/cost/latency tracking | `llm/providers.py` (`openai`, `gemini`, `anthropic`, `ollama`, `local_adapter`) | `test_llm_provider.py` (mock HTTP transport for OpenAI/Gemini; live keys unconfigured locally) | Partially complete (all HTTP adapters tested via mocks; live cloud billing untested without keys) |
| Security: JWT auth, RBAC, read-only SQL, path jailing, prompt-injection detection, audit log | `core/security.py`, `tools/policy.py`, `AuditEvent`, `AdminPage.tsx` | `test_db_and_auth.py`, `test_sandbox_tools.py`, `test_api_integration_and_evals.py` | Complete |
| All 5 mandatory demonstration scenarios + dedicated demo environment | `api/scenarios.py`, `ScenarioLabPage.tsx`, `sample_app/` | `test_agents_and_scenarios.py`, `test_api_integration_and_evals.py` | Complete |
| AI evaluation framework with measurable metrics | `evals/evaluator.py`, `POST /admin/evaluations/run` | Live eval run (15 metrics measured) + `test_api_integration_and_evals.py` | Complete |
| Deployable Docker setup + full documentation | `Dockerfile`, `docker-compose.yml`, `README.md`, `SETUP.md`, `DECISION_LOG.md`, etc. | Local `uvicorn` + `vite build` verified; Docker untested locally (Docker absent) | Partially complete |
| Demonstration video | Scripted step-by-step guide in `DEMO_SCRIPT.md` | `DEMO_SCRIPT.md` | Not implemented (script provided for recording) |
