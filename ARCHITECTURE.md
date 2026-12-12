# System Architecture — ResolveOps

ResolveOps is an internal autonomous AI product and engineering platform built for the **Autonomous AI Product & Engineering Agent** assignment. It allows operations and business users to report bugs, operational issues, and product requests in natural language, gathers missing context dynamically, classifies and reclassifies requests as evidence arrives, investigates bugs inside an isolated sandbox, drafts and versions PRDs while protecting against conflicting stakeholder inputs, and tracks issue ownership through human approval and closure.

## 1. Assignment Requirement Matrix

| ID | PDF Requirement | Target Module(s) |
|---|---|---|
| R1 | Natural-language problem intake without rigid forms | `api/conversations`, `agents/requirement_gathering` |
| R2 | Contextual follow-up questions, no redundant questions, assumption challenging | `agents/requirement_gathering`, `RequirementState` |
| R3 | Five-way classification (`bug`, `new_feature`, `enhancement`, `config_or_ops`, `duplicate`) + explanation + reclassification | `agents/classification`, `Classification` history table |
| R4 | Bug investigation across logs, APIs, DB records, and source code | `tools/log_reader`, `tools/db_inspector`, `tools/repo_inspector`, `agents/bug_investigation` |
| R5 | Controlled sandbox patch testing + pytest validation + human PR approval | `tools/sandbox_runner`, `approvals`, `sample_app` |
| R6 | PM behavior: business problem, affected users, alternatives, edge cases, PRD, metrics, engineering tickets | `agents/product_management`, `PRD`, `Ticket` |
| R7 | PRD evolution without silent overwrites + stakeholder conflict detection | `PRDRevision`, `RequirementConflict`, `agents/product_management` |
| R8 | Post-ticket ownership: status, blockers, follow-ups, validation, reopening, audit history | `agents/ownership`, `Issue`, `AuditEvent` |
| R9 | Historical knowledge retrieval + metadata filtering + outdated/conflicting tagging + human feedback | `agents/knowledge`, `KnowledgeDocument`, `Feedback` |
| R10 | Multi-provider real LLM abstraction, tool calling, structured outputs, latency/token/cost tracking | `llm/provider`, `AgentExecution`, `ToolExecution` |
| R11 | Security: RBAC, org scoping, read-only SQL, path-jailed sandbox, prompt injection guard, human approvals | `core/security`, `tools/policy`, `AuditEvent` |
| R12 | Five mandatory scenarios + live evaluation framework (12 measurable metrics) | `scenarios/`, `evals/` |

## 2. High-Level Architecture

```mermaid
flowchart TD
    UI["React + TypeScript Frontend"] --> API["FastAPI REST API + JWT Auth + RBAC"]
    API --> ORCH["Supervisor / Agent Orchestrator"]
    ORCH --> RGA["Requirement Gathering Agent"]
    ORCH --> CLA["Classification Agent"]
    ORCH --> BIA["Bug Investigation Agent"]
    ORCH --> PMA["Product Management Agent"]
    ORCH --> KNA["Knowledge Agent"]
    ORCH --> OWA["Ownership Agent"]

    RGA & CLA & BIA & PMA --> LLM["LLM Provider Abstraction (OpenAI / Gemini / Anthropic / Ollama / Local Adapter)"]
    BIA & CLA & KNA --> POLICY["Permission-Checked Tool Gateway & Prompt Injection Guard"]

    POLICY --> REPO["Repo Inspector (Path-Jailed to sample_app)"]
    POLICY --> LOGS["Log Reader (sample_app/logs)"]
    POLICY --> SQLRO["Read-Only SQLite Inspector (SELECT only)"]
    POLICY --> SANDBOX["Isolated Temp Sandbox + Pytest Runner"]
    POLICY --> KBSEARCH["Hybrid Knowledge Retriever (TF-IDF + Vector + Metadata)"]

    ORCH & OWA & API --> DB[("Persistent DB: SQLite / PostgreSQL (SQLAlchemy + Alembic)")]
    API & POLICY & ORCH --> AUDIT[("Immutable AuditEvent Log")]
```

## 3. How Modules Communicate

1. **Request Lifecycle (`api/conversations.py` -> `agents/orchestrator.py`)**
   - Every user message is persisted immediately to `messages` inside a DB transaction before any agent runs.
   - The orchestrator loads the full conversation history, current `RequirementState`, linked `Issue`, classification history, and active `PRD` / `Investigation` from the database.
   - Based on the current workflow state and tool findings, the orchestrator routes control dynamically across the specialized agents rather than following a rigid step script.

2. **Specialized Agent Responsibilities**
   - **Requirement Gathering Agent (`agents/requirement_gathering.py`)**: Extracts structured facts (`affected_area`, `expected_behavior`, `actual_behavior`, `business_goal`, `target_users`, `urgency`, `constraints`), tracks answered vs. missing slots, challenges vague statements, and decides whether enough context exists to investigate or draft a PRD.
   - **Classification Agent (`agents/classification.py`)**: Scores the 5 categories using conversation context, knowledge base similarity (duplicate detection), and early investigation findings. Whenever later evidence contradicts the initial label (for example, discovering a compliance rule behind a "bug"), it writes a new `Classification` record rather than overwriting the old one.
   - **Bug Investigation Agent (`agents/bug_investigation.py`)**: Plans read-only investigation tool calls (`search_code`, `read_file`, `query_logs`, `query_db`, `search_knowledge`), constructs ranked root-cause hypotheses, builds a candidate patch against a temporary copy of `sample_app`, runs `pytest` in the sandbox, retries with revised assumptions if tests fail, and either creates an approval-gated patch/PR proposal or escalates with full diagnostic evidence.
   - **Product Management Agent (`agents/product_management.py`)**: Evaluates business value, explores existing code/docs for dependencies, challenges proposed solutions, drafts a versioned `PRD`, and generates engineering `Ticket` rows. Before writing a new PRD revision, it compares incoming stakeholder statements against locked/approved sections and raises a `RequirementConflict` record instead of overwriting prior decisions.
   - **Knowledge Agent (`agents/knowledge.py`)**: Indexes historical bugs, PRDs, product docs, org rules, and user feedback. Supports TF-IDF + optional vector cosine scoring with metadata filters (`doc_type`, `status`) and flags `outdated` or `conflicting` sources.
   - **Ownership Agent (`agents/ownership.py`)**: Manages issue state transitions, blockers, follow-up nudges, stakeholder approval gates, resolution validation checks, and reopening when verification fails.

3. **Security & Trust Boundaries**
   - All retrieved logs, source files, database values, and user messages are treated as untrusted data and passed through prompt-injection inspection and structural delimiters.
   - Tool execution passes through `tools/policy.py`, which checks the caller's role (`ops_analyst`, `product_manager`, `engineer`, `admin`), enforces read-only SQL parsing (`SELECT` only), jails file reads to `SANDBOX_SOURCE_ROOT`, and executes patches only inside disposable `sandbox_runs/<uuid>/` directories with subprocess timeouts.
   - Sensitive state changes (applying code fixes, approving PRDs, resolving conflicts, overriding compliance blocks) require explicit human records in `approvals`.
