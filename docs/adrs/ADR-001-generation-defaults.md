# ADR-001: Default Generation & Decoding Parameters for ClaimShield

- **Status**: Accepted (Release `v0.2 / CO2`)
- **Date**: 2026-12-28
- **Course**: `25CS2207E`
- **Evidence Sources**:
  - `evals/sampling_sweep.py` (`docs/assets/sampling_sweep_v02.json`) — 35-item Golden Set × 6 decoding configs (`210` real neural generations on `Qwen/Qwen2.5-0.5B-Instruct`)
  - `evals/model_family_benchmark.py` (`docs/assets/model_family_benchmark_v02.json`) — BERT vs GPT-2 vs Flan-T5 architecture comparison

---

## Context

ClaimShield produces structured health insurance claim audit verdicts (`decision`, `deduction_inr`, `clause_ref`, `rationale`) consumed by downstream parsers and TPA reviewers. Unlike creative chat assistants, hospital bill auditing requires:
1. **Strict JSON Schema Compliance** (zero markdown wrapper drift, zero invented enum labels).
2. **Audit Reproducibility** (auditing the same hospital bill twice must yield consistent verdicts).
3. **Minimal Hallucination & Over-Refusal** (never citing non-existent clauses or refusing valid covered claims).
4. **Zero Mid-Object Truncation** (never chopping off `}` or trailing rationale strings).

To avoid guessing decoding hyperparameters, we ran a controlled sampling sweep across `temperature`, `top_k`, `top_p`, and `max_new_tokens` over all 35 synthetic Q&As in `evals/golden_set.json` using `Qwen/Qwen2.5-0.5B-Instruct` and classified every failure via `evals/failure_taxonomy.py`.

---

## Measured Evidence (`evals/golden_set.json`, N = 35 per config)

| Config | Temp | `top_k` | `top_p` | `max_tokens` | JSON Valid | Factual Acc | Halluc Rate | Mean Latency | Halluc | Trunc | Fmt Err | Miss Excl | Over-Ref |
|--------|-----:|--------:|--------:|-------------:|-----------:|------------:|------------:|-------------:|-------:|------:|--------:|----------:|---------:|
| `greedy_t0.0` | `0.0` | `1` | `1.00` | `72` | **94.29%** | 5.71% | 31.43% | **1429.2 ms** | 11 | 2 | **0** | 20 | **0** |
| `conservative_t0.2_k20_p0.85` | `0.2` | `20` | `0.85` | `72` | **94.29%** | **8.57%** | 31.43% | 1692.0 ms | 11 | 2 | **0** | 19 | **0** |
| `mild_t0.5_k40_p0.90` | `0.5` | `40` | `0.90` | `72` | 91.43% | 0.00% | 37.14% | 1661.4 ms | 13 | 2 | 1 | 19 | **0** |
| `balanced_t0.8_k50_p0.92` | `0.8` | `50` | `0.92` | `72` | 82.86% | 8.57% | 31.43% | 1769.0 ms | 10 | 2 | 4 | 17 | **0** |
| `creative_t1.1_k100_p0.95` | `1.1` | `100` | `0.95` | `72` | 60.00% | 2.86% | 22.86% | 1813.3 ms | 5 | 4 | 10 | 11 | 4 |
| `stress_t1.3_k0_p1.0_cap28` | `1.3` | `0` | `1.00` | `28` | 0.00% | 0.00% | 8.57% | 848.4 ms | 0 | 33 | 2 | 0 | 0 |

### Key Failure Taxonomy Observations
1. **Formatting Errors Scale Strictly With Temperature**: `0` formatting errors at `T <= 0.2`, rising to `1` (`T=0.5`), `4` (`T=0.8`), and `10` (`T=1.1`), where the model began wrapping JSON in ```` ```json ```` fences or inventing invalid enums like `"decision": "UNASSIGNED"`.
2. **Over-Refusal Appears Only at High Variance**: `0` over-refusals for `T <= 0.8`, jumping to `4` false refusals at `T = 1.1`.
3. **Truncation Is Controlled by Token Headroom**: At `max_new_tokens = 28`, `33/35` (`94.3%`) responses truncated mid-JSON. Even at `72` tokens, `2/35` verbose rationales truncated (`Unterminated string`), making `max_tokens >= 256` mandatory for structured JSON audits.
4. **Small-Model Capacity Limit (Why CO3 Tools Are Needed)**: Even at optimal decoding (`T = 0.0–0.2`), a standalone 0.5B causal LM suffered `19–20` `missed_exclusion` errors (e.g., on `GS-006`, writing `"Exceeds cap on room rent"` in the rationale while still outputting `"decision": "APPROVE"`). Decoding parameters alone cannot fix missing arithmetic/retrieval capacity — confirming our CO3 roadmap (hybrid RAG + deterministic MCP calculation tools + larger 7B/Flash models).

---

## Decision

We standardize ClaimShield's default generation profiles across `services/model_service/`:

### Profile A — Structured Claim Audit JSON (Default Production Profile)
- **`temperature`**: `0.0` (strict greedy argmax for maximum audit reproducibility & lowest latency; `0.2` allowed only for retry-on-parse-failure fallback)
- **`top_k`**: `20` (active on retry fallback; ignored when `temperature=0.0`)
- **`top_p`**: `0.85` (tight nucleus bound preventing low-probability schema/enum drift)
- **`max_tokens`**: `384` (minimum floor `256` to completely eliminate the `2/35` truncation failures seen at `72` tokens)
- **Retry-on-Parse Strategy**: Attempt 1 uses `temperature=0.0`; if JSON validation fails, Attempt 2 retries with `temperature=0.2, top_k=20, top_p=0.85`.

### Profile B — Patient-Facing Plain-Language Explanation & Summaries
- **`temperature`**: `0.2`
- **`top_k`**: `20`
- **`top_p`**: `0.85`
- **`max_tokens`**: `256`
- **Architecture Routing (from `model_family_benchmark.py`)**:
  - Use **Encoder-Only (`BERT`)** for high-throughput hospital bill line-item classification (`100.0%` accuracy at `26.4 ms/item`).
  - Use **Encoder-Decoder (`Flan-T5`)** or grounded instruction-tuned LLMs (`T <= 0.2`) for clause summarization (`58.48%` key-term retention vs `2.3%` for base `distilgpt2`).

---

## Consequences

- **Positive**: Eliminates temperature-driven JSON formatting failures (`0/35` at `T <= 0.2`), eliminates over-refusals (`0/35`), cuts latency (`1429 ms` at `T=0.0` vs `1813 ms` at `T=1.1`), and removes truncation risk by raising the token floor from `72` to `384`.
- **Trade-off**: Strict `temperature=0.0` yields repetitive phrasing in patient explanations; Profile B (`T=0.2, top_k=20, top_p=0.85`) preserves slight lexical naturalness without crossing the `T >= 0.5` formatting-error cliff.
- **Next Milestone (CO3)**: Combine these frozen decoding defaults with ChromaDB clause RAG and deterministic MCP math tools (`compute_proportionate_deduction`, `lookup_irdai_non_payable_item`) to drive `missed_exclusion` and `hallucination` counts down toward our `>= 94%` target.
