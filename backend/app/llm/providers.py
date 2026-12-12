from __future__ import annotations

import json
import logging
import re
import time
from typing import Any, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.llm.types import LLMMessage, LLMResponse, ToolCallRequest, ToolSpec
from app.models.entities import ProviderConfig

logger = logging.getLogger("resolveops.llm")
T = TypeVar("T", bound=BaseModel)

# Approximate USD per 1M tokens for observability estimation
MODEL_COST_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gemini-3.5-flash": (0.15, 0.60),
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.5-pro": (1.25, 5.00),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "llama3.1": (0.0, 0.0),
    "deterministic-agent-v1": (0.0, 0.0),
}

# In-process runtime API key overrides (set via Admin UI, never persisted in DB or returned in responses)
_RUNTIME_API_KEYS: dict[str, str] = {}


def set_runtime_api_key(provider: str, api_key: str) -> None:
    if api_key.strip():
        _RUNTIME_API_KEYS[provider.lower()] = api_key.strip()
    else:
        _RUNTIME_API_KEYS.pop(provider.lower(), None)


def get_effective_api_key(provider: str) -> str:
    p = provider.lower()
    if p in _RUNTIME_API_KEYS:
        return _RUNTIME_API_KEYS[p]
    if p == "openai":
        return settings.OPENAI_API_KEY
    if p == "gemini":
        return settings.GEMINI_API_KEY
    if p == "anthropic":
        return settings.ANTHROPIC_API_KEY
    return ""


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    in_rate, out_rate = MODEL_COST_PER_1M.get(model, (0.50, 1.50))
    return round((prompt_tokens * in_rate + completion_tokens * out_rate) / 1_000_000.0, 6)


def extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end >= start:
        text = text[start : end + 1]
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object")
    return parsed


