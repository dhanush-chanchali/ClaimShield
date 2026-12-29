"""Unit & integration tests for ClaimShield Release v0.5 (CO5) Adaptation & Routing.

Covers:
1. Synthetic SFT (`120` rows), fixed Shared Test Set (`25` rows), DPO Pairs (`40` rows),
   zero PHI leakage, zero split overlap, and `training/DATASET_CARD.md`.
2. Colab GPU notebooks (`lora_sft.ipynb`, `qlora_4bit.ipynb`, `dpo_trl.ipynb`) nbformat v4 validity.
3. PyTorch `LoRALinear` & `LoRAAuditClassifier` parameter freezing & compact checkpoint saving.
4. `LearnedRouter` 3-tier classification (`local_small_ft`, `rag_pipeline`, `frontier_hosted`)
   and strict `privacy_mode=True` zero-cloud-egress override.
5. Shared-test-set comparison (`prompting` vs `RAG` vs `fine-tuned LoRA` vs `learned router`)
   and `ADR-003-adaptation-and-routing.md` / `docs/release_log.md` artifacts.
"""

from __future__ import annotations

import json
from pathlib import Path

import torch
from torch import nn

from evals.adaptation_benchmark import format_adaptation_table, run_adaptation_benchmark
from services.model_service.router import DEFAULT_ROUTER_ARTIFACT, LearnedRouter
from training.build_datasets import (
    DPO_JSONL,
    SFT_JSONL,
    SHARED_TEST_JSONL,
    run_quality_and_bias_checks,
)
from training.local_lora_adapter import LoRALinear, train_local_lora_adapter

ROOT = Path(__file__).resolve().parent.parent
TRAINING_DIR = ROOT / "training"


def _read_jsonl(path: Path) -> list[dict]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def test_sft_dpo_shared_test_datasets_and_dataset_card() -> None:
    sft = _read_jsonl(SFT_JSONL)
    shared_test = _read_jsonl(SHARED_TEST_JSONL)
    dpo = _read_jsonl(DPO_JSONL)

    assert len(sft) == 120
    assert len(shared_test) == 25
    assert len(dpo) == 40

    stats = run_quality_and_bias_checks(sft, dpo)
    assert stats["sft_splits"] == {"train": 80, "val": 15, "test": 25}
    assert stats["train_test_overlap"] == 0
    assert stats["val_test_overlap"] == 0
    assert stats["pii_entities_detected"] == 0

    for pair in dpo:
        assert "prompt" in pair and "chosen" in pair and "rejected" in pair
        assert pair["chosen"] != pair["rejected"]

    card = (TRAINING_DIR / "DATASET_CARD.md").read_text(encoding="utf-8")
    assert "Limitations" in card and "Bias" in card and "shared_test_set.jsonl" in card


def test_colab_gpu_notebooks_are_valid_nbformat_v4() -> None:
    expected_markers = {
        "lora_sft.ipynb": ("LoraConfig", "get_peft_model", "bill_audit_instructions.jsonl"),
        "qlora_4bit.ipynb": ("BitsAndBytesConfig", "load_in_4bit=True", "nf4"),
        "dpo_trl.ipynb": ("DPOTrainer", "DPOConfig", "dpo_pairs.jsonl"),
    }
    for nb_name, markers in expected_markers.items():
        nb_path = TRAINING_DIR / nb_name
        assert nb_path.is_file(), f"Missing notebook: {nb_name}"
        nb = json.loads(nb_path.read_text(encoding="utf-8"))
        assert nb.get("nbformat") == 4
        assert len(nb.get("cells", [])) >= 4
        full_src = "\n".join("".join(c.get("source", [])) for c in nb["cells"])
        for marker in markers:
            assert marker in full_src, f"Expected '{marker}' in {nb_name}"


def test_pytorch_lora_linear_freezing_and_fast_trainer(tmp_path: Path) -> None:
    base = nn.Linear(32, 32)
    lora = LoRALinear(base, rank=4, alpha=8.0)

    # Base weights must be frozen; LoRA A & B must be trainable
    assert base.weight.requires_grad is False
    assert lora.lora_a.requires_grad is True
    assert lora.lora_b.requires_grad is True

    # Because lora_b is zero-initialized, initial output equals frozen base layer output
    x = torch.randn(2, 5, 32)
    lora.eval()
    assert torch.allclose(lora(x), base(x), atol=1e-6)

    weights_file = tmp_path / "lora_fast.pt"
    metrics_file = tmp_path / "lora_metrics.json"
    metrics = train_local_lora_adapter(
        epochs=2,
        rank=4,
        weights_out=weights_file,
        metrics_out=metrics_file,
        synthetic_fast=True,
    )
    assert weights_file.is_file()
    assert metrics["trainable_params"] < metrics["total_params"]
    assert metrics["trainable_pct"] < 10.0


def test_learned_router_three_tiers_and_privacy_mode() -> None:
    router = LearnedRouter(DEFAULT_ROUTER_ARTIFACT)

    # 1. Simple item tagging -> local_small_ft ($0 API cost)
    r_local = router.route(
        query="Classify payability for bill item: examination gloves and sanitizer.",
        bill_context="Nitrile examination gloves INR 1,450. Consumables Shield Rider: INACTIVE.",
    )
    assert r_local.target_tier == "local_small_ft"
    assert r_local.estimated_cost_usd == 0.0

    # 2. Standard policy waiting-period / docs lookup -> rag_pipeline
    r_rag = router.route(
        query="Lookup policy waiting period clause for Day 14 dengue hospitalization.",
        bill_context="Dengue fever inpatient hospitalization on Day 14; bill INR 33,000.",
    )
    assert r_rag.target_tier == "rag_pipeline"

    # 3. Complex multi-clause appeal -> frontier_hosted
    r_frontier = router.route(
        query="Draft a formal English IRDAI appeal letter disputing INR 40,000 citing CL-3.1 and CL-5.3.",
        bill_context="TPA wrongly applied room-rent deduction to INR 12,000 pharmacy and INR 28,000 titanium plate.",
    )
    assert r_frontier.target_tier == "frontier_hosted"
    assert r_frontier.privacy_override is False

    # 4. Privacy Mode must strictly force zero-egress local execution!
    r_private = router.route(
        query="Draft a formal English IRDAI appeal letter disputing INR 40,000 citing CL-3.1 and CL-5.3.",
        bill_context="TPA wrongly applied room-rent deduction to INR 12,000 pharmacy and INR 28,000 titanium plate.",
        privacy_mode=True,
    )
    assert r_private.target_tier == "local_small_ft"
    assert r_private.privacy_override is True
    assert r_private.estimated_cost_usd == 0.0


def test_adaptation_benchmark_and_v05_adr_release_log() -> None:
    report = run_adaptation_benchmark(fast_offline=True, output_json=None)
    assert report["total_items"] == 25
    assert len(report["results"]) == 5
    table = format_adaptation_table(report["results"])
    assert "Learned Router (Hybrid 3-Tier)" in table
    assert "Fine-Tuned LoRA (Local BERT)" in table

    adr3 = ROOT / "docs" / "adrs" / "ADR-003-adaptation-and-routing.md"
    assert adr3.is_file()
    adr_text = adr3.read_text(encoding="utf-8")
    assert "LoRA" in adr_text and "QLoRA" in adr_text and "DPO" in adr_text and "LearnedRouter" in adr_text

    log_text = (ROOT / "docs" / "release_log.md").read_text(encoding="utf-8")
    assert "v0.5 (CO5)" in log_text
    assert (ROOT / "docs" / "assets" / "adaptation_benchmark_v05.json").is_file()
