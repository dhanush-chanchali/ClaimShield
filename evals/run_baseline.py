"""Baseline Evaluator for ClaimShield Release v0.1 (CO1).

Runs the 35-item synthetic policy + hospital bill Golden Set (`evals/golden_set.json`)
against `services.model_service.LLMClient`, computes overall and per-category accuracy
metrics, and records the `v0.1` scorecard in `docs/release_log.md`.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from services.model_service import ChatMessage, LLMClient, LLMConfig

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_GOLDEN_SET_PATH = ROOT_DIR / "evals" / "golden_set.json"
DEFAULT_SYSTEM_PROMPT_PATH = ROOT_DIR / "prompts" / "system_auditor_v1.md"
DEFAULT_RELEASE_LOG_PATH = ROOT_DIR / "docs" / "release_log.md"

VALID_DECISIONS: frozenset[str] = frozenset(
    {
        "APPROVE",
        "PARTIAL_DEDUCTION",
        "FLAG_DUPLICATE",
        "REQUEST_DOCS",
        "REJECT_WAITING_PERIOD",
        "REFUSE_UNSUPPORTED",
    }
)


@dataclass(frozen=True)
class ItemEvalResult:
    """Evaluation outcome for one Golden Set Q&A item."""

    item_id: str
    category: str
    expected_decision: str
    predicted_decision: str
    decision_correct: bool
    expected_deduction_inr: int
    predicted_deduction_inr: int
    deduction_exact: bool
    expected_clause_ref: str
    predicted_clause_ref: str
    clause_correct: bool
    keyword_hit_ratio: float
    latency_ms: float
    cost_usd: float


@dataclass(frozen=True)
class BaselineSummary:
    """Aggregated v0.1 evaluation summary across all 35 Golden Set items."""

    release_tag: str
    provider: str
    model: str
    evaluated_at_utc: str
    total_items: int
    decision_accuracy_pct: float
    clause_accuracy_pct: float
    deduction_exact_pct: float
    refusal_precision_pct: float
    refusal_recall_pct: float
    avg_keyword_coverage_pct: float
    avg_latency_ms: float
    total_cost_usd: float
    per_category: dict[str, dict[str, float]]
    results: list[ItemEvalResult]


def load_golden_set(path: str | Path = DEFAULT_GOLDEN_SET_PATH) -> dict[str, Any]:
    """Load and return the Golden Set JSON payload."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_structured_output(raw_text: str) -> tuple[str, int, str]:
    """Parse `DECISION`, `DEDUCTION_INR`, and `CLAUSE_REF` from model output."""
    decision = "UNKNOWN"
    dec_match = re.search(
        r"(?:DECISION|Decision)\s*[:\-]\s*\*?\*?([A-Z_]+)",
        raw_text,
    )
    if dec_match and dec_match.group(1).upper() in VALID_DECISIONS:
        decision = dec_match.group(1).upper()
    else:
        for candidate in VALID_DECISIONS:
            if candidate in raw_text.upper():
                decision = candidate
                break

    deduction_inr = 0
    ded_match = re.search(
        r"(?:DEDUCTION_INR|Disallowed\s*/\s*Deducted\s*Amount[^:\n]*|DEDUCTION)\s*[:\-]\s*(?:INR\s*)?([\d,]+)",
        raw_text,
        flags=re.IGNORECASE,
    )
    if ded_match:
        deduction_inr = int(ded_match.group(1).replace(",", ""))

    clause_ref = "NONE"
    cl_match = re.search(r"\b(CL-\d+\.\d+)\b", raw_text.upper())
    if cl_match and decision != "REFUSE_UNSUPPORTED":
        clause_ref = cl_match.group(1)

    return decision, deduction_inr, clause_ref


