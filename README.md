# ResolveOps — Autonomous AI Product & Engineering Agent

An internal AI-native product and engineering operations platform built for the **Autonomous AI Product & Engineering Agent** assignment (`AI Engg Assignment - 2026-27.pdf`).

> This README is maintained incrementally alongside implementation. Architecture details live in [ARCHITECTURE.md](ARCHITECTURE.md), real engineering trade-offs in [DECISION_LOG.md](DECISION_LOG.md), and milestone records in [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md).

## Current Project Layout

- `backend/` — FastAPI backend, SQLAlchemy models, Alembic migrations, multi-agent orchestration, sandbox tools, and pytest/AI eval suites.
- `frontend/` — React + TypeScript + Vite + Tailwind CSS workbench UI.
- `sample_app/` — Target fintech collections/dialer application (`CredCollect Ops`) used as the live sandbox for bug reproduction, compliance discovery, patching, and test validation.
