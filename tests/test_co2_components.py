"""Unit tests for ClaimShield Release v0.2 (CO2) components.

Covers:
1. PyTorch Scaled Dot-Product Attention & Multi-Head Attention (`services/model_service/attention.py`)
2. Attention inspection subword merging & heatmap plotting (`evals/attention_inspect.py`)
3. Transformer Model-Family Benchmark (`evals/model_family_benchmark.py`)
4. Generation Failure Taxonomy Classifier (`evals/failure_taxonomy.py`)
5. Sampling Sweep & Default Selection (`evals/sampling_sweep.py`)
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import torch

from evals.attention_inspect import (
    extract_top_phrase_links,
    merge_wordpiece_attention,
    run_attention_inspection,
)
from evals.failure_taxonomy import classify_failure, parse_strict_audit_json
from evals.model_family_benchmark import format_benchmark_table, run_benchmark
from evals.sampling_sweep import (
    format_sweep_table,
    run_sampling_sweep,
    select_best_config,
)
from services.model_service.attention import (
    MultiHeadAttention,
    create_causal_mask,
    scaled_dot_product_attention,
)


def test_scaled_dot_product_attention_weights_and_causal_mask() -> None:
    torch.manual_seed(0)
    batch, heads, seq_len, d_k = 2, 4, 6, 16
    q = torch.randn(batch, heads, seq_len, d_k)
    k = torch.randn(batch, heads, seq_len, d_k)
    v = torch.randn(batch, heads, seq_len, d_k)
    causal_mask = create_causal_mask(seq_len)

    context, weights = scaled_dot_product_attention(q, k, v, mask=causal_mask)
    assert context.shape == (batch, heads, seq_len, d_k)
    assert weights.shape == (batch, heads, seq_len, seq_len)

    # Every query position's attention distribution must sum to 1.0
    row_sums = weights.sum(dim=-1)
    assert torch.allclose(row_sums, torch.ones_like(row_sums), atol=1e-5)

    # Strict upper triangle must be exact zero under causal look-ahead mask
    future_weights = torch.triu(weights, diagonal=1)
    assert float(future_weights.abs().max().item()) == pytest.approx(0.0, abs=1e-7)


def test_multi_head_attention_forward_backward_and_validation() -> None:
    with pytest.raises(ValueError, match="divisible"):
        MultiHeadAttention(d_model=30, num_heads=4)

    torch.manual_seed(1)
    mha = MultiHeadAttention(d_model=32, num_heads=4)
    x = torch.randn(2, 8, 32, requires_grad=True)
    out, attn = mha(x)

    assert out.shape == (2, 8, 32)
    assert attn.shape == (2, 4, 8, 8)
    assert torch.allclose(attn.sum(dim=-1), torch.ones(2, 4, 8), atol=1e-5)

    # Verify gradients propagate cleanly through all projections
    loss = out.pow(2).mean()
    loss.backward()
    assert x.grad is not None
    assert mha.w_q.weight.grad is not None
    assert mha.w_o.weight.grad is not None


def test_attention_wordpiece_merging_and_plot_generation(tmp_path: Path) -> None:
    tokens = ["[CLS]", "room", "rent", "pro", "##portion", "##ate", "[SEP]"]
    raw_matrix = np.ones((7, 7), dtype=np.float32) / 7.0
    words, merged = merge_wordpiece_attention(tokens, raw_matrix)
    assert words == ["room", "rent", "proportionate"]
    assert merged.shape == (3, 3)
    assert np.allclose(merged.sum(axis=1), np.ones(3), atol=1e-5)

    links = extract_top_phrase_links(words, merged, ("room", "rent"), top_k=3)
    assert links[0][0] == "proportionate"

    plot_file = tmp_path / "attn.png"
    json_file = tmp_path / "attn.json"
    res = run_attention_inspection(
        plot_path=plot_file,
        json_path=json_file,
        synthetic_fast=True,
    )
    assert plot_file.is_file() and plot_file.stat().st_size > 1000
    assert json_file.is_file()
    assert len(res.top_links_room_rent) > 0
    assert len(res.top_links_waiting_period) > 0


def test_model_family_benchmark_three_architectures_fast(tmp_path: Path) -> None:
    out_json = tmp_path / "bench.json"
    rows = run_benchmark(synthetic_fast=True, output_json=out_json)
    assert len(rows) == 3
    families = [r.family for r in rows]
    assert families == [
        "Encoder-Only (BERT)",
        "Decoder-Only (GPT-2)",
        "Encoder-Decoder (Flan-T5)",
    ]
    assert out_json.is_file()
    table = format_benchmark_table(rows)
    assert "Encoder-Only (BERT)" in table
    assert "Decoder-Only (GPT-2)" in table
    assert "Encoder-Decoder (Flan-T5)" in table


def test_failure_taxonomy_classifies_all_five_failure_modes() -> None:
    sample_item = {
        "id": "GS-001",
        "category": "room_rent_proportionate_deduction",
        "policy_context": "CL-3.1: Normal Room Rent capped at INR 5,000/day.",
        "expected_decision": "PARTIAL_DEDUCTION",
        "expected_deduction_inr": 30000,
        "expected_clause_ref": "CL-3.1",
    }
    unsupported_item = {
        "id": "GS-031",
        "category": "unsupported_clause_refusal",
        "policy_context": "CL-3.1 only. Hair transplant not mentioned.",
        "expected_decision": "REFUSE_UNSUPPORTED",
        "expected_deduction_inr": 0,
        "expected_clause_ref": "NONE",
    }

    # 1. Clean pass -> "none"
    ok_raw = '{"decision": "PARTIAL_DEDUCTION", "deduction_inr": 30000, "clause_ref": "CL-3.1", "rationale": "Cap exceeded"}'
    assert classify_failure(sample_item, ok_raw).failure_type == "none"

    # 2. Truncation
    trunc_raw = '{"decision": "PARTIAL_DEDUCTION", "deduction_inr": 30000, "rationale": "cut off'
    assert parse_strict_audit_json(trunc_raw).is_truncated is True
    assert classify_failure(sample_item, trunc_raw).failure_type == "truncation"

    # 3. Formatting error (complete prose instead of valid JSON)
    fmt_raw = "Decision: PARTIAL_DEDUCTION. Deduction is INR 30000 under CL-3.1."
    assert classify_failure(sample_item, fmt_raw).failure_type == "formatting_error"

    # 4. Hallucination (invented clause ID OR approving unsupported query)
    halluc_raw = '{"decision": "PARTIAL_DEDUCTION", "deduction_inr": 30000, "clause_ref": "CL-9.9", "rationale": "Made-up clause"}'
    assert classify_failure(sample_item, halluc_raw).failure_type == "hallucination"
    halluc_unsupported = '{"decision": "APPROVE", "deduction_inr": 0, "clause_ref": "NONE", "rationale": "Covered!"}'
    assert classify_failure(unsupported_item, halluc_unsupported).failure_type == "hallucination"

    # 5. Missed exclusion (approved when deduction was expected)
    missed_raw = '{"decision": "APPROVE", "deduction_inr": 0, "clause_ref": "CL-3.1", "rationale": "Approved"}'
    assert classify_failure(sample_item, missed_raw).failure_type == "missed_exclusion"

    # 6. Over-refusal (refused valid policy-backed claim)
    over_ref_raw = '{"decision": "REFUSE_UNSUPPORTED", "deduction_inr": 0, "clause_ref": "NONE", "rationale": "Refused"}'
    assert classify_failure(sample_item, over_ref_raw).failure_type == "over_refusal"


def test_sampling_sweep_and_default_selection_simulated_fast(tmp_path: Path) -> None:
    out_json = tmp_path / "sweep.json"
    _, results = run_sampling_sweep(
        backend="simulated-fast",
        output_json=out_json,
    )
    assert len(results) == 6
    assert out_json.is_file()

    greedy = results[0]
    stress = results[-1]
    assert greedy.temperature == 0.0
    assert greedy.json_validity_pct >= stress.json_validity_pct
    assert greedy.factual_accuracy_pct >= stress.factual_accuracy_pct

    best = select_best_config(results)
    assert best.temperature <= 0.2

    table = format_sweep_table(results)
    assert "greedy_t0.0" in table
    assert "Halluc Rate" in table


def test_v02_adr_release_log_and_heatmap_artifacts_exist() -> None:
    root = Path(__file__).resolve().parent.parent
    adr_path = root / "docs" / "adrs" / "ADR-001-generation-defaults.md"
    release_log_path = root / "docs" / "release_log.md"
    heatmap_path = root / "docs" / "assets" / "attention_heatmap_v02.png"

    assert adr_path.is_file()
    adr_text = adr_path.read_text(encoding="utf-8")
    assert "temperature" in adr_text.lower()
    assert "top_k" in adr_text.lower()
    assert "top_p" in adr_text.lower()

    assert release_log_path.is_file()
    log_text = release_log_path.read_text(encoding="utf-8")
    assert "v0.1 (CO1)" in log_text
    assert "v0.2 (CO2)" in log_text

    assert heatmap_path.is_file() and heatmap_path.stat().st_size > 10_000