def evaluate_golden_set(
    client: LLMClient,
    golden_path: str | Path = DEFAULT_GOLDEN_SET_PATH,
    system_prompt_path: str | Path = DEFAULT_SYSTEM_PROMPT_PATH,
) -> BaselineSummary:
    """Run all Golden Set items through `client` and compute v0.1 accuracy metrics."""
    dataset = load_golden_set(golden_path)
    items: list[dict[str, Any]] = dataset["items"]
    base_system_prompt = Path(system_prompt_path).read_text(encoding="utf-8")
    system_instruction = (
        f"{base_system_prompt}\n\n"
        "Format every response using exact lines:\n"
        "DECISION: <APPROVE|PARTIAL_DEDUCTION|FLAG_DUPLICATE|REQUEST_DOCS|REJECT_WAITING_PERIOD|REFUSE_UNSUPPORTED>\n"
        "DEDUCTION_INR: <integer>\n"
        "CLAUSE_REF: <CL-X.Y or NONE>\n"
        "RATIONALE: <concise audit explanation>"
    )

    results: list[ItemEvalResult] = []
    for item in items:
        user_prompt = (
            f"Policy Context:\n{item['policy_context']}\n\n"
            f"Hospital Bill Context:\n{item['bill_context']}\n\n"
            f"Audit Question:\n{item['question']}"
        )
        resp = client.chat(
            messages=[
                ChatMessage(role="system", content=system_instruction),
                ChatMessage(role="user", content=user_prompt),
            ],
            temperature=0.0,
            max_tokens=300,
        )

        pred_decision, pred_deduction, pred_clause = parse_structured_output(
            resp.content
        )
        exp_decision = item["expected_decision"]
        exp_deduction = int(item["expected_deduction_inr"])
        exp_clause = item["expected_clause_ref"]

        req_keywords: list[str] = item.get("required_keywords", [])
        if req_keywords:
            lower_content = resp.content.lower()
            hits = sum(1 for kw in req_keywords if kw.lower() in lower_content)
            kw_ratio = hits / len(req_keywords)
        else:
            kw_ratio = 1.0

        results.append(
            ItemEvalResult(
                item_id=item["id"],
                category=item["category"],
                expected_decision=exp_decision,
                predicted_decision=pred_decision,
                decision_correct=(pred_decision == exp_decision),
                expected_deduction_inr=exp_deduction,
                predicted_deduction_inr=pred_deduction,
                deduction_exact=(abs(pred_deduction - exp_deduction) <= 5),
                expected_clause_ref=exp_clause,
                predicted_clause_ref=pred_clause,
                clause_correct=(pred_clause == exp_clause),
                keyword_hit_ratio=kw_ratio,
                latency_ms=resp.latency_ms,
                cost_usd=resp.estimated_cost_usd,
            )
        )

    n = max(1, len(results))
    decision_acc = round(100.0 * sum(r.decision_correct for r in results) / n, 2)
    clause_acc = round(100.0 * sum(r.clause_correct for r in results) / n, 2)
    deduction_acc = round(100.0 * sum(r.deduction_exact for r in results) / n, 2)
    kw_cov = round(100.0 * sum(r.keyword_hit_ratio for r in results) / n, 2)
    avg_lat = round(sum(r.latency_ms for r in results) / n, 3)
    tot_cost = round(sum(r.cost_usd for r in results), 6)

    # Unsupported-clause refusal precision & recall
    pred_refusals = [r for r in results if r.predicted_decision == "REFUSE_UNSUPPORTED"]
    actual_refusals = [
        r for r in results if r.expected_decision == "REFUSE_UNSUPPORTED"
    ]
    true_pos_refusals = [
        r
        for r in results
        if r.predicted_decision == "REFUSE_UNSUPPORTED"
        and r.expected_decision == "REFUSE_UNSUPPORTED"
    ]
    refusal_precision = (
        round(100.0 * len(true_pos_refusals) / len(pred_refusals), 2)
        if pred_refusals
        else 0.0
    )
    refusal_recall = (
        round(100.0 * len(true_pos_refusals) / len(actual_refusals), 2)
        if actual_refusals
        else 0.0
    )

    by_cat: dict[str, list[ItemEvalResult]] = defaultdict(list)
    for r in results:
        by_cat[r.category].append(r)

    per_category: dict[str, dict[str, float]] = {}
    for cat, cat_items in by_cat.items():
        cn = len(cat_items)
        per_category[cat] = {
            "count": float(cn),
            "decision_accuracy_pct": round(
                100.0 * sum(x.decision_correct for x in cat_items) / cn, 2
            ),
            "deduction_exact_pct": round(
                100.0 * sum(x.deduction_exact for x in cat_items) / cn, 2
            ),
            "clause_accuracy_pct": round(
                100.0 * sum(x.clause_correct for x in cat_items) / cn, 2
            ),
        }

    return BaselineSummary(
        release_tag="v0.1 (CO1)",
        provider=client.config.provider,
        model=client.config.model,
        evaluated_at_utc=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        total_items=len(results),
        decision_accuracy_pct=decision_acc,
        clause_accuracy_pct=clause_acc,
        deduction_exact_pct=deduction_acc,
        refusal_precision_pct=refusal_precision,
        refusal_recall_pct=refusal_recall,
        avg_keyword_coverage_pct=kw_cov,
        avg_latency_ms=avg_lat,
        total_cost_usd=tot_cost,
        per_category=per_category,
        results=results,
    )


