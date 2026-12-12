from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=180)
    password: str = Field(..., min_length=6, max_length=128)


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=180)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    role_name: str = Field(default="ops_analyst")


class UserResponse(BaseModel):
    id: int
    org_id: int
    email: str
    full_name: str
    role: str
    permissions: list[str]
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class RoleInfoResponse(BaseModel):
    id: int
    name: str
    description: str
    permissions: list[str]
    created_at: Optional[datetime] = None
