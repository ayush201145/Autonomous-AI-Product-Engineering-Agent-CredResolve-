from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.bug_investigation import BugInvestigationAgent
from app.agents.ownership import OwnershipAgent, VALID_ISSUE_STATUSES
from app.core.database import get_db
from app.core.security import require_permission
from app.llm.providers import LLMRouter
from app.models.entities import (
    Approval,
    AuditEvent,
    Classification,
    Evidence,
    FollowUp,
    Investigation,
    Issue,
    PRD,
    RequirementState,
    Ticket,
    ToolExecution,
    User,
)

router = APIRouter(prefix="/issues", tags=["Issues & Investigations"])


class UpdateIssueStatusRequest(BaseModel):
    status: str
    assignee_id: Optional[int] = None
    blockers: Optional[list[str]] = None
    dependencies: Optional[list[str]] = None
    note: str = ""


class ValidateResolutionRequest(BaseModel):
    validation_passed: bool
    note: str = Field(..., min_length=2, max_length=1000)


class CreateFollowUpRequest(BaseModel):
    target_role_or_user: str = Field(..., min_length=2, max_length=120)
    message: str = Field(..., min_length=3, max_length=1000)


class ReinvestigateRequest(BaseModel):
    failure_injection_mode: Optional[str] = None


class UpdateTicketStatusRequest(BaseModel):
    status: str = Field(..., pattern="^(backlog|ready|in_progress|blocked|in_review|done)$")


@router.get("")
def list_issues(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    issue_type: Optional[str] = Query(default=None),
    priority: Optional[str] = Query(default=None),
    q: Optional[str] = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(40, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("issues:read")),
) -> dict[str, Any]:
    query = db.query(Issue).filter(Issue.org_id == current_user.org_id)
    if status_filter:
        query = query.filter(Issue.status == status_filter)
    if issue_type:
        query = query.filter(Issue.current_type == issue_type)
    if priority:
        query = query.filter(Issue.priority == priority)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter((Issue.title.ilike(like)) | (Issue.description.ilike(like)) | (Issue.issue_key.ilike(like)))

    total = query.count()
    items = query.order_by(Issue.updated_at.desc(), Issue.id.desc()).offset(skip).limit(limit).all()

    out = []
    for issue in items:
        inv = db.query(Investigation).filter(Investigation.issue_id == issue.id).order_by(Investigation.id.desc()).first()
        pending_appr = (
            db.query(Approval)
            .filter(Approval.issue_id == issue.id, Approval.status == "pending")
            .count()
        )
        assignee = db.query(User).filter(User.id == issue.assignee_id).first() if issue.assignee_id else None
        out.append(
            {
                "id": issue.id,
                "issue_key": issue.issue_key,
                "conversation_id": issue.conversation_id,
                "title": issue.title,
                "current_type": issue.current_type,
                "status": issue.status,
                "priority": issue.priority,
                "blockers": issue.blockers_json,
                "dependencies": issue.dependencies_json,
                "assignee_name": assignee.full_name if assignee else None,
                "pending_approvals": pending_appr,
                "investigation_status": inv.status if inv else None,
                "test_exit_code": inv.test_exit_code if inv else None,
                "created_at": issue.created_at,
                "updated_at": issue.updated_at,
            }
        )
    return {"total": total, "items": out}