class LLMRouter:
    """Routes chat, tool-calling, and structured output calls across configured providers."""

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        allow_local_fallback: bool | None = None,
        temperature: float = 0.1,
        max_tokens: int = 4096,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.provider = (provider or settings.LLM_PROVIDER).lower()
        chosen_model = model or settings.LLM_MODEL
        if self.provider == "gemini" and chosen_model == "deterministic-agent-v1":
            chosen_model = settings.GEMINI_MODEL
        self.model = chosen_model
        self.base_url = base_url
        self.allow_local_fallback = (
            settings.ALLOW_LOCAL_FALLBACK if allow_local_fallback is None else allow_local_fallback
        )
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.http_transport = http_transport

    @classmethod
    def from_db(cls, db: Session, org_id: int, http_transport: httpx.BaseTransport | None = None) -> "LLMRouter":
        cfg = db.query(ProviderConfig).filter(ProviderConfig.org_id == org_id).first()
        if cfg is None:
            return cls(http_transport=http_transport)
        return cls(
            provider=cfg.provider,
            model=cfg.model,
            base_url=cfg.base_url,
            allow_local_fallback=cfg.allow_local_fallback,
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
            http_transport=http_transport,
        )

    def get_provider_status(self) -> dict[str, Any]:
        key_present = self.provider in {"local_adapter", "ollama"} or bool(get_effective_api_key(self.provider))
        return {
            "provider": self.provider,
            "model": self.model,
            "credentials_configured": key_present,
            "live_llm_ready": self.provider != "local_adapter" and key_present,
            "allow_local_fallback": self.allow_local_fallback,
            "base_url": self._resolved_base_url(),
        }

    def _resolved_base_url(self) -> str:
        if self.base_url:
            return self.base_url.rstrip("/")
        if self.provider == "openai":
            return settings.OPENAI_BASE_URL.rstrip("/")
        if self.provider == "ollama":
            return settings.OLLAMA_BASE_URL.rstrip("/")
        if self.provider == "gemini":
            return "https://generativelanguage.googleapis.com/v1beta"
        if self.provider == "anthropic":
            return "https://api.anthropic.com/v1"
        return "local://deterministic"

    def _client(self) -> httpx.Client:
        kwargs: dict[str, Any] = {"timeout": float(settings.LLM_TIMEOUT_SECONDS)}
        if self.http_transport is not None:
            kwargs["transport"] = self.http_transport
        return httpx.Client(**kwargs)

    def chat(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec] | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        t0 = time.perf_counter()
        if self.provider == "local_adapter":
            return self._local_response(messages, t0, used_fallback=False)

        api_key = get_effective_api_key(self.provider)
        if self.provider in {"openai", "gemini", "anthropic"} and not api_key:
            msg = f"Provider '{self.provider}' selected, but API key is not configured."
            if self.allow_local_fallback:
                resp = self._local_response(messages, t0, used_fallback=True)
                resp.error = msg
                return resp
            return LLMResponse(
                provider=self.provider,
                model=self.model,
                latency_ms=int((time.perf_counter() - t0) * 1000),
                used_fallback=False,
                error=msg,
            )

        last_err: str | None = None
        for attempt in range(settings.LLM_MAX_RETRIES + 1):
            try:
                if self.provider == "openai":
                    return self._call_openai(messages, tools or [], json_mode, api_key, t0)
                if self.provider == "gemini":
                    return self._call_gemini(messages, tools or [], json_mode, api_key, t0)
                if self.provider == "anthropic":
                    return self._call_anthropic(messages, tools or [], api_key, t0)
                if self.provider == "ollama":
                    return self._call_ollama(messages, tools or [], json_mode, t0)
                raise ValueError(f"Unsupported provider '{self.provider}'")
            except httpx.HTTPStatusError as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                logger.warning("LLM call attempt %s failed (%s): %s", attempt + 1, self.provider, last_err)
                # Do not retry permanent 4xx errors other than 429 rate-limits
                if 400 <= exc.response.status_code < 500 and exc.response.status_code != 429:
                    break
                if attempt < settings.LLM_MAX_RETRIES:
                    time.sleep(0.25 * (attempt + 1))
            except (httpx.HTTPError, ValueError, KeyError, json.JSONDecodeError) as exc:
                last_err = f"{type(exc).__name__}: {exc}"
                logger.warning("LLM call attempt %s failed (%s): %s", attempt + 1, self.provider, last_err)
                if attempt < settings.LLM_MAX_RETRIES:
                    time.sleep(0.25 * (attempt + 1))

        if self.allow_local_fallback:
            resp = self._local_response(messages, t0, used_fallback=True)
            resp.error = last_err
            return resp

        return LLMResponse(
            provider=self.provider,
            model=self.model,
            latency_ms=int((time.perf_counter() - t0) * 1000),
            error=last_err or "LLM request failed",
        )

    def complete_structured(
        self,
        schema_cls: Type[T],
        messages: list[LLMMessage],
        fallback_factory: Any = None,
    ) -> tuple[T, LLMResponse]:
        resp = self.chat(messages, json_mode=True)
        if resp.structured_json is not None:
            try:
                return schema_cls.model_validate(resp.structured_json), resp
            except ValidationError as exc:
                resp.error = f"Structured validation error: {exc}"
        elif resp.content and self.provider != "local_adapter":
            try:
                raw_obj = extract_json_object(resp.content)
                resp.structured_json = raw_obj
                return schema_cls.model_validate(raw_obj), resp
            except (ValueError, ValidationError, json.JSONDecodeError) as exc:
                resp.error = f"JSON parse/validation error: {exc}"

        if fallback_factory is not None:
            fallback_obj = fallback_factory()
            resp.used_fallback = True
            return fallback_obj, resp
        raise ValueError(resp.error or "Failed to obtain structured output")

    def _local_response(self, messages: list[LLMMessage], t0: float, used_fallback: bool) -> LLMResponse:
        prompt_tokens = sum(max(1, len(m.content) // 4) for m in messages)
        return LLMResponse(
            content="local_adapter_ready",
            provider="local_adapter",
            model="deterministic-agent-v1",
            prompt_tokens=prompt_tokens,
            completion_tokens=40,
            estimated_cost_usd=0.0,
            latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
            used_fallback=used_fallback,
        )

    def _call_openai(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        json_mode: bool,
        api_key: str,
        t0: float,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model or settings.OPENAI_MODEL,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ]

        url = f"{self._resolved_base_url()}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        with self._client() as client:
            r = client.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()

        choice = data["choices"][0]["message"]
        content = choice.get("content") or ""
        usage = data.get("usage", {})
        pt = int(usage.get("prompt_tokens", 0))
        ct = int(usage.get("completion_tokens", 0))
        model_used = data.get("model", payload["model"])

        parsed_calls: list[ToolCallRequest] = []
        for tc in choice.get("tool_calls") or []:
            fn = tc.get("function", {})
            raw_args = fn.get("arguments", "{}")
            args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
            parsed_calls.append(ToolCallRequest(id=tc.get("id", "call_1"), name=fn["name"], arguments=args))

        structured = extract_json_object(content) if (json_mode and content) else None
        return LLMResponse(
            content=content,
            structured_json=structured,
            tool_calls=parsed_calls,
            provider="openai",
            model=model_used,
            prompt_tokens=pt,
            completion_tokens=ct,
            estimated_cost_usd=estimate_cost(model_used, pt, ct),
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )

    def _call_gemini(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        json_mode: bool,
        api_key: str,
        t0: float,
    ) -> LLMResponse:
        model = self.model or settings.GEMINI_MODEL
        system_parts = [m.content for m in messages if m.role == "system"]
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in messages
            if m.role != "system"
        ]
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {
                "temperature": self.temperature,
                "maxOutputTokens": self.max_tokens,
            },
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}
        if json_mode:
            payload["generationConfig"]["responseMimeType"] = "application/json"
        if tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {"name": t.name, "description": t.description, "parameters": t.parameters}
                        for t in tools
                    ]
                }
            ]

        url = f"{self._resolved_base_url()}/models/{model}:generateContent"
        headers = {"x-goog-api-key": api_key, "Content-Type": "application/json"}
        with self._client() as client:
            r = client.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()

        cand = data["candidates"][0]["content"]
        parts = cand.get("parts", [])
        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for idx, part in enumerate(parts):
            if part.get("thought"):
                continue
            if "text" in part:
                text_parts.append(part["text"])
            if "functionCall" in part:
                fc = part["functionCall"]
                tool_calls.append(
                    ToolCallRequest(
                        id=f"gem_call_{idx}",
                        name=fc["name"],
                        arguments=fc.get("args", {}),
                    )
                )

        content = "\n".join(text_parts)
        usage = data.get("usageMetadata", {})
        pt = int(usage.get("promptTokenCount", 0))
        ct = int(usage.get("candidatesTokenCount", 0))
        structured = extract_json_object(content) if (json_mode and content) else None
        return LLMResponse(
            content=content,
            structured_json=structured,
            tool_calls=tool_calls,
            provider="gemini",
            model=model,
            prompt_tokens=pt,
            completion_tokens=ct,
            estimated_cost_usd=estimate_cost(model, pt, ct),
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )

    def _call_anthropic(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        api_key: str,
        t0: float,
    ) -> LLMResponse:
        model = self.model or settings.ANTHROPIC_MODEL
        system_prompt = "\n\n".join(m.content for m in messages if m.role == "system")
        chat_msgs = [
            {"role": "assistant" if m.role == "assistant" else "user", "content": m.content}
            for m in messages
            if m.role != "system"
        ]
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "messages": chat_msgs,
        }
        if system_prompt:
            payload["system"] = system_prompt
        if tools:
            payload["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.parameters}
                for t in tools
            ]

        url = f"{self._resolved_base_url()}/messages"
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        with self._client() as client:
            r = client.post(url, json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()

        text_parts: list[str] = []
        tool_calls: list[ToolCallRequest] = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                text_parts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                tool_calls.append(
                    ToolCallRequest(
                        id=block.get("id", "ant_call"),
                        name=block["name"],
                        arguments=block.get("input", {}),
                    )
                )

        usage = data.get("usage", {})
        pt = int(usage.get("input_tokens", 0))
        ct = int(usage.get("output_tokens", 0))
        return LLMResponse(
            content="\n".join(text_parts),
            tool_calls=tool_calls,
            provider="anthropic",
            model=model,
            prompt_tokens=pt,
            completion_tokens=ct,
            estimated_cost_usd=estimate_cost(model, pt, ct),
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )

    def _call_ollama(
        self,
        messages: list[LLMMessage],
        tools: list[ToolSpec],
        json_mode: bool,
        t0: float,
    ) -> LLMResponse:
        model = self.model or settings.OLLAMA_MODEL
        payload: dict[str, Any] = {
            "model": model,
            "stream": False,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        if json_mode:
            payload["format"] = "json"
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {"name": t.name, "description": t.description, "parameters": t.parameters},
                }
                for t in tools
            ]

        url = f"{self._resolved_base_url()}/api/chat"
        with self._client() as client:
            r = client.post(url, json=payload)
            r.raise_for_status()
            data = r.json()

        msg = data.get("message", {})
        content = msg.get("content", "")
        structured = extract_json_object(content) if (json_mode and content) else None
        return LLMResponse(
            content=content,
            structured_json=structured,
            provider="ollama",
            model=model,
            prompt_tokens=int(data.get("prompt_eval_count", 0)),
            completion_tokens=int(data.get("eval_count", 0)),
            estimated_cost_usd=0.0,
            latency_ms=int((time.perf_counter() - t0) * 1000),
        )
