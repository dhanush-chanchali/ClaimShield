"""Unit tests for ClaimShield's provider-agnostic LLMClient and MongoDB/JSONL CallLogger."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from pymongo.errors import ConnectionFailure

from services.model_service import (
    CallLogger,
    LLMClient,
    LLMConfig,
    LLMProviderError,
    estimate_cost_usd,
)

REQUIRED_LOG_FIELDS = {
    "tokens_in",
    "tokens_out",
    "latency_ms",
    "estimated_cost_usd",
    "provider",
    "model",
    "timestamp",
}


class FakeMongoCollection:
    """In-memory stand-in for `pymongo.collection.Collection`."""

    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.inserted: list[dict[str, Any]] = []

    def insert_one(self, doc: dict[str, Any]) -> None:
        if self.should_fail:
            raise ConnectionFailure("Simulated MongoDB outage")
        self.inserted.append(doc)


def test_gemini_hosted_provider_and_mongodb_logging(tmp_path: Path) -> None:
    fake_mongo = FakeMongoCollection()
    logger = CallLogger(
        fallback_log_path=tmp_path / "fallback.jsonl",
        mongo_collection=fake_mongo,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert "generativelanguage.googleapis.com" in str(request.url)
        assert request.url.params.get("key") == "test-gemini-key"
        body = json.loads(request.content.decode("utf-8"))
        assert "systemInstruction" in body
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": "DECISION: APPROVE\nDEDUCTION_INR: 0"}]
                        }
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": 120,
                    "candidatesTokenCount": 30,
                },
            },
        )

    cfg = LLMConfig(
        provider="gemini",
        model="gemini-2.5-flash",
        gemini_api_key="test-gemini-key",
    )
    client = LLMClient(
        config=cfg,
        logger=logger,
        transport=httpx.MockTransport(handler),
    )

    resp = client.chat(
        messages=[
            {"role": "system", "content": "Audit strictly."},
            {"role": "user", "content": "Is ICU covered?"},
        ]
    )

    assert "DECISION: APPROVE" in resp.content
    assert resp.tokens_in == 120
    assert resp.tokens_out == 30
    assert resp.estimated_cost_usd > 0.0
    assert resp.log_sink == "mongodb"

    assert len(fake_mongo.inserted) == 1
    logged = fake_mongo.inserted[0]
    assert REQUIRED_LOG_FIELDS.issubset(logged.keys())
    assert logged["provider"] == "gemini"
    assert logged["model"] == "gemini-2.5-flash"


def test_ollama_local_provider_and_offline_jsonl_fallback(tmp_path: Path) -> None:
    failing_mongo = FakeMongoCollection(should_fail=True)
    fallback_file = tmp_path / "llm_calls.jsonl"
    logger = CallLogger(
        fallback_log_path=fallback_file,
        mongo_collection=failing_mongo,
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "http://localhost:11434/api/chat"
        return httpx.Response(
            200,
            json={
                "message": {"role": "assistant", "content": "DECISION: PARTIAL_DEDUCTION"},
                "prompt_eval_count": 210,
                "eval_count": 45,
            },
        )

    cfg = LLMConfig(
        provider="ollama",
        model="llama3.2:3b",
        ollama_base_url="http://localhost:11434",
    )
    client = LLMClient(
        config=cfg,
        logger=logger,
        transport=httpx.MockTransport(handler),
    )

    resp = client.chat(messages=[{"role": "user", "content": "Audit room rent"}])
    assert resp.provider == "ollama"
    assert resp.estimated_cost_usd == 0.0
    assert resp.log_sink == "jsonl_fallback"

    lines = fallback_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert REQUIRED_LOG_FIELDS.issubset(record.keys())
    assert record["tokens_in"] == 210
    assert record["tokens_out"] == 45
    assert record["estimated_cost_usd"] == 0.0


def test_transient_retry_on_429_and_timeout(tmp_path: Path) -> None:
    call_counter = {"count": 0}
    slept_delays: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        call_counter["count"] += 1
        if call_counter["count"] == 1:
            raise httpx.ReadTimeout("Simulated timeout", request=request)
        if call_counter["count"] == 2:
            return httpx.Response(429, text="Rate limit exceeded")
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": "DECISION: REQUEST_DOCS"}}],
                "usage": {"prompt_tokens": 90, "completion_tokens": 20},
            },
        )

    cfg = LLMConfig(
        provider="groq",
        model="llama-3.3-70b-versatile",
        groq_api_key="gsk_test_key",
        max_retries=3,
        retry_base_delay_seconds=0.25,
    )
    logger = CallLogger(fallback_log_path=tmp_path / "retry_calls.jsonl")
    client = LLMClient(
        config=cfg,
        logger=logger,
        transport=httpx.MockTransport(handler),
        sleep_fn=slept_delays.append,
    )

    resp = client.chat(messages=[{"role": "user", "content": "Check FIR doc"}])
    assert resp.content == "DECISION: REQUEST_DOCS"
    assert resp.attempts == 3
    assert call_counter["count"] == 3
    assert slept_delays == [0.25, 0.5]


def test_non_retryable_401_fails_immediately_and_logs_error(tmp_path: Path) -> None:
    call_counter = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        _ = request
        call_counter["count"] += 1
        return httpx.Response(401, text="Invalid API key")

    fallback_file = tmp_path / "err_calls.jsonl"
    cfg = LLMConfig(
        provider="openai",
        model="gpt-4o-mini",
        openai_api_key="bad-key",
        max_retries=3,
    )
    client = LLMClient(
        config=cfg,
        logger=CallLogger(fallback_log_path=fallback_file),
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    )

    with pytest.raises(LLMProviderError) as exc_info:
        client.chat(messages=[{"role": "user", "content": "Hello"}])

    assert exc_info.value.status_code == 401
    assert call_counter["count"] == 1
    error_log = json.loads(fallback_file.read_text(encoding="utf-8").splitlines()[0])
    assert error_log["status"] == "error"


def test_pricing_calculator() -> None:
    assert estimate_cost_usd("ollama", "llama3.2:3b", 10_000, 2_000) == 0.0
    flash_cost = estimate_cost_usd("gemini", "gemini-2.5-flash", 1_000_000, 1_000_000)
    assert flash_cost == pytest.approx(0.75)
