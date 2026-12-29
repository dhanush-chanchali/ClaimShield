# ADR 0001: Monorepo Layout & Provider-Agnostic LLM Client with Dual-Sink Telemetry

- **Status**: Accepted (Release v0.1 / CO1)
- **Date**: 2026-12-28
- **Course**: `25CS2207E`

## Context
ClaimShield audits health insurance policy wording against itemized Indian hospital bills. During development and evaluation:
1. Developers need to switch seamlessly between low-cost hosted APIs (Gemini Flash, GPT-4o-mini, Groq Llama-3.3) and zero-cost, privacy-preserving local inference (**Ollama**) without rewriting business logic.
2. Hospital bill data in production cannot leave on-prem infrastructure unless anonymized, whereas academic benchmarking requires comparing hosted models against local models.
3. Every LLM call must emit structured telemetry (`tokens_in`, `tokens_out`, `latency_ms`, `estimated_cost_usd`, `provider`, `model`, `timestamp`) to **MongoDB** for cost governance, while remaining resilient when MongoDB is offline on student laptops or CI runners.

## Decision
1. Adopt a single Python monorepo (`services/`, `evals/`, `mcp_server/`, `prompts/`, `data/sample/`, `infra/`, `docs/`).
2. Centralize all LLM invocations inside `services/model_service/` behind a unified `LLMClient` interface using `httpx` with bounded timeouts and exponential-backoff retries on transient errors (`429`, `5xx`, network timeouts).
3. Implement `CallLogger` with primary writes to **MongoDB** (`pymongo` with short server selection timeout) and automatic failover to an append-only local **JSONL** file (`logs/llm_calls.jsonl`).

## Consequences
- Zero vendor SDK lock-in; switching providers requires changing only `LLM_PROVIDER` in `.env`.
- Guaranteed telemetry persistence both in connected MongoDB deployments and offline CI environments.
