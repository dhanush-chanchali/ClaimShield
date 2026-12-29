"""Per-1M-token pricing catalog and cost estimation utilities."""

from __future__ import annotations

# Rates in USD per 1,000,000 tokens: (input_usd_per_1m, output_usd_per_1m)
MODEL_PRICING_PER_1M_USD: dict[str, tuple[float, float]] = {
    # Google Gemini hosted models
    "gemini-2.5-flash": (0.15, 0.60),
    "gemini-2.0-flash": (0.10, 0.40),
    "gemini-2.5-pro": (1.25, 10.00),
    # OpenAI hosted models
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    # Groq hosted open-weight models
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
}

DEFAULT_HOSTED_RATE_PER_1M_USD: tuple[float, float] = (0.20, 0.80)


def estimate_tokens_fallback(text: str) -> int:
    """Fallback token estimator (~4 UTF-8 bytes per token) when API omits usage metadata."""
    if not text:
        return 0
    byte_len = len(text.encode("utf-8"))
    return max(1, (byte_len + 3) // 4)


def estimate_cost_usd(
    provider: str,
    model: str,
    tokens_in: int,
    tokens_out: int,
) -> float:
    """Compute estimated USD API cost for a single LLM invocation.

    Local inference providers (`ollama`, `heuristic`) incur $0.00 marginal API cost.
    """
    normalized_provider = provider.strip().lower()
    if normalized_provider in {"ollama", "heuristic"}:
        return 0.0

    normalized_model = model.strip().lower()
    in_rate, out_rate = MODEL_PRICING_PER_1M_USD.get(
        normalized_model, DEFAULT_HOSTED_RATE_PER_1M_USD
    )
    cost = (tokens_in / 1_000_000.0) * in_rate + (tokens_out / 1_000_000.0) * out_rate
    return round(cost, 8)
