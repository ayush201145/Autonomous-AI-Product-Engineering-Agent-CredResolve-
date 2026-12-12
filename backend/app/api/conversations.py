from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.orchestrator import AgentOrchestrator
from app.core.database import get_db
from app.core.security import require_permission
from app.models.entities import (
    AgentExecution,
    Classification,
    Conversation,
    Evidence,
    Investigation,
    Issue,
    Message,
    PRD,
    RequirementState,
    ToolExecution,
    User,
)

router = APIRouter(prefix="/conversations", tags=["Conversations & AI Workspace"])


class CreateConversationRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=220)
    initial_message: Optional[str] = Field(default=None, max_length=4000)
    scenario_tag: Optional[str] = Field(default=None, max_length=80)
    failure_injection_mode: Optional[str] = Field(default=None, max_length=60)


class SendMessageRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)
    stakeholder_name: Optional[str] = Field(default=None, max_length=120)
    failure_injection_mode: Optional[str] = Field(default=None, max_length=60)


@router.get("")
def list_conversations(
    skip: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("requests:read")),
) -> dict[str, Any]:
    q = db.query(Conversation).filter(Conversation.org_id == current_user.org_id)
    total = q.count()
    items = q.order_by(Conversation.updated_at.desc(), Conversation.id.desc()).offset(skip).limit(limit).all()
    results = []
    for c in items:
        issue = db.query(Issue).filter(Issue.conversation_id == c.id).first()
        results.append(
            {
                "id": c.id,
                "title": c.title,
                "status": c.status,
                "workflow_stage": c.workflow_stage,
                "active_agent": c.active_agent,
                "scenario_tag": c.scenario_tag,
                "issue_id": issue.id if issue else None,
                "issue_key": issue.issue_key if issue else None,
                "issue_type": issue.current_type if issue else None,
                "issue_status": issue.status if issue else None,
                "created_at": c.created_at,
                "updated_at": c.updated_at,
            }
        )
    return {"total": total, "items": results}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: CreateConversationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("requests:create")),
) -> dict[str, Any]:
    convo = Conversation(
        org_id=current_user.org_id,
        user_id=current_user.id,
        title=payload.title.strip(),
        scenario_tag=payload.scenario_tag,
    )
    db.add(convo)
    db.commit()
    db.refresh(convo)

    turn_result = None
    if payload.initial_message and payload.initial_message.strip():
        orch = AgentOrchestrator()
        turn_result = orch.process_turn(
            db,
            conversation=convo,
            user=current_user,
            content=payload.initial_message.strip(),
            failure_injection_mode=payload.failure_injection_mode,
        )

    return {
        "conversation": {
            "id": convo.id,
            "title": convo.title,
            "workflow_stage": convo.workflow_stage,
            "active_agent": convo.active_agent,
            "scenario_tag": convo.scenario_tag,
            "created_at": convo.created_at,
        },
        "turn_result": turn_result,
    }


@router.get("/{conversation_id}")
def get_conversation_detail(
    conversation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("requests:read")),
) -> dict[str, Any]:
    convo = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.org_id == current_user.org_id)
        .first()
    )
    if convo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    messages = db.query(Message).filter(Message.conversation_id == convo.id).order_by(Message.id).all()
    req_state = db.query(RequirementState).filter(RequirementState.conversation_id == convo.id).first()
    issue = db.query(Issue).filter(Issue.conversation_id == convo.id).order_by(Issue.id.desc()).first()

    classifications = []
    evidence = []
    investigation = None
    prd = None
    tool_execs = []
    if issue is not None:
        classifications = (
            db.query(Classification).filter(Classification.issue_id == issue.id).order_by(Classification.id).all()
        )
        evidence = db.query(Evidence).filter(Evidence.issue_id == issue.id).order_by(Evidence.id).all()
        investigation = (
            db.query(Investigation).filter(Investigation.issue_id == issue.id).order_by(Investigation.id.desc()).first()
        )
        prd = db.query(PRD).filter(PRD.issue_id == issue.id).first()
        tool_execs = db.query(ToolExecution).filter(ToolExecution.issue_id == issue.id).order_by(ToolExecution.id).all()

    agent_execs = (
        db.query(AgentExecution)
        .filter(AgentExecution.conversation_id == convo.id)
        .order_by(AgentExecution.id)
        .all()
    )

    return {
        "conversation": {
            "id": convo.id,
            "title": convo.title,
            "status": convo.status,
            "workflow_stage": convo.workflow_stage,
            "active_agent": convo.active_agent,
            "scenario_tag": convo.scenario_tag,
            "created_at": convo.created_at,
            "updated_at": convo.updated_at,
        },
        "messages": [
            {
                "id": m.id,
                "sender_role": m.sender_role,
                "author_name": m.author_name,
                "content": m.content,
                "metadata": m.metadata_json,
                "created_at": m.created_at,
            }
            for m in messages
        ],
        "requirement_state": (
            {
                "structured_slots": req_state.structured_slots_json,
                "answered_questions": req_state.answered_questions_json,
                "missing_fields": req_state.missing_fields_json,
                "assumptions_challenged": req_state.assumptions_challenged_json,
                "completeness_score": req_state.completeness_score,
                "ready_for_routing": req_state.ready_for_routing,
            }
            if req_state
            else None
        ),
        "issue": (
            {
                "id": issue.id,
                "issue_key": issue.issue_key,
                "title": issue.title,
                "current_type": issue.current_type,
                "status": issue.status,
                "priority": issue.priority,
                "blockers": issue.blockers_json,
                "suggested_next_actions": issue.suggested_next_actions_json,
            }
            if issue
            else None
        ),
        "classifications": [
            {
                "id": cl.id,
                "category": cl.category,
                "confidence": cl.confidence,
                "rationale": cl.rationale,
                "evidence": cl.evidence_json,
                "model_used": cl.model_used,
                "is_current": cl.is_current,
                "created_at": cl.created_at,
            }
            for cl in classifications
        ],
        "evidence": [
            {
                "id": ev.id,
                "source_type": ev.source_type,
                "title": ev.title,
                "summary": ev.summary,
                "raw_snippet": ev.raw_snippet,
            }
            for ev in evidence
        ],
        "investigation_id": investigation.id if investigation else None,
        "investigation_status": investigation.status if investigation else None,
        "prd_id": prd.id if prd else None,
        "prd_status": prd.status if prd else None,
        "agent_executions": [
            {
                "id": ae.id,
                "agent_name": ae.agent_name,
                "provider": ae.provider,
                "model": ae.model,
                "status": ae.status,
                "output_summary": ae.output_summary,
                "latency_ms": ae.latency_ms,
                "estimated_cost_usd": ae.estimated_cost_usd,
            }
            for ae in agent_execs
        ],
        "tool_executions": [
            {
                "id": te.id,
                "tool_name": te.tool_name,
                "caller_role": te.caller_role,
                "permission_granted": te.permission_granted,
                "result_summary": te.result_summary,
                "duration_ms": te.duration_ms,
            }
            for te in tool_execs
        ],
    }


@router.post("/{conversation_id}/messages")
def send_message(
    conversation_id: int,
    payload: SendMessageRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("conversations:write")),
) -> dict[str, Any]:
    convo = (
        db.query(Conversation)
        .filter(Conversation.id == conversation_id, Conversation.org_id == current_user.org_id)
        .first()
    )
    if convo is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found")

    orch = AgentOrchestrator()
    return orch.process_turn(
        db,
        conversation=convo,
        user=current_user,
        content=payload.content,
        stakeholder_name=payload.stakeholder_name,
        failure_injection_mode=payload.failure_injection_mode,
    )
