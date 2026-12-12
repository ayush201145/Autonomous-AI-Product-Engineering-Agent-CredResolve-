from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class ToolSpec(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class ToolCallRequest(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMMessage(BaseModel):
    role: str  # system | user | assistant | tool
    content: str
    name: Optional[str] = None
    tool_call_id: Optional[str] = None


class LLMResponse(BaseModel):
    content: str = ""
    structured_json: Optional[dict[str, Any]] = None
    tool_calls: list[ToolCallRequest] = Field(default_factory=list)
    provider: str
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    estimated_cost_usd: float = 0.0
    latency_ms: int = 0
    used_fallback: bool = False
    error: Optional[str] = None
