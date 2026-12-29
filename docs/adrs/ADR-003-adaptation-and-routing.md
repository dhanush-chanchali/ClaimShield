# ADR-003: Parameter-Efficient Adaptation (LoRA / QLoRA / DPO) & Learned 3-Tier Routing

- **Status**: Accepted (Release `v0.5 / CO5`)
- **Date**: 2026-12-28
- **Course**: `25CS2207E`
- **Evidence Sources**:
  - `training/DATASET_CARD.md` — 120 SFT instructions (`80 train / 15 val / 25 fixed shared test`) + 40 DPO preference pairs (`0` PII entities, `0` split overlap)
  - `training/local_lora_adapter.py` (`training/artifacts/local_lora_metrics_v05.json`) — Real PyTorch LoRA adapter (`r=8, alpha=16`) on `google-bert/bert-base-uncased`
  - `training/train_router.py` (`training/artifacts/router_metrics_v05.json`) — Calibrated TF-IDF + 8 structural features Logistic Regression router
  - `evals/adaptation_benchmark.py` (`docs/assets/adaptation_benchmark_v05.json`) — Head-to-head comparison on the fixed 25-item `training/data/shared_test_set.jsonl`

---

## Context

In `v0.1`–`v0.4`, ClaimShield established multilingual tokenization cost bounds, low-temperature decoding defaults (`ADR-001`), section-aware Chroma HNSW RAG with local PII masking (`ADR-002`), and allow-listed Python arithmetic tools. However, sending **every** hospital bill item to a Frontier hosted LLM (`~$17.25/day` per 1,000 audits in English, or `>$73/day` in Telugu BPE) is economically wasteful for routine bill-item tagging, while relying solely on a small prompted local model drops decision accuracy sharply (`36.0%`).

We need an evidence-backed strategy deciding:
1. **When to use Prompting vs. RAG vs. Parameter-Efficient Fine-Tuning (LoRA / 4-bit QLoRA / DPO)**.
2. **How to dynamically route workloads** across local fine-tuned models, grounded RAG, and Frontier hosted APIs while supporting strict zero-cloud-egress **Privacy Mode**.

---

## Measured Evidence

### 1. Local PyTorch LoRA Adapter Efficiency (`training/local_lora_adapter.py`)
- **Base Model**: `google-bert/bert-base-uncased` (`109,585,158` parameters, 440 MB checkpoint)
- **Trainable LoRA + Head Parameters**: **`102,918`** (**`0.0939%`** trainable; 99.91% frozen)
- **Saved Adapter Footprint**: **`409.14 KB`** (a **1,075× storage reduction** vs. full fine-tuning!)
- **Validation Accuracy**: **`73.33%`** (final train loss `0.0628`, trained locally in `87.4s` on CPU)
- **Colab GPU Scaling Path**:
  - `training/lora_sft.ipynb` — FP16/BF16 PEFT LoRA (`r=16, alpha=32`) for 0.5B–1.5B causal LMs.
  - `training/qlora_4bit.ipynb` — 4-bit NF4 double-quantized QLoRA (`bitsandbytes` + `paged_adamw_8bit`), cutting GPU VRAM by ~60–65% on a 16GB Colab T4 at a minor (~15–25%) dequantization latency cost.
  - `training/dpo_trl.ipynb` — TRL `DPOTrainer` (`beta=0.1`) on `training/data/dpo_pairs.jsonl` to align adapters toward cautious, `[Policy: p.X, §Y]`-cited verdicts and strict unsupported-clause refusals.

### 2. Learned Router Accuracy (`training/train_router.py`)
- Trained strictly on `train + val` (`95` items, zero test leakage) and evaluated on the held-out `25`-item `shared_test_set.jsonl`:
  - **Held-Out 3-Tier Routing Accuracy**: **`96.00%`** (`24/25`)
  - **Per-Tier F1**: `local_small_ft = 1.0000`, `rag_pipeline = 0.9524`, `frontier_hosted = 0.9333`

