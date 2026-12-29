# ADR-002: RAG Architecture, Section-Aware Chunking, HNSW Tuning & PII Masking

- **Status**: Accepted (Release `v0.3 / CO3`)
- **Date**: 2026-12-28
- **Course**: `25CS2207E`
- **Evidence Source**: `evals/retrieval_benchmark.py` (`docs/assets/retrieval_benchmark_v03.json`) evaluated over our 2 ingested synthetic policy PDFs (`starshield_gold_policy_v2026.pdf`, `arogyacare_silver_policy_v2026.pdf`) against the 35-item Golden Set (`30` supported + `5` unsupported refusal queries).

---

## Context

ClaimShield audits itemized hospital bills containing sensitive Protected Health Information (PHI) against multi-page insurance policy wording PDFs. Before connecting an LLM to retrieved policy clauses, we must resolve four architectural decisions using measured evidence:
1. **Privacy Boundary**: How to guarantee zero patient PII reaches cloud LLM providers.
2. **Chunking Strategy**: Optimal chunk size, overlap, and section boundary handling to preserve exact `[Policy: p.X, §Y]` provenance.
3. **Retriever & Index Tuning**: Sparse (TF-IDF / BM25) vs. Dense (`all-MiniLM-L6-v2`) vs. Hybrid RRF, plus ChromaDB HNSW `search_ef` recall-vs-latency settings.
4. **Hallucination Refusal Gate**: Calibrating a quantitative similarity threshold so missing/unsupported clauses trigger explicit refusal (`REFUSE_UNSUPPORTED`).

---

## Measured Evidence (`evals/retrieval_benchmark.py`)

### 1. Retriever Family Comparison (`N = 30` supported queries, `512/80` section-aware chunks)

| Retriever | Chunks | Hit@1 | Hit@3 | Hit@5 | MRR | NDCG@3 | NDCG@5 | Mean Latency |
|-----------|-------:|------:|------:|------:|----:|-------:|-------:|-------------:|
| **TF-IDF (1-2gram Cosine)** | 24 | 80.00% | **100.00%** | 100.00% | **0.9000** | **0.9262** | 0.9262 | **0.21 ms** |
| **BM25 (Okapi)** | 24 | **83.33%** | **100.00%** | 100.00% | **0.9000** | 0.9254 | 0.9254 | 0.22 ms |
| **Dense (`all-MiniLM-L6-v2`)** | 24 | 63.33% | 86.67% | 90.00% | 0.7583 | 0.7806 | 0.7949 | 5.69 ms |
| **Hybrid RRF (BM25 + Dense)** | 24 | 73.33% | **100.00%** | 100.00% | 0.8333 | 0.8754 | 0.8754 | 5.91 ms |

*Insight*: Legal/medical policy identifiers (`IRDAI`, `List-I`, `MLC`, `FIR`, `CBC`, `room rent`) carry high exact-term IDF, making BM25 extremely sharp (`83.33%` Hit@1, `100%` Hit@3). Combining BM25 with Dense embeddings via Reciprocal Rank Fusion (`rrf_k=60`) lifts Dense Hit@3 from `86.67%` to **`100.00%`** while preserving semantic paraphrase coverage.

### 2. Chunk Size & Strategy Ablation (Dense `all-MiniLM-L6-v2`)

| Chunking Strategy | Chunks | Hit@1 | Hit@3 | Hit@5 | MRR | NDCG@3 | Latency |
|-------------------|-------:|------:|------:|------:|----:|-------:|--------:|
| **Section-Aware `256 / 40`** | 48 | **66.67%** | **93.33%** | **93.33%** | **0.7833** | **0.8218** | 5.55 ms |
| **Section-Aware `512 / 80`** | 24 | 63.33% | 86.67% | 90.00% | 0.7583 | 0.7806 | 5.58 ms |
| **Section-Aware `1024 / 160`** | 18 | 63.33% | 86.67% | 90.00% | 0.7528 | 0.7762 | 5.59 ms |
| **Flat Sliding `512 / 80` (no section split)** | 23 | 6.67% | 33.33% | 46.67% | 0.2133 | 0.2218 | 5.58 ms |

