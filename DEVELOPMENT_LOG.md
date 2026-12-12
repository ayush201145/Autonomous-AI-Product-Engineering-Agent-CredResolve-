# Development Log

Real implementation log recording milestones, verification checks, and issues encountered during development.

## Day 1 — Workspace Inspection & Architecture Planning

- **Environment Check**: Verified Python 3.11.9, Node v22.14.0, npm 10.9.2, Git 2.53.0, GitHub CLI (`ayush201145`), and SQLite3. Docker and local PostgreSQL are not installed on the host machine, so SQLite is configured as the zero-setup default database while keeping SQLAlchemy 2.0 compatible with PostgreSQL (`DATABASE_URL`) and providing Dockerfiles for containerized deployment.
- **LLM Credentials Check**: No external LLM API keys are currently set in environment variables. Designed the LLM provider layer (`backend/app/llm/`) to support real API calls (`openai`, `gemini`, `anthropic`, `ollama`) via configurable `.env` or Admin settings, alongside a transparent `local_adapter` fallback so end-to-end tool calling and testing run reliably offline without fabricating cloud API results.
- **Branch Setup**: Renamed the initial unborn branch from `master` to `main` before the first commit.
- **Milestone 1 (`aa9f793`)**: Initialized repository structure, `.gitignore`, `.env.example`, Python `.venv` (`backend/`), React+Vite+TS+Tailwind (`frontend/`), and initial architecture/decision docs. Verified `npm run build` passes.
- **Milestone 2 (Sample Target App)**: Built `sample_app/` (`CredCollect Ops`) with real Python services (`collections.py`, `dialer.py`, `whatsapp_notifier.py`, `report_exporter.py`), `compliance_rules.json`, structured logs, SQLite operational seed (`init_sample_db.py`), and `pytest` baseline (7 passed, 2 intentional reproducible failures for bug investigation and failure-recovery testing).
- **Next**: Build backend configuration, full SQLAlchemy 2.0 database models, Alembic migrations, authentication, and RBAC.
