from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import require_permission
from app.evals.evaluator import run_ai_evaluation_suite
from app.llm.providers import LLMRouter, set_runtime_api_key
from app.models.entities import AuditEvent, ProviderConfig, Role, User
from app.services.audit import record_audit_event

router = APIRouter(prefix="/admin", tags=["Administration"])

_LATEST_EVAL_RESULT: dict[str, Any] | None = None


class UpdateUserRoleRequest(BaseModel):
    role_name: str


class UpdateProviderConfigRequest(BaseModel):
    provider: str = Field(..., pattern="^(local_adapter|openai|gemini|anthropic|ollama)$")
    model: str = Field(..., min_length=2, max_length=100)
    base_url: Optional[str] = Field(default=None, max_length=255)
    allow_local_fallback: bool = True
    temperature: float = Field(default=0.1, ge=0.0, le=1.5)
    max_tokens: int = Field(default=4096, ge=128, le=8192)
    api_key: Optional[str] = Field(default=None, max_length=300)


@router.get("/users")
def list_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("admin:users")),
) -> dict[str, Any]:
    users = db.query(User).filter(User.org_id == current_user.org_id).order_by(User.id).all()
    return {
        "items": [
            {
                "id": u.id,
                "email": u.email,
                "full_name": u.full_name,
                "role": u.role.name,
                "permissions": u.role.permissions_json,
                "is_active": u.is_active,
                "created_at": u.created_at,
            }
            for u in users
        ]
    }


@router.get("/roles")
def list_roles(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("admin:users")),
) -> dict[str, Any]:
    roles = db.query(Role).order_by(Role.id).all()
    return {
        "items": [
            {"id": r.id, "name": r.name, "description": r.description, "permissions": r.permissions_json}
            for r in roles
        ]
    }


@router.patch("/users/{user_id}/role")
def update_user_role(
    user_id: int,
    payload: UpdateUserRoleRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("admin:users")),
) -> dict[str, Any]:
    target = db.query(User).filter(User.id == user_id, User.org_id == current_user.org_id).first()
    if target is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    role = db.query(Role).filter(Role.name == payload.role_name).first()
    if role is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid role name")

    old_role = target.role.name
    target.role_id = role.id
    record_audit_event(
        db,
        org_id=current_user.org_id,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
        action="admin.role_changed",
        entity_type="user",
        entity_id=target.id,
        details={"from": old_role, "to": role.name},
    )
    db.commit()
    return {"id": target.id, "email": target.email, "role": role.name}


@router.get("/provider")
def get_provider_config(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("admin:providers")),
) -> dict[str, Any]:
    router_llm = LLMRouter.from_db(db, current_user.org_id)
    cfg = db.query(ProviderConfig).filter(ProviderConfig.org_id == current_user.org_id).first()
    status_info = router_llm.get_provider_status()
    return {
        **status_info,
        "temperature": cfg.temperature if cfg else 0.1,
        "max_tokens": cfg.max_tokens if cfg else 4096,
    }


@router.put("/provider")
def update_provider_config(
    payload: UpdateProviderConfigRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("admin:providers")),
) -> dict[str, Any]:
    cfg = db.query(ProviderConfig).filter(ProviderConfig.org_id == current_user.org_id).first()
    if cfg is None:
        cfg = ProviderConfig(org_id=current_user.org_id)
        db.add(cfg)
    cfg.provider = payload.provider
    cfg.model = payload.model
    cfg.base_url = payload.base_url
    cfg.allow_local_fallback = payload.allow_local_fallback
    cfg.temperature = payload.temperature
    cfg.max_tokens = payload.max_tokens
    cfg.updated_by_id = current_user.id

    if payload.api_key:
        set_runtime_api_key(payload.provider, payload.api_key)

    record_audit_event(
        db,
        org_id=current_user.org_id,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
        action="admin.provider_updated",
        entity_type="provider_config",
        entity_id=current_user.org_id,
        details={"provider": payload.provider, "model": payload.model, "api_key_supplied": bool(payload.api_key)},
    )
    db.commit()
    return LLMRouter.from_db(db, current_user.org_id).get_provider_status()


@router.get("/audit-logs")
def get_audit_logs(
    action: Optional[str] = Query(default=None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("admin:audit")),
) -> dict[str, Any]:
    q = db.query(AuditEvent).filter(AuditEvent.org_id == current_user.org_id)
    if action:
        q = q.filter(AuditEvent.action.ilike(f"%{action.strip()}%"))
    total = q.count()
    items = q.order_by(AuditEvent.id.desc()).offset(skip).limit(limit).all()
    return {
        "total": total,
        "items": [
            {
                "id": a.id,
                "actor_user_id": a.actor_user_id,
                "actor_role": a.actor_role,
                "action": a.action,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "details": a.details_json,
                "created_at": a.created_at,
            }
            for a in items
        ],
    }


@router.post("/evaluations/run")
def trigger_ai_evaluations(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_permission("admin:evals")),
) -> dict[str, Any]:
    global _LATEST_EVAL_RESULT
    res = run_ai_evaluation_suite()
    _LATEST_EVAL_RESULT = res
    record_audit_event(
        db,
        org_id=current_user.org_id,
        actor_user_id=current_user.id,
        actor_role=current_user.role.name,
        action="admin.evaluations_run",
        entity_type="evaluation_suite",
        entity_id="latest",
        details=res["metrics"],
    )
    db.commit()
    return res


@router.get("/evaluations/latest")
def get_latest_evaluation(
    current_user: User = Depends(require_permission("admin:evals")),
) -> dict[str, Any]:
    if _LATEST_EVAL_RESULT is None:
        return {"has_run": False, "metrics": None, "cases": []}
    return {"has_run": True, **_LATEST_EVAL_RESULT}
