# Security & Autonomy Controls

## 1. Authentication & Role-Based Access Control (RBAC)
- Passwords are hashed using PBKDF2-SHA256 (`200,000` iterations) with per-user 16-byte random salts (`backend/app/core/security.py`) and verified with `hmac.compare_digest`.
- Sessions use HS256 JWT bearer tokens (`PyJWT`) carrying `sub`, `org_id`, and `role`.
- Public self-registration (`/api/v1/auth/register`) explicitly blocks `admin` assignment (`403`).
- Role permissions enforce least privilege:
  - `ops_analyst`: submit requests, read knowledge/PRDs, submit feedback. Cannot approve code patches, resolve PRD conflicts, or run sandbox executions directly.
  - `product_manager`: author/approve PRDs, resolve requirement conflicts, create engineering tickets. Cannot approve code patches or compliance overrides.
  - `engineer`: investigate issues, run sandbox tests, approve code patches/PRs, validate/reopen issues. Cannot approve business PRDs or override compliance locks.
  - `admin`: full platform management (`*`), including AI provider config, user roles, audit logs, and compliance overrides.

## 2. Sandbox & Tool Execution Boundaries
- **Tool Policy Gateway (`backend/app/tools/policy.py`)**: Every tool invocation is checked against `TOOL_REQUIRED_PERMISSION` and logged to `tool_executions` and `audit_events`, including denied attempts.
- **Path Jailing (`repo_inspector.py`)**: All file reads and code searches resolve against `SANDBOX_SOURCE_ROOT` (`sample_app/`) and reject `..` traversal or paths escaping the root.
- **Read-Only SQLite Inspector (`db_inspector.py`)**: Rejects multi-statement queries, enforces `SELECT` / `WITH` prefix only, blocks DDL/DML/PRAGMA keywords, and opens SQLite with `mode=ro` URI mode.
- **Isolated Sandbox Runner (`sandbox_runner.py`)**: Copies `sample_app/` into a temporary `sandbox_runs/run_<id>/` folder before applying candidate diffs. Strips environment variables before launching `pytest` with a hard timeout (`SANDBOX_TEST_TIMEOUT_SECONDS=30`) so subprocesses never see server secrets.
- **Test-Tampering Prevention**: `sandbox_runner._validate_edit_path` rejects edits targeting `tests/`, `config/`, or `.db` files so an autonomous agent cannot weaken tests or bypass regulatory config.

## 3. Prompt Injection & Untrusted Data Handling
- External logs, source code, database outputs, and user inputs are scanned by `detect_prompt_injection()` (`backend/app/core/security.py`), which logs `security.prompt_injection_flagged` audit events if instruction-override or destructive patterns appear.
- Data injected into LLM prompts is enclosed inside `<untrusted_data source="...">...</untrusted_data>` delimiters with closing-tag escaping.

## 4. Secret Management & Human Approvals
- API keys live only in `.env` or server process memory (`_RUNTIME_API_KEYS`) and are never returned in API responses or stored in `ProviderConfig`.
- Sensitive state changes (code patch merge, PRD sign-off, conflict resolution, compliance policy override) pause in `approvals` (`status="pending"`) until an authorized human submits a decision.
