from __future__ import annotations

import time
from typing import Any, Callable

from sqlalchemy.orm import Session

from app.core.security import ROLE_PERMISSIONS, has_permission
from app.models.entities import ToolExecution
from app.services.audit import record_audit_event

TOOL_REQUIRED_PERMISSION: dict[str, str] = {
    "search_code": "requests:read",
    "read_repo_file": "requests:read",
    "list_repo_files": "requests:read",
    "query_logs": "requests:read",
    "query_readonly_db": "requests:read",
    "search_knowledge": "knowledge:read",
    "run_sandbox_tests": "sandbox:execute",
    "propose_sandbox_patch": "sandbox:execute",
    "apply_approved_patch": "patches:approve",
}


class ToolPermissionError(PermissionError):
    """Raised when a caller or agent attempts a tool outside its allowed permissions."""


def execute_tool_with_policy(
    db: Session,
    *,
    org_id: int,
    actor_user_id: int | None,
    caller_role: str,
    tool_name: str,
    arguments: dict[str, Any],
    handler: Callable[[], dict[str, Any]],
    agent_execution_id: int | None = None,
    issue_id: int | None = None,
    allow_system_investigation: bool = False,
) -> dict[str, Any]:
    """Enforce RBAC + tool policy and persist every attempt to ToolExecution and AuditEvent."""
    required_perm = TOOL_REQUIRED_PERMISSION.get(tool_name, "admin:tools")
    role_perms = ROLE_PERMISSIONS.get(caller_role, [])

    # Read-only investigation tools invoked by autonomous background triage are permitted
    # for authenticated request workflows unless the tool mutates or runs sandbox writes.
    readonly_triage_tools = {"search_code", "read_repo_file", "list_repo_files", "query_logs", "query_readonly_db", "search_knowledge"}
    granted = has_permission(role_perms, required_perm) or (
        allow_system_investigation and tool_name in (readonly_triage_tools | {"run_sandbox_tests", "propose_sandbox_patch"})
    )

    t0 = time.perf_counter()
    if not granted:
        err = f"Permission denied: role '{caller_role}' cannot execute '{tool_name}' (needs '{required_perm}')"
        db.add(
            ToolExecution(
                agent_execution_id=agent_execution_id,
                issue_id=issue_id,
                tool_name=tool_name,
                caller_role=caller_role,
                permission_granted=False,
                arguments_json=arguments,
                result_summary="DENIED",
                duration_ms=0,
                error_message=err,
            )
        )
        record_audit_event(
            db,
            org_id=org_id,
            actor_user_id=actor_user_id,
            actor_role=caller_role,
            action="tool.denied",
            entity_type="tool",
            entity_id=tool_name,
            details={"arguments": arguments, "reason": err},
        )
        db.flush()
        raise ToolPermissionError(err)

    try:
        result = handler()
        elapsed = max(1, int((time.perf_counter() - t0) * 1000))
        summary = str(result.get("summary") or list(result.keys()))[:400]
        db.add(
            ToolExecution(
                agent_execution_id=agent_execution_id,
                issue_id=issue_id,
                tool_name=tool_name,
                caller_role=caller_role,
                permission_granted=True,
                arguments_json=arguments,
                result_summary=summary,
                duration_ms=elapsed,
            )
        )
        db.flush()
        return result
    except Exception as exc:
        elapsed = max(1, int((time.perf_counter() - t0) * 1000))
        db.add(
            ToolExecution(
                agent_execution_id=agent_execution_id,
                issue_id=issue_id,
                tool_name=tool_name,
                caller_role=caller_role,
                permission_granted=True,
                arguments_json=arguments,
                result_summary="ERROR",
                duration_ms=elapsed,
                error_message=str(exc),
            )
        )
        db.flush()
        raise
