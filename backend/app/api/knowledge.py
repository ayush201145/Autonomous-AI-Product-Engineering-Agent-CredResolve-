from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.knowledge import KnowledgeAgent
from app.core.database import get_db
from app.core.security import require_permission
from app.db_seed import compute_lightweight_embedding
from app.models.entities import Feedback, KnowledgeDocument, User
from app.services.audit import record_audit_event

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base"])


class CreateKnowledgeRequest(BaseModel):
    doc_type: str = Field(..., pattern="^(resolved_bug|product_doc|historical_prd|business_rule|incident)$")
    title: str = Field(..., min_length=3, max_length=240)
    content: str = Field(..., min_length=10, max_length=8000)
    source_ref: str = Field(default="manual:entry", max_length=240)
    status: str = Field(default="verified", pattern="^(verified|outdated|conflicting)$")
    tags: list[str] = Field(default_factory=list)


class SubmitFeedbackRequest(BaseModel):
    issue_id: Optional[int] = None
    knowledge_doc_id: Optional[int] = None
    classification_id: Optional[int] = None
    rating: str = Field(..., pattern="^(helpful|incorrect|outdated)$")
    correction_text: str = Field(..., min_length=3, max_length=2000)


@router.get("")
def search_knowledge_docs(
    q: Optional[str] = Query(default=None),
    doc_type: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    include_outdated: bool = Query(default=True),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("knowledge:read")),
) -> dict[str, Any]:
    if q and q.strip():
        results = KnowledgeAgent().search_knowledge(
            db,
            org_id=current_user.org_id,
            query=q.strip(),
            doc_type=doc_type,
            status_filter=status_filter,
            include_outdated=include_outdated,
            limit=20,
        )
        return {"items": results}

    query = db.query(KnowledgeDocument).filter(KnowledgeDocument.org_id == current_user.org_id)
    if doc_type:
        query = query.filter(KnowledgeDocument.doc_type == doc_type)
    if status_filter:
        query = query.filter(KnowledgeDocument.status == status_filter)
    elif not include_outdated:
        query = query.filter(KnowledgeDocument.status != "outdated")
    docs = query.order_by(KnowledgeDocument.id.desc()).all()
    return {
        "items": [
            {
                "id": d.id,
                "doc_type": d.doc_type,
                "title": d.title,
                "content": d.content,
                "source_ref": d.source_ref,
                "status": d.status,
                "tags": d.tags_json,
                "feedback_score": d.feedback_score,
                "warning": "OUTDATED_DOCUMENT: verify against newer rules." if d.status == "outdated" else None,
            }
            for d in docs
        ]
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_knowledge_doc(
    payload: CreateKnowledgeRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("knowledge:write")),
) -> dict[str, Any]:
    doc = KnowledgeDocument(
        org_id=current_user.org_id,
        doc_type=payload.doc_type,
        title=payload.title.strip(),
        content=payload.content.strip(),
        source_ref=payload.source_ref.strip(),
        status=payload.status,
        tags_json=payload.tags,
        embedding_json=compute_lightweight_embedding(f"{payload.title} {payload.content} {' '.join(payload.tags)}"),
    )
    db.add(doc)
    db.flush()
    record_audit_event(
        db,
        org_id=current_user.org_id,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
        action="knowledge.created",
        entity_type="knowledge_document",
        entity_id=doc.id,
        details={"title": doc.title, "doc_type": doc.doc_type},
    )
    db.commit()
    return {"id": doc.id, "title": doc.title, "status": doc.status}


@router.post("/feedback", status_code=status.HTTP_201_CREATED)
def submit_feedback(
    payload: SubmitFeedbackRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("feedback:write")),
) -> dict[str, Any]:
    fb = KnowledgeAgent().apply_human_feedback(
        db,
        org_id=current_user.org_id,
        user_id=current_user.id,
        rating=payload.rating,
        correction_text=payload.correction_text.strip(),
        issue_id=payload.issue_id,
        knowledge_doc_id=payload.knowledge_doc_id,
        classification_id=payload.classification_id,
    )
    record_audit_event(
        db,
        org_id=current_user.org_id,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
        action="feedback.submitted",
        entity_type="feedback",
        entity_id=fb.id,
        details={"rating": payload.rating, "knowledge_doc_id": payload.knowledge_doc_id},
    )
    db.commit()
    return {"id": fb.id, "rating": fb.rating, "applied_to_learning": fb.applied_to_learning}


@router.get("/feedback")
def list_feedback(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("knowledge:read")),
) -> dict[str, Any]:
    items = db.query(Feedback).filter(Feedback.org_id == current_user.org_id).order_by(Feedback.id.desc()).limit(30).all()
    return {
        "items": [
            {
                "id": f.id,
                "issue_id": f.issue_id,
                "knowledge_doc_id": f.knowledge_doc_id,
                "rating": f.rating,
                "correction_text": f.correction_text,
                "applied_to_learning": f.applied_to_learning,
                "created_at": f.created_at,
            }
            for f in items
        ]
    }
