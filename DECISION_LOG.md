# Engineering Decision Log

This log captures architectural choices made during implementation, alternatives considered, trade-offs accepted, and problems resolved.

## D1. FastAPI + SQLAlchemy 2.0 + Explicit Agent Orchestrator (vs. Heavy Agent Frameworks)
- **Chosen**: Custom modular agent orchestrator in plain Python with Pydantic v2 structured outputs and explicit DB-persisted workflow state.
- **Rejected**: LangChain / CrewAI / AutoGen.
- **Reasoning**: The assignment prioritizes reliability, inspectable state, failure recovery, permission-checked tool execution, and predictable behavior across restarts. A thin orchestrator over raw HTTP LLM clients (`httpx`) makes every prompt, tool call, retry, token count, and DB state transition transparent and trivial to debug or modify during live evaluation.

## D2. SQLite Default + PostgreSQL Compatibility (vs. Requiring Local Docker/Postgres)
- **Chosen**: SQLAlchemy 2.0 models and Alembic migrations targeting SQLite (`backend/data/resolveops.db`) out of the box, with `DATABASE_URL` switchable to PostgreSQL in `.env` and `docker-compose.yml`.
- **Rejected**: Hard-requiring Docker or local PostgreSQL at startup.
- **Reasoning**: Docker and `psql` are absent on the development machine. Using SQLite locally guarantees evaluators can clone and run the project immediately while preserving a clean deployment path to Postgres.
- **Trade-off**: Vector similarity uses stored JSON/float vectors and hybrid TF-IDF + cosine scoring in Python instead of native `pgvector` SQL operators when running on SQLite.

## D3. Dedicated `sample_app/` Target System Inside Repo (vs. Mocked Investigation Strings)
- **Chosen**: A working `sample_app/` Python codebase (`CredCollect Ops`) with real modules (`collections.py`, `dialer.py`, `whatsapp_notifier.py`), compliance config (`compliance_rules.json`), structured logs, an operational SQLite database, and a `pytest` suite.
- **Rejected**: Hardcoded JSON responses pretending to inspect code or run tests.
- **Reasoning**: Gives the Bug Investigation Agent real files to search, real SQL tables to query read-only, real compliance rules to uncover (Scenario 3), real calculation bugs to patch (Scenario 1), and real regression test failures to handle and escalate (Scenario 5).

## D4. PBKDF2-SHA256 Password Hashing via Python Stdlib + PyJWT (vs. passlib/bcrypt)
- **Chosen**: `hashlib.pbkdf2_hmac("sha256", ..., 200_000)` with per-user random salts and constant-time `hmac.compare_digest`, paired with `PyJWT`.
- **Rejected**: `passlib[bcrypt]`.
- **Reasoning**: `passlib` is unmaintained and frequently breaks with newer `bcrypt` wheels on Python 3.11+ / Windows. Python's stdlib PBKDF2 avoids native build issues while staying secure.

## D5. Multi-Provider LLM Abstraction with Explicit `local_adapter` Fallback
- **Chosen**: Unified `BaseLLMProvider` interface supporting OpenAI-compatible APIs, Google Gemini, Anthropic Claude, Ollama, and an explicit `local_adapter` mode.
- **Rejected**: Locking to a single vendor SDK or faking "AI calls" silently.
- **Reasoning**: Evaluators may provide their own OpenAI or Gemini key during live grading, or run offline without keys. Keeping `local_adapter` explicitly labeled in `AgentExecution` records and the Admin UI ensures total honesty about whether a live LLM or the local tool-using state engine produced a response.

## D6. Test-File & Config Write Protection Inside Sandbox Runner
- **Chosen**: `sandbox_runner._validate_edit_path` rejects any candidate agent patch touching `tests/`, `config/`, or `.db` files.
- **Rejected**: Allowing the agent arbitrary write access inside the disposable sandbox directory.
- **Reasoning**: Without a write lock on `tests/`, an LLM-proposed fix could delete or weaken assertions to make `pytest` exit 0. Locking tests and compliance config ensures sandbox passes reflect real fixes.

## D7. Deterministic BLAKE2b Embeddings & Containment-Weighted Duplicate Matching
- **Chosen**: 64-dimensional `hashlib.blake2b` vector indexing + token containment (`0.45 * containment + 0.35 * cosine + 0.20 * overlap`) in `KnowledgeAgent`.
- **Rejected**: Python built-in `hash()` (changes per process due to `PYTHONHASHSEED`) and symmetric overlap alone.
- **Reasoning**: Running the evaluation suite uncovered `0.0` duplicate accuracy when a short 6-word query was compared against a verbose issue description. Adding containment ratio fixed short-to-long duplicate matching (`1.0`).