@router.get("/{issue_id}")
def get_issue_detail(
    issue_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("issues:read")),
) -> dict[str, Any]:
    issue = db.query(Issue).filter(Issue.id == issue_id, Issue.org_id == current_user.org_id).first()
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")

    classifications = (
        db.query(Classification).filter(Classification.issue_id == issue.id).order_by(Classification.id).all()
    )
    investigations = (
        db.query(Investigation).filter(Investigation.issue_id == issue.id).order_by(Investigation.id.desc()).all()
    )
    evidence = db.query(Evidence).filter(Evidence.issue_id == issue.id).order_by(Evidence.id).all()
    prds = db.query(PRD).filter(PRD.issue_id == issue.id).all()
    tickets = db.query(Ticket).filter(Ticket.issue_id == issue.id).order_by(Ticket.id).all()
    approvals = db.query(Approval).filter(Approval.issue_id == issue.id).order_by(Approval.id.desc()).all()
    followups = db.query(FollowUp).filter(FollowUp.issue_id == issue.id).order_by(FollowUp.id.desc()).all()
    tool_execs = db.query(ToolExecution).filter(ToolExecution.issue_id == issue.id).order_by(ToolExecution.id).all()
    audits = (
        db.query(AuditEvent)
        .filter(AuditEvent.org_id == issue.org_id, AuditEvent.entity_type == "issue", AuditEvent.entity_id == str(issue.id))
        .order_by(AuditEvent.id.desc())
        .all()
    )

    return {
        "issue": {
            "id": issue.id,
            "issue_key": issue.issue_key,
            "conversation_id": issue.conversation_id,
            "title": issue.title,
            "description": issue.description,
            "current_type": issue.current_type,
            "status": issue.status,
            "priority": issue.priority,
            "assignee_id": issue.assignee_id,
            "blockers": issue.blockers_json,
            "dependencies": issue.dependencies_json,
            "suggested_next_actions": issue.suggested_next_actions_json,
            "resolution_summary": issue.resolution_summary,
            "failure_injection_mode": issue.failure_injection_mode,
            "created_at": issue.created_at,
            "updated_at": issue.updated_at,
        },
        "classifications": [
            {
                "id": c.id,
                "category": c.category,
                "confidence": c.confidence,
                "rationale": c.rationale,
                "evidence": c.evidence_json,
                "model_used": c.model_used,
                "is_current": c.is_current,
                "created_at": c.created_at,
            }
            for c in classifications
        ],
        "investigations": [
            {
                "id": inv.id,
                "expected_behavior": inv.expected_behavior,
                "actual_behavior": inv.actual_behavior,
                "status": inv.status,
                "hypotheses": inv.hypotheses_json,
                "root_cause": inv.root_cause,
                "target_file": inv.target_file,
                "proposed_patch_diff": inv.proposed_patch_diff,
                "test_command": inv.test_command,
                "test_exit_code": inv.test_exit_code,
                "test_output": inv.test_output,
                "pr_reference": inv.pr_reference,
                "attempt_count": inv.attempt_count,
                "escalated_reason": inv.escalated_reason,
                "created_at": inv.created_at,
            }
            for inv in investigations
        ],
        "evidence": [
            {
                "id": e.id,
                "source_type": e.source_type,
                "title": e.title,
                "summary": e.summary,
                "raw_snippet": e.raw_snippet,
                "created_at": e.created_at,
            }
            for e in evidence
        ],
        "prds": [{"id": p.id, "title": p.title, "status": p.status, "version": p.current_version} for p in prds],
        "tickets": [
            {
                "id": t.id,
                "ticket_key": t.ticket_key,
                "title": t.title,
                "description": t.description,
                "status": t.status,
                "dependencies": t.dependency_keys_json,
                "acceptance_criteria": t.acceptance_criteria_json,
            }
            for t in tickets
        ],
        "approvals": [
            {
                "id": a.id,
                "approval_type": a.approval_type,
                "title": a.title,
                "description": a.description,
                "status": a.status,
                "decision_note": a.decision_note,
                "payload": a.payload_json,
                "created_at": a.created_at,
            }
            for a in approvals
        ],
        "followups": [
            {
                "id": f.id,
                "target_role_or_user": f.target_role_or_user,
                "message": f.message,
                "status": f.status,
                "created_at": f.created_at,
            }
            for f in followups
        ],
        "tool_executions": [
            {
                "id": te.id,
                "tool_name": te.tool_name,
                "caller_role": te.caller_role,
                "permission_granted": te.permission_granted,
                "result_summary": te.result_summary,
                "duration_ms": te.duration_ms,
                "error_message": te.error_message,
            }
            for te in tool_execs
        ],
        "audit_events": [
            {"id": ae.id, "action": ae.action, "actor_role": ae.actor_role, "details": ae.details_json, "created_at": ae.created_at}
            for ae in audits
        ],
    }


