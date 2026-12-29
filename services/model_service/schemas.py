"""Typed schemas for ClaimShield's provider-agnostic LLM service."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field

ProviderName = Literal["gemini", "openai", "groq", "ollama", "heuristic"]


class ChatMessage(BaseModel):
    """Single conversation turn passed to an LLM provider."""

    role: Literal["system", "user", "assistant"]
    content: str


class LLMRequest(BaseModel):
    """Provider-agnostic generation request."""

    messages: list[ChatMessage] = Field(..., min_length=1)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    top_p: float | None = Field(default=None, gt=0.0, le=1.0)
    top_k: int | None = Field(default=None, ge=1, le=500)
    max_tokens: int = Field(default=512, ge=1, le=8192)


class CallLogRecord(BaseModel):
    """Structured telemetry record persisted to MongoDB (or JSONL fallback)."""

    tokens_in: int = Field(..., ge=0)
    tokens_out: int = Field(..., ge=0)
    latency_ms: float = Field(..., ge=0.0)
    estimated_cost_usd: float = Field(..., ge=0.0)
    provider: str
    model: str
    timestamp: str = Field(
        default_factory=lambda: datetime.now(UTC).isoformat()
    )
    status: Literal["success", "error"] = "success"
    attempts: int = Field(default=1, ge=1)
    error_message: str | None = None


class LLMResponse(BaseModel):
    """Normalized LLM output returned to ClaimShield services."""

    content: str
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: float
    estimated_cost_usd: float
    attempts: int = 1
    log_sink: Literal["mongodb", "jsonl_fallback"] = "jsonl_fallback"
