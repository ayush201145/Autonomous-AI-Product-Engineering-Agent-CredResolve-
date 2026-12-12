from __future__ import annotations

import json

import httpx
from pydantic import BaseModel

from app.llm.providers import LLMRouter, estimate_cost
from app.llm.types import LLMMessage, ToolSpec


class ClassificationDraft(BaseModel):
    category: str
    confidence: float


def test_local_adapter_explicitly_identified() -> None:
    router = LLMRouter(provider="local_adapter", model="deterministic-agent-v1")
    status = router.get_provider_status()
    assert status["provider"] == "local_adapter"
    assert status["live_llm_ready"] is False

    resp = router.chat([LLMMessage(role="user", content="Dashboard numbers look off")])
    assert resp.provider == "local_adapter"
    assert resp.error is None


def test_missing_cloud_key_reports_honestly_without_fallback(monkeypatch) -> None:
    from app.llm import providers as llm_mod

    llm_mod.set_runtime_api_key("openai", "")
    monkeypatch.setattr(llm_mod.settings, "OPENAI_API_KEY", "")
    router = LLMRouter(provider="openai", model="gpt-4o-mini", allow_local_fallback=False)
    resp = router.chat([LLMMessage(role="user", content="hello")])
    assert resp.error is not None
    assert "not configured" in resp.error.lower()
    assert resp.used_fallback is False


def test_openai_mock_transport_tool_calling_and_structured_json(monkeypatch) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    from app.llm import providers as llm_mod

    llm_mod.set_runtime_api_key("openai", "test-key")

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        assert body["model"] == "gpt-4o-mini"
        return httpx.Response(
            200,
            json={
                "model": "gpt-4o-mini",
                "usage": {"prompt_tokens": 120, "completion_tokens": 45},
                "choices": [
                    {
                        "message": {
                            "content": '{"category": "bug", "confidence": 0.91}',
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "query_logs", "arguments": '{"level": "WARNING"}'},
                                }
                            ],
                        }
                    }
                ],
            },
        )

    transport = httpx.MockTransport(handler)
    router = LLMRouter(provider="openai", model="gpt-4o-mini", http_transport=transport)
    parsed, resp = router.complete_structured(
        ClassificationDraft,
        [LLMMessage(role="user", content="Classify this")],
    )
    assert parsed.category == "bug"
    assert parsed.confidence == 0.91
    assert resp.tool_calls[0].name == "query_logs"
    assert resp.prompt_tokens == 120
    assert resp.estimated_cost_usd > 0

    llm_mod.set_runtime_api_key("openai", "")


def test_gemini_mock_transport() -> None:
    from app.llm import providers as llm_mod

    llm_mod.set_runtime_api_key("gemini", "test-gemini-key")

    def handler(request: httpx.Request) -> httpx.Response:
        assert "generateContent" in str(request.url)
        assert request.headers.get("x-goog-api-key") == "test-gemini-key"
        assert "test-gemini-key" not in str(request.url)
        return httpx.Response(
            200,
            json={
                "usageMetadata": {"promptTokenCount": 80, "candidatesTokenCount": 30},
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "internal reasoning", "thought": True},
                                {"text": '{"category": "config_or_ops", "confidence": 0.95}'},
                            ]
                        }
                    }
                ],
            },
        )

    router = LLMRouter(provider="gemini", model="gemini-2.5-flash", http_transport=httpx.MockTransport(handler))
    parsed, resp = router.complete_structured(
        ClassificationDraft,
        [LLMMessage(role="user", content="7pm dialer block")],
    )
    assert parsed.category == "config_or_ops"
    assert resp.provider == "gemini"
    assert resp.model == "gemini-2.5-flash"
    assert estimate_cost("gemini-2.5-flash", 1000, 1000) > 0

    llm_mod.set_runtime_api_key("gemini", "")


def test_gemini_missing_key_falls_back_cleanly_when_enabled(monkeypatch) -> None:
    from app.llm import providers as llm_mod

    llm_mod.set_runtime_api_key("gemini", "")
    monkeypatch.setattr(llm_mod.settings, "GEMINI_API_KEY", "")
    router = LLMRouter(provider="gemini", model="gemini-2.5-flash", allow_local_fallback=True)
    resp = router.chat([LLMMessage(role="user", content="hello")])
    assert resp.used_fallback is True
    assert resp.provider == "local_adapter"
    assert "not configured" in (resp.error or "").lower()
