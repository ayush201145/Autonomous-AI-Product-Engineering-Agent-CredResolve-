from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.product_management import ProductManagementAgent
from app.core.database import get_db
from app.core.security import require_permission
from app.llm.providers import LLMRouter
from app.models.entities import Issue, PRD, PRDRevision, RequirementConflict, Ticket, User

router = APIRouter(prefix="/prds", tags=["Product Requirements"])


class StakeholderInputRequest(BaseModel):
    stakeholder_name: str = Field(..., min_length=2, max_length=120)
    statement: str = Field(..., min_length=5, max_length=2000)


class ResolveConflictRequest(BaseModel):
    resolution_choice: str = Field(..., pattern="^(keep_a|accept_b|merge)$")
    merged_statement: Optional[str] = Field(default=None, max_length=2000)
    resolution_note: str = Field(..., min_length=3, max_length=1000)


@router.get("")
def list_prds(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("prds:read")),
) -> dict[str, Any]:
    prds = db.query(PRD).filter(PRD.org_id == current_user.org_id).order_by(PRD.updated_at.desc()).all()
    items = []
    for p in prds:
        issue = db.query(Issue).filter(Issue.id == p.issue_id).first()
        open_conflicts = (
            db.query(RequirementConflict)
            .filter(RequirementConflict.prd_id == p.id, RequirementConflict.status == "open")
            .count()
        )
        items.append(
            {
                "id": p.id,
                "issue_id": p.issue_id,
                "issue_key": issue.issue_key if issue else None,
                "title": p.title,
                "current_version": p.current_version,
                "status": p.status,
                "open_conflicts": open_conflicts,
                "updated_at": p.updated_at,
            }
        )
    return {"items": items}


@router.get("/{prd_id}")
def get_prd_detail(
    prd_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("prds:read")),
) -> dict[str, Any]:
    prd = db.query(PRD).filter(PRD.id == prd_id, PRD.org_id == current_user.org_id).first()
    if prd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PRD not found")

    revisions = db.query(PRDRevision).filter(PRDRevision.prd_id == prd.id).order_by(PRDRevision.version.desc()).all()
    conflicts = (
        db.query(RequirementConflict)
        .filter(RequirementConflict.prd_id == prd.id)
        .order_by(RequirementConflict.id.desc())
        .all()
    )
    tickets = db.query(Ticket).filter(Ticket.prd_id == prd.id).all()
    issue = db.query(Issue).filter(Issue.id == prd.issue_id).first()

    return {
        "prd": {
            "id": prd.id,
            "issue_id": prd.issue_id,
            "issue_key": issue.issue_key if issue else None,
            "title": prd.title,
            "current_version": prd.current_version,
            "status": prd.status,
            "business_problem": prd.business_problem,
            "affected_users": prd.affected_users_json,
            "business_impact": prd.business_impact,
            "existing_capabilities": prd.existing_capabilities_json,
            "proposed_solution": prd.proposed_solution,
            "alternative_solutions": prd.alternative_solutions_json,
            "requirements": prd.requirements_json,
            "edge_cases": prd.edge_cases_json,
            "acceptance_criteria": prd.acceptance_criteria_json,
            "success_metrics": prd.success_metrics_json,
            "dependencies": prd.dependencies_json,
            "unanswered_questions": prd.unanswered_questions_json,
            "created_at": prd.created_at,
            "updated_at": prd.updated_at,
        },
        "revisions": [
            {
                "id": r.id,
                "version": r.version,
                "change_summary": r.change_summary,
                "was_approved": r.was_approved,
                "snapshot": r.snapshot_json,
                "created_at": r.created_at,
            }
            for r in revisions
        ],
        "conflicts": [
            {
                "id": c.id,
                "stakeholder_a": c.stakeholder_a,
                "statement_a": c.statement_a,
                "stakeholder_b": c.stakeholder_b,
                "statement_b": c.statement_b,
                "conflict_field": c.conflict_field,
                "explanation": c.explanation,
                "status": c.status,
                "resolution_note": c.resolution_note,
                "created_at": c.created_at,
            }
            for c in conflicts
        ],
        "tickets": [
            {
                "id": t.id,
                "ticket_key": t.ticket_key,
                "title": t.title,
                "status": t.status,
                "acceptance_criteria": t.acceptance_criteria_json,
            }
            for t in tickets
        ],
    }


@router.post("/{prd_id}/stakeholder-input")
def submit_stakeholder_input(
    prd_id: int,
    payload: StakeholderInputRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("conversations:write")),
) -> dict[str, Any]:
    prd = db.query(PRD).filter(PRD.id == prd_id, PRD.org_id == current_user.org_id).first()
    if prd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PRD not found")
    issue = db.query(Issue).filter(Issue.id == prd.issue_id).first()
    router_llm = LLMRouter.from_db(db, current_user.org_id)
    result = ProductManagementAgent().handle_stakeholder_input(
        db,
        router=router_llm,
        prd=prd,
        issue=issue,
        stakeholder_name=payload.stakeholder_name.strip(),
        statement=payload.statement.strip(),
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
    )
    db.commit()
    conflict = result["conflict"]
    return {
        "conflict_detected": result["conflict_detected"],
        "prd_status": prd.status,
        "prd_version": result["prd_version"],
        "conflict": (
            {
                "id": conflict.id,
                "stakeholder_a": conflict.stakeholder_a,
                "statement_a": conflict.statement_a,
                "stakeholder_b": conflict.stakeholder_b,
                "statement_b": conflict.statement_b,
                "conflict_field": conflict.conflict_field,
                "explanation": conflict.explanation,
                "status": conflict.status,
            }
            if conflict
            else None
        ),
    }


@router.post("/{prd_id}/conflicts/{conflict_id}/resolve")
def resolve_prd_conflict(
    prd_id: int,
    conflict_id: int,
    payload: ResolveConflictRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("conflicts:resolve")),
) -> dict[str, Any]:
    prd = db.query(PRD).filter(PRD.id == prd_id, PRD.org_id == current_user.org_id).first()
    if prd is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="PRD not found")
    conflict = (
        db.query(RequirementConflict)
        .filter(RequirementConflict.id == conflict_id, RequirementConflict.prd_id == prd.id)
        .first()
    )
    if conflict is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conflict not found")

    issue = db.query(Issue).filter(Issue.id == prd.issue_id).first()
    rev = ProductManagementAgent().resolve_conflict(
        db,
        conflict=conflict,
        prd=prd,
        issue=issue,
        resolution_choice=payload.resolution_choice,
        merged_statement=payload.merged_statement,
        resolution_note=payload.resolution_note,
        user_id=current_user.id,
        user_role=current_user.role.name,
    )
    db.commit()
    return {
        "conflict_status": conflict.status,
        "prd_status": prd.status,
        "new_prd_version": rev.version,
    }
