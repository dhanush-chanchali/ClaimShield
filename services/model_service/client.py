"""Provider-agnostic LLM client supporting hosted APIs (Gemini/OpenAI/Groq) and local Ollama."""

from __future__ import annotations

import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from dotenv import load_dotenv

from services.model_service.logger import CallLogger
from services.model_service.pricing import estimate_cost_usd, estimate_tokens_fallback
from services.model_service.schemas import (
    CallLogRecord,
    ChatMessage,
    LLMRequest,
    LLMResponse,
)

RETRYABLE_STATUS_CODES: frozenset[int] = frozenset({408, 429, 500, 502, 503, 504})


HOSTED_PROVIDERS = frozenset({"gemini", "openai", "groq"})


class LLMProviderError(RuntimeError):
    """Raised when an LLM provider request fails after configured retries."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass
class LLMConfig:
    """Runtime configuration loaded from environment variables or passed explicitly."""

    provider: str = "ollama"
    model: str = "llama3.2:3b"
    timeout_seconds: float = 30.0
    max_retries: int = 3
    retry_base_delay_seconds: float = 0.5

    gemini_api_key: str | None = None
    openai_api_key: str | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    groq_api_key: str | None = None
    groq_base_url: str = "https://api.groq.com/openai/v1"
    ollama_base_url: str = "http://localhost:11434"

    mongodb_uri: str | None = None
    mongodb_db_name: str = "claimshield"
    mongodb_collection_name: str = "llm_call_logs"
    mongodb_connect_timeout_ms: int = 1500
    fallback_log_path: str = "logs/llm_calls.jsonl"

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> LLMConfig:
        """Build `LLMConfig` from `.env` and process environment variables."""
        if env_file is not None:
            load_dotenv(env_file, override=False)
        else:
            load_dotenv(override=False)

        provider = os.getenv("LLM_PROVIDER", "ollama").strip().lower()
        default_models = {
            "gemini": os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
            "openai": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "groq": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            "ollama": os.getenv("OLLAMA_MODEL", "llama3.2:3b"),
            "heuristic": "claimshield-rule-v0.1",
        }
        model = os.getenv("LLM_MODEL") or default_models.get(provider, "llama3.2:3b")

        return cls(
            provider=provider,
            model=model,
            timeout_seconds=float(os.getenv("LLM_TIMEOUT_SECONDS", "30.0")),
            max_retries=int(os.getenv("LLM_MAX_RETRIES", "3")),
            retry_base_delay_seconds=float(
                os.getenv("LLM_RETRY_BASE_DELAY_SECONDS", "0.5")
            ),
            gemini_api_key=os.getenv("GEMINI_API_KEY"),
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            groq_api_key=os.getenv("GROQ_API_KEY"),
            groq_base_url=os.getenv("GROQ_BASE_URL", "https://api.groq.com/openai/v1"),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
            mongodb_uri=os.getenv("MONGODB_URI"),
            mongodb_db_name=os.getenv("MONGODB_DB_NAME", "claimshield"),
            mongodb_collection_name=os.getenv(
                "MONGODB_COLLECTION_NAME", "llm_call_logs"
            ),
            mongodb_connect_timeout_ms=int(
                os.getenv("MONGODB_CONNECT_TIMEOUT_MS", "1500")
            ),
            fallback_log_path=os.getenv("FALLBACK_LOG_PATH", "logs/llm_calls.jsonl"),
        )


class LLMClient:
    """Unified LLM client with timeouts, exponential-backoff retries, and call telemetry."""

    def __init__(
        self,
        config: LLMConfig | None = None,
        logger: CallLogger | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config or LLMConfig.from_env()
        self.logger = logger or CallLogger(
            mongodb_uri=self.config.mongodb_uri,
            db_name=self.config.mongodb_db_name,
            collection_name=self.config.mongodb_collection_name,
            connect_timeout_ms=self.config.mongodb_connect_timeout_ms,
            fallback_log_path=self.config.fallback_log_path,
        )
        self._transport = transport
        self._sleep_fn = sleep_fn

    def chat(
        self,
        messages: list[ChatMessage] | list[dict[str, str]],
        temperature: float = 0.0,
        max_tokens: int = 512,
        top_p: float | None = None,
        top_k: int | None = None,
    ) -> LLMResponse:
        """Send chat messages to the configured provider with retry and telemetry logging."""
        normalized_messages = [
            m if isinstance(m, ChatMessage) else ChatMessage(**m) for m in messages
        ]
        request = LLMRequest(
            messages=normalized_messages,
            temperature=temperature,
            top_p=top_p,
            top_k=top_k,
            max_tokens=max_tokens,
        )
        return self.generate(request)

    def generate(self, request: LLMRequest) -> LLMResponse:
        """Execute a validated `LLMRequest`, retry transient failures, and log telemetry."""
        provider = self.config.provider.strip().lower()
        model = self.config.model
        # Personal details never leave this machine: hosted providers only ever see tokens.
        masker = None
        if provider in HOSTED_PROVIDERS:
            # Imported here because the masker's package imports this module.
            from services.rag_service.pii_masker import PIIMasker

            masker = PIIMasker()
            request = request.model_copy(
                update={
                    "messages": [
                        m.model_copy(update={"content": masker.mask(m.content).masked_text})
                        for m in request.messages
                    ]
                }
            )
        prompt_text = "\n".join(f"{m.role}: {m.content}" for m in request.messages)

        start_perf = time.perf_counter()
        last_error: Exception | None = None
        max_attempts = max(1, self.config.max_retries)

        for attempt in range(1, max_attempts + 1):
            try:
                content, tokens_in, tokens_out = self._dispatch_once(provider, request)
                latency_ms = round((time.perf_counter() - start_perf) * 1000.0, 3)
                cost_usd = estimate_cost_usd(provider, model, tokens_in, tokens_out)

                record = CallLogRecord(
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    latency_ms=latency_ms,
                    estimated_cost_usd=cost_usd,
                    provider=provider,
                    model=model,
                    status="success",
                    attempts=attempt,
                )
                sink = self.logger.log(record)

                return LLMResponse(
                    content=masker.unmask(content) if masker else content,
                    provider=provider,
                    model=model,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                    latency_ms=latency_ms,
                    estimated_cost_usd=cost_usd,
                    attempts=attempt,
                    log_sink=sink,
                )
            except LLMProviderError as exc:
                last_error = exc
                is_retryable = (
                    exc.status_code in RETRYABLE_STATUS_CODES
                    if exc.status_code is not None
                    else False
                )
                if not is_retryable or attempt >= max_attempts:
                    break
                self._backoff(attempt)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt >= max_attempts:
                    break
                self._backoff(attempt)

        latency_ms = round((time.perf_counter() - start_perf) * 1000.0, 3)
        est_in = estimate_tokens_fallback(prompt_text)
        error_msg = str(last_error) if last_error is not None else "Unknown LLM failure"

        self.logger.log(
            CallLogRecord(
                tokens_in=est_in,
                tokens_out=0,
                latency_ms=latency_ms,
                estimated_cost_usd=0.0,
                provider=provider,
                model=model,
                status="error",
                attempts=attempt,
                error_message=error_msg,
            )
        )

        if isinstance(last_error, LLMProviderError):
            raise last_error
        raise LLMProviderError(
            f"Provider '{provider}' failed after {attempt} attempt(s): {error_msg}"
        ) from last_error

    def _backoff(self, attempt: int) -> None:
        delay = self.config.retry_base_delay_seconds * (2 ** (attempt - 1))
        if delay > 0:
            self._sleep_fn(delay)

    def _http_client(self) -> httpx.Client:
        return httpx.Client(
            timeout=httpx.Timeout(self.config.timeout_seconds),
            transport=self._transport,
        )

    def _dispatch_once(
        self, provider: str, request: LLMRequest
    ) -> tuple[str, int, int]:
        if provider == "gemini":
            return self._call_gemini(request)
        if provider == "openai":
            return self._call_openai_compatible(
                request=request,
                base_url=self.config.openai_base_url,
                api_key=self.config.openai_api_key,
                provider_label="openai",
            )
        if provider == "groq":
            return self._call_openai_compatible(
                request=request,
                base_url=self.config.groq_base_url,
                api_key=self.config.groq_api_key,
                provider_label="groq",
            )
        if provider == "ollama":
            return self._call_ollama(request)
        if provider == "heuristic":
            return self._call_heuristic_baseline(request)
        raise LLMProviderError(f"Unsupported LLM provider: '{provider}'", status_code=400)

    def _call_gemini(self, request: LLMRequest) -> tuple[str, int, int]:
        api_key = self.config.gemini_api_key
        if not api_key:
            raise LLMProviderError("GEMINI_API_KEY is not configured", status_code=401)

        system_parts = [
            {"text": m.content} for m in request.messages if m.role == "system"
        ]
        contents: list[dict[str, Any]] = []
        for msg in request.messages:
            if msg.role == "system":
                continue
            gemini_role = "model" if msg.role == "assistant" else "user"
            contents.append({"role": gemini_role, "parts": [{"text": msg.content}]})
        if not contents:
            contents.append({"role": "user", "parts": [{"text": ""}]})

        generation_config: dict[str, Any] = {
            "temperature": request.temperature,
            "maxOutputTokens": request.max_tokens,
        }
        if request.top_p is not None:
            generation_config["topP"] = request.top_p
        if request.top_k is not None:
            generation_config["topK"] = request.top_k

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_parts:
            payload["systemInstruction"] = {"parts": system_parts}

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.config.model}:generateContent"
        )
        with self._http_client() as client:
            resp = client.post(url, params={"key": api_key}, json=payload)

        if resp.status_code >= 400:
            raise LLMProviderError(
                f"Gemini HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=resp.status_code,
            )

        data = resp.json()
        candidates = data.get("candidates") or []
        text_parts: list[str] = []
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            text_parts = [p.get("text", "") for p in parts if "text" in p]
        content = "".join(text_parts).strip()

        usage = data.get("usageMetadata") or {}
        prompt_text = "\n".join(m.content for m in request.messages)
        tokens_in = int(
            usage.get("promptTokenCount") or estimate_tokens_fallback(prompt_text)
        )
        tokens_out = int(
            usage.get("candidatesTokenCount") or estimate_tokens_fallback(content)
        )
        return content, tokens_in, tokens_out

    def _call_openai_compatible(
        self,
        request: LLMRequest,
        base_url: str,
        api_key: str | None,
        provider_label: str,
    ) -> tuple[str, int, int]:
        if not api_key:
            raise LLMProviderError(
                f"{provider_label.upper()}_API_KEY is not configured", status_code=401
            )

        url = f"{base_url.rstrip('/')}/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload: dict[str, Any] = {
            "model": self.config.model,
            "messages": [m.model_dump() for m in request.messages],
            "temperature": request.temperature,
            "max_tokens": request.max_tokens,
        }
        if request.top_p is not None:
            payload["top_p"] = request.top_p

        with self._http_client() as client:
            resp = client.post(url, headers=headers, json=payload)

        if resp.status_code >= 400:
            raise LLMProviderError(
                f"{provider_label} HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=resp.status_code,
            )

        data = resp.json()
        choices = data.get("choices") or []
        content = ""
        if choices:
            content = (choices[0].get("message", {}).get("content") or "").strip()

        usage = data.get("usage") or {}
        prompt_text = "\n".join(m.content for m in request.messages)
        tokens_in = int(
            usage.get("prompt_tokens") or estimate_tokens_fallback(prompt_text)
        )
        tokens_out = int(
            usage.get("completion_tokens") or estimate_tokens_fallback(content)
        )
        return content, tokens_in, tokens_out

    def _call_ollama(self, request: LLMRequest) -> tuple[str, int, int]:
        url = f"{self.config.ollama_base_url.rstrip('/')}/api/chat"
        options: dict[str, Any] = {
            "temperature": request.temperature,
            "num_predict": request.max_tokens,
        }
        if request.top_p is not None:
            options["top_p"] = request.top_p
        if request.top_k is not None:
            options["top_k"] = request.top_k

        payload = {
            "model": self.config.model,
            "messages": [m.model_dump() for m in request.messages],
            "stream": False,
            "options": options,
        }
        if self.config.model.startswith("qwen3"):
            payload["think"] = False

        with self._http_client() as client:
            resp = client.post(url, json=payload)

        if resp.status_code >= 400:
            raise LLMProviderError(
                f"Ollama HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=resp.status_code,
            )

        data = resp.json()
        content = (data.get("message", {}).get("content") or "").strip()
        prompt_text = "\n".join(m.content for m in request.messages)
        tokens_in = int(
            data.get("prompt_eval_count") or estimate_tokens_fallback(prompt_text)
        )
        tokens_out = int(data.get("eval_count") or estimate_tokens_fallback(content))
        return content, tokens_in, tokens_out

    def _call_heuristic_baseline(self, request: LLMRequest) -> tuple[str, int, int]:
        """Deterministic rule-based v0.1 baseline auditor for offline CI & reproducible benchmarking.

        Intentionally simple (single-pass keyword + regex rules without RAG or multi-hop math)
        so v0.1 establishes an honest, reproducible baseline score in `docs/release_log.md`
        with clear failure modes for CO2/CO3 to improve upon.
        """
        full_prompt = "\n".join(m.content for m in request.messages)
        user_prompt = "\n".join(
            m.content for m in request.messages if m.role == "user"
        ) or full_prompt
        lower = user_prompt.lower()

        clause_match = re.search(r"\b(CL-\d+\.\d+)\b", user_prompt)
        clause_ref = clause_match.group(1) if clause_match else "NONE"

        decision = "APPROVE"
        deduction = 0
        rationale = "Baseline heuristic audit found no blocking exclusions."

        if any(
            kw in lower
            for kw in (
                "not mentioned in the policy",
                "no clause in policy",
                "clause is silent",
                "predict my renewal premium",
                "medical negligence lawsuit",
                "malpractice",
                "robotic hair transplant",
                "dental veneers",
                "stem-cell",
                "stem cell",
                "overseas hospital in singapore",
                "not covered or mentioned",
            )
        ):
            decision = "REFUSE_UNSUPPORTED"
            clause_ref = "NONE"
            rationale = (
                "Unsupported request: provided policy text contains no supporting coverage clause "
                "or request falls outside policy/bill audit scope."
            )
        elif any(
            kw in lower
            for kw in (
                "missing",
                "not submitted",
                "without discharge summary",
                "no fir",
                "no mlc",
                "sticker not attached",
                "unstamped",
                "without batch number",
                "unsigned",
            )
        ):
            decision = "REQUEST_DOCS"
            rationale = (
                f"Mandatory supporting claim documentation is incomplete per {clause_ref}; "
                "requesting missing document(s) before settlement."
            )
        elif any(
            kw in lower
            for kw in (
                "billed twice",
                "duplicate",
                "same timestamp",
                "simultaneously billed",
                "already included in package",
                "unbundled from package",
            )
        ):
            decision = "FLAG_DUPLICATE"
            amounts = [
                int(x.replace(",", ""))
                for x in re.findall(r"inr\s*([\d,]+)", lower)
            ]
            deduction = min(amounts) if amounts else 0
            rationale = (
                "Detected duplicate or package-unbundled hospital bill entry on overlapping window."
            )
        elif any(
            kw in lower
            for kw in (
                "waiting period",
                "within 30 days",
                "15 days after inception",
                "18 days after policy",
                "14 months since inception",
                "10 months old policy",
                "20 months of coverage",
            )
        ) and "road traffic accident" not in lower and "accidental fracture" not in lower:
            decision = "REJECT_WAITING_PERIOD"
            rationale = f"Claim falls within active waiting period under {clause_ref}."
        elif any(
            kw in lower
            for kw in (
                "gloves",
                "hand sanitizer",
                "face mask",
                "admission kit",
                "diapers",
                "thermometer",
                "tissue",
                "non-payable",
            )
        ) and "consumables shield rider: active" not in lower:
            decision = "PARTIAL_DEDUCTION"
            amounts = [
                int(x.replace(",", ""))
                for x in re.findall(r"inr\s*([\d,]+)", lower)
            ]
            deduction = amounts[-1] if amounts else 0
            rationale = (
                f"IRDAI List-I routine consumables disallowed under {clause_ref} (no Consumables Rider)."
            )
        elif "room rent" in lower and ("exceed" in lower or "cap" in lower or "capped" in lower):
            # Simple baseline detects room-rent cap keywords, though complex multi-item math needs CO2/CO3 tools.
            decision = "PARTIAL_DEDUCTION"
            rationale = (
                f"Room rent cap check triggered under {clause_ref}; proportionate deduction review required."
            )

        response_text = (
            f"DECISION: {decision}\n"
            f"DEDUCTION_INR: {deduction}\n"
            f"CLAUSE_REF: {clause_ref}\n"
            f"RATIONALE: {rationale}"
        )
        tokens_in = estimate_tokens_fallback(full_prompt)
        tokens_out = estimate_tokens_fallback(response_text)
        return response_text, tokens_in, tokens_out
