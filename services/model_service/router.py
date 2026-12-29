"""Learned Query & Item Router for ClaimShield (Release v0.5 / CO5).

Classifies each incoming audit request into one of three execution tiers:
1. `local_small_ft`  — Local small / LoRA fine-tuned model (simple tagging/summaries OR Privacy Mode)
2. `rag_pipeline`    — Grounded RAG pipeline with Chroma HNSW & `[Policy: p.X, §Y]` citations
3. `frontier_hosted` — Frontier hosted API + allow-listed Python tools (complex multi-clause disputes / appeals)

Loads pure-JSON serialized TF-IDF + engineered structural feature Logistic Regression weights
trained by `training/train_router.py` (zero unsafe pickle deserialization!).
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np

RouteTier = Literal["local_small_ft", "rag_pipeline", "frontier_hosted"]

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_ROUTER_ARTIFACT = ROOT_DIR / "training" / "artifacts" / "learned_router_v05.json"

# Estimated marginal API USD cost per single audit by tier (aligned with CO1 Tokenizer Lab)
TIER_ESTIMATED_COST_USD: dict[str, float] = {
    "local_small_ft": 0.0000,   # Local LoRA / Ollama inference -> $0.00 API egress
    "rag_pipeline": 0.001035,   # Flash-tier grounded RAG (4.5k in / 600 out @ $0.15/$0.60 per 1M)
    "frontier_hosted": 0.01725, # Frontier Pro multi-clause/appeal (4.5k in / 600 out @ $2.50/$10 per 1M)
}

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)?")


def extract_structural_features(query: str, bill_context: str = "") -> list[float]:
    """Compute 8 domain-informed numeric routing features (shared by trainer & runtime)."""
    combined = f"{query} {bill_context}".lower()
    q_lower = query.lower()

    inr_mentions = len(re.findall(r"\binr\s*[\d,]+", combined))
    clause_mentions = len(set(re.findall(r"\bcl-\d+\.\d+\b", combined)))
    has_appeal = 1.0 if any(
        kw in q_lower for kw in ("appeal", "letter", "draft", "grievance", "contesting", "disputing")
    ) else 0.0
    has_multi_clause = 1.0 if any(
        kw in combined for kw in ("multi-clause", "reconcile", "unbundled", "proportionate", "deluxe room", "suite room", "luxury room")
    ) else 0.0
    has_item_tag = 1.0 if any(
        kw in q_lower for kw in ("tag payability", "classify payability", "bill item", "summarize", "summary")
    ) else 0.0
    has_policy_lookup = 1.0 if any(
        kw in q_lower for kw in ("waiting period", "documentation", "discharge summary", "mlc", "fir", "lookup", "duplicate", "overseas", "hair transplant", "icu")
    ) else 0.0
    has_non_payable_kw = 1.0 if any(
        kw in combined for kw in ("gloves", "sanitizer", "diapers", "admission kit", "titanium", "stent", "shoe covers", "tissue rolls")
    ) else 0.0
    norm_len = min(len(combined) / 400.0, 2.0)

    return [
        float(min(inr_mentions, 6)) / 6.0,
        float(min(clause_mentions, 4)) / 4.0,
        has_appeal,
        has_multi_clause,
        has_item_tag,
        has_policy_lookup,
        has_non_payable_kw,
        norm_len,
    ]


@dataclass(frozen=True)
class RouteDecision:
    """Structured routing verdict emitted by `LearnedRouter.route()`."""

    target_tier: RouteTier
    raw_predicted_tier: RouteTier
    confidence: float
    probabilities: dict[str, float]
    privacy_override: bool
    estimated_cost_usd: float
    reason: str


class LearnedRouter:
    """Lightweight, deterministic linear router trained on synthetic ClaimShield workloads."""

    def __init__(self, artifact_path: str | Path = DEFAULT_ROUTER_ARTIFACT) -> None:
        path = Path(artifact_path)
        payload: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        self.classes: list[str] = list(payload["classes"])
        self.vocab: dict[str, int] = dict(payload["vocab"])
        self.idf: np.ndarray = np.array(payload["idf"], dtype=np.float64)
        self.coef: np.ndarray = np.array(payload["coef"], dtype=np.float64)
        self.intercept: np.ndarray = np.array(payload["intercept"], dtype=np.float64)
        self.num_structural_features = int(payload["num_structural_features"])
        self.model_version = str(payload.get("version", "v0.5"))

    def _featurize(self, query: str, bill_context: str = "") -> np.ndarray:
        text = f"{query} {bill_context}".lower()
        tokens = _TOKEN_RE.findall(text)
        ngrams = list(tokens) + [
            f"{tokens[i]} {tokens[i + 1]}" for i in range(len(tokens) - 1)
        ]

        tfidf = np.zeros(len(self.vocab), dtype=np.float64)
        for ng in ngrams:
            idx = self.vocab.get(ng)
            if idx is not None:
                tfidf[idx] += 1.0

        # Sublinear TF * IDF + L2 normalization (matches sklearn TfidfVectorizer)
        nz = tfidf > 0
        tfidf[nz] = (1.0 + np.log(tfidf[nz])) * self.idf[nz]
        norm = float(np.linalg.norm(tfidf))
        if norm > 0.0:
            tfidf /= norm

        struct = np.array(
            extract_structural_features(query, bill_context), dtype=np.float64
        )
        return np.concatenate([tfidf, struct])

    def route(
        self,
        query: str,
        bill_context: str = "",
        privacy_mode: bool = False,
    ) -> RouteDecision:
        """Predict optimal execution tier, honoring strict local-only Privacy Mode."""
        feats = self._featurize(query, bill_context)
        logits = self.coef @ feats + self.intercept
        shifted = logits - np.max(logits)
        exp_l = np.exp(shifted)
        probs_arr = exp_l / np.sum(exp_l)

        prob_map = {
            cls: round(float(probs_arr[idx]), 4)
            for idx, cls in enumerate(self.classes)
        }
        best_idx = int(np.argmax(probs_arr))
        raw_tier: RouteTier = self.classes[best_idx]  # type: ignore[assignment]
        confidence = round(float(probs_arr[best_idx]), 4)

        if privacy_mode and raw_tier == "frontier_hosted":
            return RouteDecision(
                target_tier="local_small_ft",
                raw_predicted_tier=raw_tier,
                confidence=confidence,
                probabilities=prob_map,
                privacy_override=True,
                estimated_cost_usd=TIER_ESTIMATED_COST_USD["local_small_ft"],
                reason=(
                    f"Privacy Mode active: overrode cloud '{raw_tier}' (p={confidence:.2f}) "
                    "to zero-egress 'local_small_ft'."
                ),
            )

        if privacy_mode and raw_tier == "rag_pipeline":
            return RouteDecision(
                target_tier="local_small_ft",
                raw_predicted_tier=raw_tier,
                confidence=confidence,
                probabilities=prob_map,
                privacy_override=True,
                estimated_cost_usd=TIER_ESTIMATED_COST_USD["local_small_ft"],
                reason=(
                    f"Privacy Mode active: routed '{raw_tier}' locally to 'local_small_ft' "
                    "(zero cloud API egress)."
                ),
            )

        tier_reasons = {
            "local_small_ft": "Simple item tagging / payability check handled locally at $0 API cost.",
            "rag_pipeline": "Standard policy clause verification routed to grounded Chroma HNSW RAG.",
            "frontier_hosted": "Complex multi-clause dispute or appeal letter routed to Frontier API + Python tools.",
        }
        return RouteDecision(
            target_tier=raw_tier,
            raw_predicted_tier=raw_tier,
            confidence=confidence,
            probabilities=prob_map,
            privacy_override=False,
            estimated_cost_usd=TIER_ESTIMATED_COST_USD[raw_tier],
            reason=f"{tier_reasons[raw_tier]} (confidence={confidence:.2f})",
        )


def compute_entropy(probabilities: dict[str, float]) -> float:
    """Compute Shannon entropy (nats) of routing probabilities for uncertainty monitoring."""
    return round(
        -sum(p * math.log(max(p, 1e-12)) for p in probabilities.values() if p > 0.0),
        4,
    )