@router.patch("/{issue_id}/status")
def update_issue_status(
    issue_id: int,
    payload: UpdateIssueStatusRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("issues:write")),
) -> dict[str, Any]:
    issue = db.query(Issue).filter(Issue.id == issue_id, Issue.org_id == current_user.org_id).first()
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    if payload.status not in VALID_ISSUE_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid status")

    if payload.assignee_id is not None:
        issue.assignee_id = payload.assignee_id
    if payload.blockers is not None:
        issue.blockers_json = payload.blockers
    if payload.dependencies is not None:
        issue.dependencies_json = payload.dependencies

    OwnershipAgent().transition_issue_status(
        db,
        issue=issue,
        new_status=payload.status,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
        note=payload.note,
    )
    db.commit()
    return {"id": issue.id, "issue_key": issue.issue_key, "status": issue.status}


@router.post("/{issue_id}/validate")
def validate_issue_resolution(
    issue_id: int,
    payload: ValidateResolutionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("issues:write")),
) -> dict[str, Any]:
    issue = db.query(Issue).filter(Issue.id == issue_id, Issue.org_id == current_user.org_id).first()
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    OwnershipAgent().validate_resolution(
        db,
        issue=issue,
        validation_passed=payload.validation_passed,
        validation_note=payload.note,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
    )
    db.commit()
    return {"id": issue.id, "issue_key": issue.issue_key, "status": issue.status, "resolution_summary": issue.resolution_summary}


@router.post("/{issue_id}/followups", status_code=status.HTTP_201_CREATED)
def add_followup(
    issue_id: int,
    payload: CreateFollowUpRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("issues:write")),
) -> dict[str, Any]:
    issue = db.query(Issue).filter(Issue.id == issue_id, Issue.org_id == current_user.org_id).first()
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    fu = OwnershipAgent().create_followup(
        db,
        issue=issue,
        target_role_or_user=payload.target_role_or_user,
        message=payload.message,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
    )
    db.commit()
    return {"id": fu.id, "target": fu.target_role_or_user, "message": fu.message, "status": fu.status}


@router.post("/{issue_id}/reinvestigate")
def reinvestigate_issue(
    issue_id: int,
    payload: ReinvestigateRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("investigations:run")),
) -> dict[str, Any]:
    issue = db.query(Issue).filter(Issue.id == issue_id, Issue.org_id == current_user.org_id).first()
    if issue is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Issue not found")
    issue.failure_injection_mode = payload.failure_injection_mode
    req = db.query(RequirementState).filter(RequirementState.issue_id == issue.id).first()
    slots = req.structured_slots_json if req else {}
    router_llm = LLMRouter.from_db(db, current_user.org_id)
    inv, _, _ = BugInvestigationAgent().investigate(
        db,
        router=router_llm,
        issue=issue,
        slots=slots,
        caller_user_id=current_user.id,
        caller_role=current_user.role.name,
    )
    db.commit()
    return {
        "investigation_id": inv.id,
        "status": inv.status,
        "test_exit_code": inv.test_exit_code,
        "escalated_reason": inv.escalated_reason,
    }


@router.post("/{issue_id}/tickets/{ticket_id}/status")
def update_ticket_status(
    issue_id: int,
    ticket_id: int,
    payload: UpdateTicketStatusRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("tickets:write")),
) -> dict[str, Any]:
    ticket = (
        db.query(Ticket)
        .filter(Ticket.id == ticket_id, Ticket.issue_id == issue_id, Ticket.org_id == current_user.org_id)
        .first()
    )
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    ticket.status = payload.status
    db.commit()
    return {"id": ticket.id, "ticket_key": ticket.ticket_key, "status": ticket.status}