*Insight*: Ignoring policy section boundaries (`Flat Sliding 512 / 80`) caused Hit@3 to collapse from `86.67%` to **`33.33%`** (MRR `0.2133`) because windows straddle unrelated clauses and corrupt `[Policy: p.X, §Y]` section tags. Tight **Section-Aware `256 / 40`–`512 / 80`** chunking keeps every chunk semantically pure.

### 3. ChromaDB HNSW Recall-vs-Latency Tradeoff (`Corpus = 264`, `hnsw:M = 16`, `cosine`)

| Index Setting | `search_ef` | Recall@5 vs Exact | Hit@3 | Mean Latency |
|---------------|------------:|------------------:|------:|-------------:|
| Exact Brute-Force Cosine | — | 100.00% | 86.67% | 0.017 ms |
| Chroma HNSW (`ef=10`) | 10 | 85.33% | 70.00% | 0.512 ms |
| Chroma HNSW (`ef=50`) | 50 | 98.00% | 83.33% | 0.558 ms |
| **Chroma HNSW (`ef=200`)** | **200** | **100.00%** | **86.67%** | **0.622 ms** |

*Insight*: `ef=10` loses 14.7% Recall@5 for negligible latency savings (`0.05 ms`). Raising `search_ef` to `50–200` achieves `98.0%–100.0%` recall in **`< 0.65 ms`**.

### 4. Refusal Similarity Threshold Calibration (`all-MiniLM-L6-v2`)
- **Supported queries (`N = 30`)**: mean top-1 cosine = **`0.5968`**, minimum = **`0.4536`**.
- **Unsupported queries (`N = 5`)**: mean top-1 cosine = **`0.4123`**, maximum = **`0.4507`**.
- **Clean Margin**: A threshold of **`0.452`** cleanly separates `100%` of supported queries (`>= 0.4536`) from `100%` of unsupported queries (`<= 0.4507`).

---

## Decision

1. **Mandatory Local PII Masking (`services/rag_service/pii_masker.py`)**: Every incoming bill PDF and user audit query passes through `PIIMasker` locally before vector search or cloud LLM calls, replacing names, phones, emails, Aadhaar, PAN, and policy IDs with reversible tokens (`[PATIENT_1]`, `[PAN_1]`, `[AADHAAR_1]`, etc.).
2. **Dual Storage Pipeline (`services/rag_service/ingestion.py`, `store.py`)**:
   - Extract both page text and structured billing tables with `pdfplumber`.
   - Persist canonical documents in **MongoDB** (`claimshield.canonical_documents`, with local JSON fallback when offline).
   - Index **Section-Aware overlapping chunks** (`256–512` chars with `15%` overlap: `256/40` for dense-primary retrieval, `512/80` for balanced LLM context) tagged with `doc_id`, `page`, `section`, and `doc_type` inside **ChromaDB HNSW** (`hnsw:space="cosine"`, `M=16`, `construction_ef=100`, `search_ef=50` default / `200` high-recall mode, `top_k=3`).
3. **Strict Grounding & Refusal Gate (`services/rag_service/rag_pipeline.py`)**:
   - Require `max_similarity >= 0.452` AND domain scope verification; otherwise return `REFUSE_UNSUPPORTED` with zero citations.
   - Enforce inline citations in exact **`[Policy: p.X, §Y]`** format and strip/block any citation whose `(page, section)` is not present in the retrieved chunk set.

---

## Consequences
- **Positive**: Zero raw PHI leaves the local trust boundary; `100%` Hit@3 achievable via Hybrid RRF and `93.33%` Hit@3 on pure dense `256/40` chunks; mathematically enforced citation fidelity prevents hallucinated section numbers.
- **Trade-off**: `256/40` doubles chunk count vs `512/80` (`48` vs `24` chunks per 2 policies), which is negligible at `< 1 ms` HNSW latency.
- **Next Milestone (CO4)**: Add deterministic MCP arithmetic tools (room-rent proportionate math, waiting-period date math) and end-to-end agentic audit workflows over this grounded RAG backbone.