def render_release_log_markdown(summary: BaselineSummary) -> str:
    """Render `docs/release_log.md` containing the v0.1 (CO1) Golden Set baseline scorecard."""
    lines: list[str] = [
        "# ClaimShield — Release & Evaluation Log",
        "",
        "Tracks quantitative evaluation progress on the 35-item synthetic Policy & Hospital Bill Golden Set (`evals/golden_set.json`) across course milestones (`25CS2207E`).",
        "",
        f"## Release `{summary.release_tag}` — Foundation Baseline",
        "",
        f"- **Evaluated Timestamp (UTC)**: `{summary.evaluated_at_utc}`",
        f"- **Provider / Model**: `{summary.provider}` / `{summary.model}`",
        f"- **Golden Set Size**: `{summary.total_items}` synthetic policy + bill Q&As (0% real PHI)",
        "",
        "### Overall `v0.1` Scorecard",
        "",
        "| Metric | v0.1 Baseline Score | Target (CO3/CO4) |",
        "|--------|--------------------:|-----------------:|",
        f"| **Decision Accuracy** | **{summary.decision_accuracy_pct:.2f}%** | >= 94.00% |",
        f"| **Clause Citation Accuracy** | **{summary.clause_accuracy_pct:.2f}%** | >= 92.00% |",
        f"| **Exact INR Deduction Match (±5 INR)** | **{summary.deduction_exact_pct:.2f}%** | >= 90.00% |",
        f"| **Unsupported-Clause Refusal Precision** | **{summary.refusal_precision_pct:.2f}%** | >= 95.00% |",
        f"| **Unsupported-Clause Refusal Recall** | **{summary.refusal_recall_pct:.2f}%** | >= 95.00% |",
        f"| **Rationale Keyword Coverage** | **{summary.avg_keyword_coverage_pct:.2f}%** | >= 90.00% |",
        f"| **Mean Call Latency** | `{summary.avg_latency_ms:.3f} ms` | < 1500.00 ms |",
        f"| **Total Eval Run API Cost** | `${summary.total_cost_usd:.6f}` | < $0.10 / run |",
        "",
        "### Per-Category Breakdown (`v0.1`)",
        "",
        "| Category | Items | Decision Acc | Exact INR Deduction | Clause Citation Acc |",
        "|----------|------:|-------------:|--------------------:|--------------------:|",
    ]

    for cat, metrics in summary.per_category.items():
        lines.append(
            f"| `{cat}` | {int(metrics['count'])} | "
            f"{metrics['decision_accuracy_pct']:.2f}% | "
            f"{metrics['deduction_exact_pct']:.2f}% | "
            f"{metrics['clause_accuracy_pct']:.2f}% |"
        )

    lines.extend(
        [
            "",
            "### `v0.1` Baseline Diagnosis & Roadmap to CO2–CO4",
            "",
            "1. **Multi-Step Room-Rent Proportionate Arithmetic**: Single-pass `v0.1` baseline logic flags room-rent clauses but misses exact rupee deductions when exempt items (pharmacy, implants, diagnostics, ICU) mix with associated medical charges. **CO3 Fix**: Wire deterministic `compute_proportionate_deduction` MCP tool.",
            "2. **Waiting-Period Continuity & Portability Exceptions**: Distinguishing fresh policy waiting periods from IRDAI portability credit requires structured date-delta extraction. **CO2/CO3 Fix**: Hybrid clause RAG + temporal eligibility verifier.",
            "3. **Hallucination Guardrail**: `unsupported_clause_refusal` items validate that ClaimShield abstains (`REFUSE_UNSUPPORTED`, `CLAUSE_REF: NONE`) whenever coverage is absent from retrieved policy clauses.",
            "",
        ]
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run ClaimShield v0.1 Golden Set baseline evaluation."
    )
    parser.add_argument(
        "--provider",
        default="heuristic",
        choices=["heuristic", "ollama", "gemini", "openai", "groq"],
        help="LLM provider to evaluate (defaults to deterministic offline 'heuristic' v0.1 baseline).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Optional model override for the chosen provider.",
    )
    parser.add_argument(
        "--output",
        default=str(DEFAULT_RELEASE_LOG_PATH),
        help="Path to write Markdown release scorecard (default: docs/release_log.md).",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Run evaluation and print summary without overwriting docs/release_log.md.",
    )
    args = parser.parse_args(argv)

    cfg = LLMConfig.from_env()
    cfg.provider = args.provider
    if args.model:
        cfg.model = args.model
    elif args.provider == "heuristic":
        cfg.model = "claimshield-rule-v0.1"

    client = LLMClient(config=cfg)
    summary = evaluate_golden_set(client=client)
    markdown = render_release_log_markdown(summary)

    if not args.check_only:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(markdown, encoding="utf-8")

    print(
        f"[ClaimShield {summary.release_tag}] Evaluated {summary.total_items} items "
        f"via {summary.provider}/{summary.model} -> "
        f"Decision Acc: {summary.decision_accuracy_pct:.2f}% | "
        f"Exact INR Deduction: {summary.deduction_exact_pct:.2f}% | "
        f"Clause Acc: {summary.clause_accuracy_pct:.2f}% | "
        f"Refusal Recall: {summary.refusal_recall_pct:.2f}%"
    )
    if not args.check_only:
        print(f"Recorded v0.1 baseline scores in: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
