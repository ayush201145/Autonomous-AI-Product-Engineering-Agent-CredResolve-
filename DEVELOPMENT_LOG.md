# Development Log

Real implementation log recording milestones, verification checks, and issues encountered during development.

## Day 1 — Workspace Inspection & Architecture Planning

- **Environment Check**: Verified Python 3.11.9, Node v22.14.0, npm 10.9.2, Git 2.53.0, GitHub CLI (`ayush201145`), and SQLite3. Docker and local PostgreSQL are not installed on the host machine, so SQLite is configured as the zero-setup default database while keeping SQLAlchemy 2.0 compatible with PostgreSQL (`DATABASE_URL`) and providing Dockerfiles for containerized deployment.
- **LLM Credentials Check**: No external LLM API keys are currently set in environment variables. Designed the LLM provider layer (`backend/app/llm/`) to support real API calls (`openai`, `gemini`, `anthropic`, `ollama`) via configurable `.env` or Admin settings, alongside a transparent `local_adapter` fallback so end-to-end tool calling and testing run reliably offline without fabricating cloud API results.
- **Branch Setup**: Renamed the initial unborn branch from `master` to `main` before the first commit.
- **Next**: Complete Python `.venv` setup, scaffold Vite + React + Tailwind frontend, and build the target `sample_app/` sandbox so real bug investigation and compliance discovery can run against actual code, logs, and SQLite data.
