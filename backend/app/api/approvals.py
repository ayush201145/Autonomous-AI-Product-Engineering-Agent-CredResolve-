from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import get_current_user, has_permission
from app.models.entities import (
    Approval,
    Investigation,
    Issue,
    PRD,
    PRDRevision,
    RequirementConflict,
    User,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/approvals", tags=["Approvals"])

APPROVAL_REQUIRED_PERM = {
    "code_patch": "patches:approve",
    "pr_creation": "prs:approve",
    "escalation_ack": "escalations:ack",
    "prd_signoff": "prds:approve",
    "conflict_resolution": "conflicts:resolve",
    "compliance_override": "compliance:override",
}


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    note: str = Field(default="", max_length=1000)


@router.get("")
def list_approvals(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    q = db.query(Approval).filter(Approval.org_id == current_user.org_id)
    if status_filter:
        q = q.filter(Approval.status == status_filter)
    items = q.order_by(Approval.id.desc()).all()
    out = []
    for a in items:
        issue = db.query(Issue).filter(Issue.id == a.issue_id).first() if a.issue_id else None
        out.append(
            {
                "id": a.id,
                "issue_id": a.issue_id,
                "issue_key": issue.issue_key if issue else None,
                "prd_id": a.prd_id,
                "investigation_id": a.investigation_id,
                "approval_type": a.approval_type,
                "required_permission": APPROVAL_REQUIRED_PERM.get(a.approval_type, "admin:*"),
                "title": a.title,
                "description": a.description,
                "requested_by_agent": a.requested_by_agent,
                "status": a.status,
                "decision_note": a.decision_note,
                "payload": a.payload_json,
                "created_at": a.created_at,
                "decided_at": a.decided_at,
            }
        )
    return {"items": out}


@router.post("/{approval_id}/decide")
def decide_approval(
    approval_id: int,
    payload: ApprovalDecisionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    appr = db.query(Approval).filter(Approval.id == approval_id, Approval.org_id == current_user.org_id).first()
    if appr is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval not found")
    if appr.status != "pending":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Approval is already {appr.status}")

    req_perm = APPROVAL_REQUIRED_PERM.get(appr.approval_type, "admin:approvals")
    if not has_permission(current_user.role.permissions_json, req_perm):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{current_user.role.name}' lacks '{req_perm}' permission required for {appr.approval_type}",
        )

    if appr.approval_type == "prd_signoff" and payload.decision == "approved" and appr.prd_id:
        open_conflicts = (
            db.query(RequirementConflict)
            .filter(RequirementConflict.prd_id == appr.prd_id, RequirementConflict.status == "open")
            .count()
        )
        if open_conflicts > 0:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot approve PRD while open stakeholder conflicts exist",
            )

    appr.status = payload.decision
    appr.decided_by_id = current_user.id
    appr.decision_note = payload.note
    appr.decided_at = datetime.now(timezone.utc)

    issue = db.query(Issue).filter(Issue.id == appr.issue_id).first() if appr.issue_id else None
    if payload.decision == "approved":
        if appr.approval_type == "code_patch" and appr.investigation_id:
            inv = db.query(Investigation).filter(Investigation.id == appr.investigation_id).first()
            if inv:
                inv.status = "approved"
            if issue:
                issue.status = "validating"
        elif appr.approval_type == "prd_signoff" and appr.prd_id:
            prd = db.query(PRD).filter(PRD.id == appr.prd_id).first()
            if prd:
                prd.status = "approved"
                latest_rev = (
                    db.query(PRDRevision)
                    .filter(PRDRevision.prd_id == prd.id, PRDRevision.version == prd.current_version)
                    .first()
                )
                if latest_rev:
                    latest_rev.was_approved = True
            if issue:
                issue.status = "in_progress"
        elif appr.approval_type == "escalation_ack" and issue:
            issue.status = "in_progress"
    else:
        if appr.approval_type == "code_patch" and appr.investigation_id:
            inv = db.query(Investigation).filter(Investigation.id == appr.investigation_id).first()
            if inv:
                inv.status = "rejected"
            if issue:
                issue.status = "reopened"

    record_audit_event(
        db,
        org_id=current_user.org_id,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
        action=f"approval.{payload.decision}",
        entity_type="approval",
        entity_id=appr.id,
        details={"approval_type": appr.approval_type, "note": payload.note, "issue_id": appr.issue_id},
    )
    db.commit()
    return {"id": appr.id, "status": appr.status, "issue_status": issue.status if issue else None}
