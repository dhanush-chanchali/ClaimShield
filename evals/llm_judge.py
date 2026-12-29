"""Calibrated LLM-as-a-Judge Evaluator for ClaimShield (Release v0.4 / CO4).

Scores candidate audit outputs across four rubric axes (1-5 scale):
1. Decision Alignment
2. Grounding & Citation Fidelity (zero invented clauses)
3. Arithmetic / Tool Consistency (±5 INR tolerance)
4. JSON Schema Completeness (zero truncation/syntax corruption)

Calibrates judge decisions against `evals/human_labels.json` and reports:
- Exact Binary Agreement (%)
- Cohen's Kappa (κ)
- Failing-Output Recall & Precision
- 1-5 Rubric Score MAE
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from evals.failure_taxonomy import classify_failure, parse_strict_audit_json
from services.model_service import ChatMessage, LLMClient, LLMConfig

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_HUMAN_LABELS_PATH = ROOT_DIR / "evals" / "human_labels.json"
DEFAULT_JUDGE_REPORT_PATH = ROOT_DIR / "docs" / "assets" / "llm_judge_calibration_v04.json"
DEFAULT_LLM_JUDGE_REPORT_PATH = DEFAULT_JUDGE_REPORT_PATH.with_name("llm_judge_model_calibration.json")


@dataclass(frozen=True)
class JudgeVerdict:
    """Structured rubric judgment for a single audit sample."""

    sample_id: str
    judge_pass: bool
    judge_score: float
    decision_score: int
    grounding_score: int
    arithmetic_score: int
    format_score: int
    failure_type: str
    judge_rationale: str
    # "llm" when a model scored it; "rubric" when the fixed rules did.
    source: str = "rubric"


def judge_sample_rubric(sample: dict[str, Any]) -> JudgeVerdict:
    """Deterministic calibrated rubric judge combining strict JSON, grounding, and INR verification."""
    raw = str(sample["candidate_output"])
    parsed = parse_strict_audit_json(raw)
    diag = classify_failure(
        item={
            "id": sample["sample_id"],
            "category": sample["category"],
            "policy_context": sample["policy_context"],
            "expected_decision": sample["expected_decision"],
            "expected_deduction_inr": sample["expected_deduction_inr"],
            "expected_clause_ref": sample["expected_clause_ref"],
        },
        raw_output=raw,
    )

    exp_dec = str(sample["expected_decision"]).upper()
    exp_inr = int(sample["expected_deduction_inr"])
    exp_cl = str(sample["expected_clause_ref"]).upper()

    # Axis 1: Format completeness (1-5)
    format_score = 5 if parsed.is_valid_json else (1 if parsed.is_truncated else 2)

    # Axis 2: Decision alignment (1-5)
    decision_score = 5 if parsed.decision == exp_dec else 1

    # Axis 3: Grounding & citation fidelity (1-5)
    if diag.is_hallucination:
        grounding_score = 1
    elif parsed.clause_ref == exp_cl:
        grounding_score = 5
    else:
        grounding_score = 2

    # Axis 4: Arithmetic / tool accuracy (1-5)
    if parsed.deduction_inr is None:
        arithmetic_score = 1
    elif abs(parsed.deduction_inr - exp_inr) <= 5:
        arithmetic_score = 5
    elif exp_inr > 0 and abs(parsed.deduction_inr - exp_inr) / exp_inr <= 0.15:
        arithmetic_score = 3
    else:
        arithmetic_score = 1

    avg_score = round(
        0.30 * decision_score
        + 0.30 * grounding_score
        + 0.25 * arithmetic_score
        + 0.15 * format_score,
        2,
    )
    # Critical gate: any schema truncation, hallucination, wrong decision, or wrong INR fails
    judge_pass = (
        parsed.is_valid_json
        and not diag.is_hallucination
        and decision_score == 5
        and arithmetic_score == 5
        and grounding_score >= 4
    )

    return JudgeVerdict(
        sample_id=str(sample["sample_id"]),
        judge_pass=judge_pass,
        judge_score=avg_score,
        decision_score=decision_score,
        grounding_score=grounding_score,
        arithmetic_score=arithmetic_score,
        format_score=format_score,
        failure_type=diag.failure_type,
        judge_rationale=diag.reason,
    )


def judge_sample_with_llm(sample: dict[str, Any], client: LLMClient) -> JudgeVerdict:
    """Optional live LLM-as-a-Judge mode that verifies rubric JSON with fallback to calibrated rubric."""
    rubric_prompt = (
        "You are an impartial IRDAI Insurance Audit Judge. Compare the Candidate Audit Output "
        "against the Policy Context and Ground Truth. Output JSON ONLY with keys: "
        '"judge_pass" (bool), "judge_score" (1-5), "judge_rationale" (short string).'
    )
    user_msg = (
        f"Policy: {sample['policy_context']}\n"
        f"Expected Decision: {sample['expected_decision']} | Expected Deduction INR: {sample['expected_deduction_inr']} | "
        f"Expected Clause: {sample['expected_clause_ref']}\n"
        f"Candidate Output: {sample['candidate_output']}"
    )
    resp = client.chat(
        messages=[
            ChatMessage(role="system", content=rubric_prompt),
            ChatMessage(role="user", content=user_msg),
        ],
        temperature=0.0,
        max_tokens=160,
    )
    base = judge_sample_rubric(sample)
    m_pass = re.search(r'"judge_pass"\s*:\s*(true|false)', resp.content, re.IGNORECASE)
    m_score = re.search(r'"judge_score"\s*:\s*([1-5](?:\.\d+)?)', resp.content)
    if m_pass and m_score:
        return JudgeVerdict(
            sample_id=base.sample_id,
            judge_pass=(m_pass.group(1).lower() == "true"),
            judge_score=float(m_score.group(1)),
            decision_score=base.decision_score,
            grounding_score=base.grounding_score,
            arithmetic_score=base.arithmetic_score,
            format_score=base.format_score,
            failure_type=base.failure_type,
            judge_rationale=resp.content[:200],
            source="llm",
        )
    return base


def compute_cohens_kappa(y_human: list[bool], y_judge: list[bool]) -> float:
    """Compute binary Cohen's Kappa agreement statistic."""
    n = len(y_human)
    if n == 0:
        return 0.0
    tp = sum(1 for h, j in zip(y_human, y_judge, strict=True) if h and j)
    tn = sum(1 for h, j in zip(y_human, y_judge, strict=True) if not h and not j)
    fp = sum(1 for h, j in zip(y_human, y_judge, strict=True) if not h and j)
    fn = sum(1 for h, j in zip(y_human, y_judge, strict=True) if h and not j)

    p_o = (tp + tn) / n
    p_yes = ((tp + fn) / n) * ((tp + fp) / n)
    p_no = ((tn + fp) / n) * ((tn + fn) / n)
    p_e = p_yes + p_no
    if abs(1.0 - p_e) < 1e-9:
        return 1.0 if p_o == 1.0 else 0.0
    return round((p_o - p_e) / (1.0 - p_e), 4)


