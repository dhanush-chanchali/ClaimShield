"""Unit tests for the 35-item Golden Set and v0.1 Baseline Runner."""

from __future__ import annotations

from pathlib import Path

from evals.run_baseline import (
    VALID_DECISIONS,
    evaluate_golden_set,
    load_golden_set,
    render_release_log_markdown,
)
from services.model_service import CallLogger, LLMClient, LLMConfig

REQUIRED_CATEGORIES = {
    "room_rent_proportionate_deduction",
    "waiting_period",
    "irdai_non_payable_consumables",
    "duplicate_charges",
    "missing_docs",
    "unsupported_clause_refusal",
}


def test_golden_set_has_35_realistic_qas_and_all_required_categories() -> None:
    payload = load_golden_set()
    meta = payload["metadata"]
    assert meta["synthetic"] is True
    assert meta["contains_phi"] is False

    items = payload["items"]
    assert len(items) == 35, f"Expected exactly 35 Q&As, got {len(items)}"

    ids = [item["id"] for item in items]
    assert len(set(ids)) == 35, "Golden Set item IDs must be unique"

    observed_categories = {item["category"] for item in items}
    assert observed_categories == REQUIRED_CATEGORIES

    for item in items:
        assert item["expected_decision"] in VALID_DECISIONS
        assert isinstance(item["expected_deduction_inr"], int)
        assert item["expected_deduction_inr"] >= 0
        assert len(item["policy_context"]) > 30
        assert len(item["bill_context"]) > 20
        assert len(item["question"]) > 15
        assert len(item["reference_answer"]) > 25


def test_baseline_runner_scores_and_release_log_generation(tmp_path: Path) -> None:
    cfg = LLMConfig(
        provider="heuristic",
        model="claimshield-rule-v0.1",
        fallback_log_path=str(tmp_path / "eval_calls.jsonl"),
    )
    client = LLMClient(
        config=cfg,
        logger=CallLogger(fallback_log_path=tmp_path / "eval_calls.jsonl"),
    )

    summary = evaluate_golden_set(client=client)
    assert summary.total_items == 35
    assert summary.decision_accuracy_pct >= 80.0
    assert summary.refusal_recall_pct == 100.0
    assert set(summary.per_category.keys()) == REQUIRED_CATEGORIES

    md = render_release_log_markdown(summary)
    assert "v0.1 (CO1)" in md
    assert "Decision Accuracy" in md

    # Verify committed docs/release_log.md also exists and records v0.1 scores
    repo_release_log = (
        Path(__file__).resolve().parent.parent / "docs" / "release_log.md"
    )
    assert repo_release_log.is_file()
    assert "v0.1 (CO1)" in repo_release_log.read_text(encoding="utf-8")
