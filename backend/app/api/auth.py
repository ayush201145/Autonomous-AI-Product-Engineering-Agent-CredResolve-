from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.models.entities import Organization, Role, User
from app.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.audit import record_audit_event

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _to_user_response(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        org_id=user.org_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role.name,
        permissions=user.role.permissions_json,
        is_active=user.is_active,
        created_at=user.created_at,
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.query(User).filter(User.email == payload.email.strip().lower()).first()
    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled")

    token = create_access_token(user_id=user.id, org_id=user.org_id, role_name=user.role.name)
    record_audit_event(
        db,
        org_id=user.org_id,
        actor_user_id=user.id,
        actor_role=user.role.name,
        action="auth.login",
        entity_type="user",
        entity_id=user.id,
        details={"email": user.email},
    )
    db.commit()
    return TokenResponse(access_token=token, user=_to_user_response(user))


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    normalized_email = payload.email.strip().lower()
    if db.query(User).filter(User.email == normalized_email).first() is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    # Public self-registration is restricted to non-privileged roles
    allowed_self_roles = {"ops_analyst", "product_manager", "engineer"}
    requested_role = payload.role_name.strip().lower()
    if requested_role not in allowed_self_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration cannot assign administrative roles",
        )

    org = db.query(Organization).first()
    if org is None:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Default organization not seeded")

    role = db.query(Role).filter(Role.name == requested_role).first()
    if role is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown role")

    user = User(
        org_id=org.id,
        role_id=role.id,
        email=normalized_email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        is_active=True,
    )
    db.add(user)
    db.flush()

    record_audit_event(
        db,
        org_id=org.id,
        actor_user_id=user.id,
        actor_role=role.name,
        action="auth.register",
        entity_type="user",
        entity_id=user.id,
        details={"email": user.email, "role": role.name},
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(user_id=user.id, org_id=user.org_id, role_name=role.name)
    return TokenResponse(access_token=token, user=_to_user_response(user))


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return _to_user_response(current_user)