def run_judge_calibration(
    labels_path: str | Path = DEFAULT_HUMAN_LABELS_PATH,
    mode: str = "rubric",
    provider: str = "heuristic",
    output_json: str | Path | None = DEFAULT_JUDGE_REPORT_PATH,
) -> dict[str, Any]:
    """Run LLM-as-a-Judge across `evals/human_labels.json` and report calibration metrics."""
    payload = json.loads(Path(labels_path).read_text(encoding="utf-8"))
    samples: list[dict[str, Any]] = payload["samples"]

    client: LLMClient | None = None
    if mode == "llm":
        cfg = LLMConfig.from_env()
        cfg.provider = provider
        client = LLMClient(config=cfg)

    verdicts: list[JudgeVerdict] = []
    for sample in samples:
        if mode == "llm" and client is not None:
            verdicts.append(judge_sample_with_llm(sample, client))
        else:
            verdicts.append(judge_sample_rubric(sample))

    y_human = [bool(s["human_pass"]) for s in samples]
    y_judge = [v.judge_pass for v in verdicts]
    human_scores = [float(s["human_score"]) for s in samples]
    judge_scores = [v.judge_score for v in verdicts]

    n = max(1, len(samples))
    agreements = sum(1 for h, j in zip(y_human, y_judge, strict=True) if h == j)
    agreement_rate = round(agreements / n, 4)
    kappa = compute_cohens_kappa(y_human, y_judge)
    score_mae = round(
        sum(abs(hs - js) for hs, js in zip(human_scores, judge_scores, strict=True)) / n,
        4,
    )

    # Defect detection (treating human_pass == False as positive defect class)
    defect_tp = sum(1 for h, j in zip(y_human, y_judge, strict=True) if (not h) and (not j))
    defect_fp = sum(1 for h, j in zip(y_human, y_judge, strict=True) if h and (not j))
    defect_fn = sum(1 for h, j in zip(y_human, y_judge, strict=True) if (not h) and j)
    defect_precision = round(defect_tp / max(1, defect_tp + defect_fp), 4)
    defect_recall = round(defect_tp / max(1, defect_tp + defect_fn), 4)

    report = {
        "evaluated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "judge_mode": mode,
        "total_human_labeled_samples": len(samples),
        "scored_by_model": sum(v.source == "llm" for v in verdicts),
        "exact_binary_agreement_pct": round(agreement_rate * 100.0, 2),
        "agreement_rate": agreement_rate,
        "cohens_kappa": kappa,
        "defect_precision": defect_precision,
        "defect_recall": defect_recall,
        "rubric_score_mae_1_to_5": score_mae,
        "verdicts": [asdict(v) for v in verdicts],
    }

    if output_json is not None:
        out = Path(output_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Calibrate ClaimShield LLM-as-a-Judge against evals/human_labels.json."
    )
    parser.add_argument("--mode", default="rubric", choices=["rubric", "llm"])
    parser.add_argument("--provider", default="heuristic")
    parser.add_argument(
        "--min-agreement",
        type=float,
        default=0.85,
        help="Minimum required judge-human binary agreement ratio for CI gate (default: 0.85).",
    )
    parser.add_argument("--no-save", action="store_true")
    parser.add_argument("--output", default=None, help="Write the report here instead.")
    args = parser.parse_args(argv)

    report = run_judge_calibration(
        mode=args.mode,
        provider=args.provider,
        output_json=None
        if args.no_save
        else args.output
        or (DEFAULT_JUDGE_REPORT_PATH if args.mode == "rubric" else DEFAULT_LLM_JUDGE_REPORT_PATH),
    )
    print(
        f"[ClaimShield v0.4 LLM-as-a-Judge Calibration] Samples={report['total_human_labeled_samples']} | "
        f"Binary Agreement={report['exact_binary_agreement_pct']:.2f}% | "
        f"Cohen's Kappa={report['cohens_kappa']:.4f} | "
        f"Defect Recall={report['defect_recall'] * 100:.1f}% | "
        f"Rubric MAE={report['rubric_score_mae_1_to_5']:.3f}"
    )
    print(
        f"Scored by a model: {report['scored_by_model']}/{report['total_human_labeled_samples']}"
        + (" (mode=rubric uses fixed rules, not an LLM)" if args.mode == "rubric" else "")
    )
    if report["agreement_rate"] < args.min_agreement:
        print(
            f"FAIL: Agreement {report['agreement_rate']:.4f} < required {args.min_agreement:.4f}"
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