### 3. Shared-Test-Set Head-to-Head Comparison (`N = 25` fixed `shared_test_set.jsonl`)

| System / Paradigm | Decision Acc | Citation Acc | Mean Latency | Cost / Audit | 1,000 Audits/Day | Workload Distribution |
|-------------------|-------------:|-------------:|-------------:|-------------:|-----------------:|-----------------------|
| **Prompting Only (`v2` Role, Qwen2.5-0.5B)** | 36.00% | 88.00% | 2026.0 ms | `$0.001035` | `$1.03` | `hosted_prompt: 25` |
| **RAG Pipeline (Chroma HNSW `all-MiniLM`)** | 60.00% | 76.00% | **8.1 ms** | `$0.001035` | `$1.03` | `rag_pipeline: 25` |
| **Fine-Tuned LoRA (Local BERT, 409 KB)** | 60.00% | **100.00%** | 54.7 ms | **`$0.000000`** | **`$0.00`** | `local_small_ft: 25` |
| **Learned Router (Hybrid 3-Tier)** | **80.00%** | **92.00%** | **11.8 ms** | `$0.005934` | **`$5.93`** | `local: 7`, `rag: 10`, `frontier: 8` |
| **Learned Router (Privacy Mode)** | **72.00%** | **100.00%** | 34.0 ms | **`$0.000000`** | **`$0.00`** | `local_small_ft: 25` |

*Cost Savings Analysis*: Routing 100% of queries to Frontier Pro costs **`$17.25/day`** (`$517.50/month`) for 1,000 audits. `LearnedRouter` achieves the highest accuracy (**`80.00%`**, `+44 pp` over Prompting Only and `+20 pp` over RAG or LoRA alone) at **`$5.93/day`** — a **65.6% API cost reduction** — while `Privacy Mode` guarantees **`$0.00/day`** and zero cloud PHI egress at `72.00%` accuracy.

---

## Decision

1. **Adopt `LearnedRouter` (`services/model_service/router.py`) as ClaimShield's Default Entry-Point Dispatcher**:
   - **`local_small_ft`** (`$0.00/audit`): Routine bill-item payability tagging, single-item IRDAI consumable checks (+ `check_irdai_non_payable`), and short summaries.
   - **`rag_pipeline`** (`~$0.001/audit`): Standard single-clause policy lookups (waiting periods, documentation checklists, duplicate billing, unsupported-clause refusal).
   - **`frontier_hosted`** (`~$0.017/audit`): Complex multi-clause disputes (room-rent proportionate math + exemptions) and multilingual EN/TE/HI appeal-letter generation, ALWAYS paired with allow-listed Python tools (`services/model_service/tools.py`).
2. **Enforce Hard `privacy_mode=True` Override**: Whenever a hospital or enterprise tenant enables `privacy_mode=True`, `LearnedRouter` unconditionally redirects all traffic to `local_small_ft` (zero cloud egress, `$0.00` external API cost).
3. **Standardize PEFT Adaptation Lifecycle**: Use **4-bit QLoRA** (`training/qlora_4bit.ipynb`) for training >=1.5B adapters on 16GB GPUs, followed by **TRL DPO** (`training/dpo_trl.ipynb`) on `dpo_pairs.jsonl` to harden cautious refusal and citation behavior before promotion. Never use fine-tuning to store mutable policy wordings (keep policy text inside Chroma RAG!).

---

## Consequences

- **Positive**: Combines the low cost & zero-egress speed of local LoRA adapters with the dynamic policy freshness of Chroma RAG and the multi-clause synthesis strength of Frontier APIs + deterministic Python tools.
- **Trade-off**: Introducing a router adds a lightweight classification step (`< 0.3 ms` CPU) and requires periodic retraining of `training/artifacts/learned_router_v05.json` as new claim categories are added.
- **Guardrail**: Safe JSON-serialized linear weights eliminate pickle deserialization vulnerabilities in production.
