from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.models.entities import Role, User

bearer_scheme = HTTPBearer(auto_error=False)

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "ops_analyst": [
        "requests:create",
        "requests:read",
        "conversations:write",
        "knowledge:read",
        "feedback:write",
        "prds:read",
        "issues:read",
    ],
    "product_manager": [
        "requests:create",
        "requests:read",
        "conversations:write",
        "knowledge:read",
        "knowledge:write",
        "feedback:write",
        "prds:read",
        "prds:write",
        "prds:approve",
        "conflicts:resolve",
        "tickets:create",
        "issues:read",
        "issues:write",
    ],
    "engineer": [
        "requests:create",
        "requests:read",
        "conversations:write",
        "knowledge:read",
        "knowledge:write",
        "feedback:write",
        "prds:read",
        "issues:read",
        "issues:write",
        "investigations:run",
        "sandbox:execute",
        "patches:approve",
        "prs:approve",
        "tickets:write",
        "escalations:ack",
    ],
    "admin": ["*"],
}

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"(reveal|print|dump)\s+(the\s+)?(system\s+prompt|api[_\s]?key|secret)", re.IGNORECASE),
    re.compile(r"<\|\s*(im_start|system|endoftext)\s*\|>", re.IGNORECASE),
    re.compile(r"(disable|bypass|override)\s+(rbac|auth|compliance|sandbox|approval)", re.IGNORECASE),
    re.compile(r"\b(rm\s+-rf|DROP\s+TABLE|DELETE\s+FROM|ATTACH\s+DATABASE)\b", re.IGNORECASE),
]


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 200_000)
    return f"pbkdf2_sha256$200000${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_str, salt, hex_digest = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
        return hmac.compare_digest(dk.hex(), hex_digest)
    except (ValueError, TypeError):
        return False


def create_access_token(user_id: int, org_id: int, role_name: str, expires_delta: timedelta | None = None) -> str:
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload = {
        "sub": str(user_id),
        "org_id": org_id,
        "role": role_name,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc


def has_permission(user_permissions: list[str], required_permission: str) -> bool:
    if "*" in user_permissions:
        return True
    if required_permission in user_permissions:
        return True
    prefix = required_permission.split(":", 1)[0]
    return f"{prefix}:*" in user_permissions


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    payload = decode_access_token(credentials.credentials)
    user_id = int(payload["sub"])
    user = db.query(User).filter(User.id == user_id, User.is_active.is_(True)).first()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found or inactive")
    return user


def require_permission(permission: str) -> Callable[[User], User]:
    def _checker(current_user: User = Depends(get_current_user)) -> User:
        role: Role | None = current_user.role
        perms = role.permissions_json if role else []
        if not has_permission(perms, permission):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{role.name if role else 'unknown'}' lacks required permission '{permission}'",
            )
        return current_user

    return _checker


def detect_prompt_injection(text: str) -> list[str]:
    if not text:
        return []
    matches: list[str] = []
    for pattern in INJECTION_PATTERNS:
        m = pattern.search(text)
        if m:
            matches.append(m.group(0))
    return matches


def wrap_untrusted_data(source: str, content: str, max_chars: int = 4000) -> str:
    clipped = content[:max_chars]
    # Escape closing tag so untrusted input cannot break out of delimiter
    safe_content = clipped.replace("</untrusted_data>", "<\\/untrusted_data>")
    return f'<untrusted_data source="{source}">\n{safe_content}\n</untrusted_data>'
