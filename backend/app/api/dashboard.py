from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user
from app.models.entities import (
    AgentExecution,
    Approval,
    AuditEvent,
    Conversation,
    Issue,
    PRD,
    RequirementConflict,
    User,
)

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary")
def get_dashboard_summary(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    org_id = current_user.org_id
    issues = db.query(Issue).filter(Issue.org_id == org_id).all()

    open_statuses = {"intake", "gathering_context", "investigating", "awaiting_approval", "in_progress", "validating", "reopened", "escalated"}
    open_requests = sum(1 for i in issues if i.status in open_statuses)
    bugs_count = sum(1 for i in issues if i.current_type == "bug")
    features_count = sum(1 for i in issues if i.current_type in {"new_feature", "enhancement"})
    investigating_count = sum(1 for i in issues if i.status in {"investigating", "escalated"})
    resolved_count = sum(1 for i in issues if i.status in {"resolved", "closed"})

    pending_approvals = (
        db.query(Approval)
        .filter(Approval.org_id == org_id, Approval.status == "pending")
        .count()
    )
    open_conflicts = (
        db.query(RequirementConflict)
        .join(Issue, RequirementConflict.issue_id == Issue.id)
        .filter(Issue.org_id == org_id, RequirementConflict.status == "open")
        .count()
    )
    prd_count = db.query(PRD).filter(PRD.org_id == org_id).count()
    active_convos = db.query(Conversation).filter(Conversation.org_id == org_id).count()

    telemetry = db.query(
        func.count(AgentExecution.id),
        func.coalesce(func.sum(AgentExecution.prompt_tokens), 0),
        func.coalesce(func.sum(AgentExecution.completion_tokens), 0),
        func.coalesce(func.sum(AgentExecution.estimated_cost_usd), 0.0),
        func.coalesce(func.avg(AgentExecution.latency_ms), 0.0),
    ).first()

    recent_audit = (
        db.query(AuditEvent)
        .filter(AuditEvent.org_id == org_id)
        .order_by(AuditEvent.id.desc())
        .limit(12)
        .all()
    )

    return {
        "counts": {
            "open_requests": open_requests,
            "bugs": bugs_count,
            "feature_requests": features_count,
            "pending_approvals": pending_approvals,
            "under_investigation_or_escalated": investigating_count,
            "resolved_issues": resolved_count,
            "open_conflicts": open_conflicts,
            "prds": prd_count,
            "conversations": active_convos,
        },
        "ai_telemetry": {
            "total_agent_runs": int(telemetry[0] or 0),
            "prompt_tokens": int(telemetry[1] or 0),
            "completion_tokens": int(telemetry[2] or 0),
            "estimated_cost_usd": round(float(telemetry[3] or 0.0), 6),
            "avg_latency_ms": int(telemetry[4] or 0),
        },
        "recent_activity": [
            {
                "id": a.id,
                "action": a.action,
                "actor_role": a.actor_role,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "details": a.details_json,
                "created_at": a.created_at,
            }
            for a in recent_audit
        ],
    }
