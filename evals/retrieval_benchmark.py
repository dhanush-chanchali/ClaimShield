"""ClaimShield Retrieval Benchmark (Release v0.3 / CO3).

Compares:
1. Sparse TF-IDF (`TfidfVectorizer` cosine) vs BM25 (`BM25Okapi`) vs Dense Sentence-Transformers
   (`sentence-transformers/all-MiniLM-L6-v2`) vs Hybrid RRF (BM25 + Dense) across `k = 1, 3, 5`.
2. Chunk size / overlap ablation (`256/40`, `512/80`, `1024/160`, section-aware vs flat).
3. ChromaDB HNSW Recall@5 vs Latency across `hnsw:search_ef = 10, 50, 200` against exact brute-force.
4. Supported vs Unsupported query similarity separation for refusal-threshold calibration.

Metrics: Hit Rate@k, MRR (Mean Reciprocal Rank), NDCG@k, Recall@5, and Mean Latency (ms).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer

from evals.run_baseline import load_golden_set
from services.rag_service.ingestion import DocumentChunk, ingest_pdf_document
from services.rag_service.store import (
    ChromaVectorStore,
    DeterministicHashEmbedder,
    EmbeddingBackend,
    SentenceTransformerEmbedder,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_POLICIES_DIR = ROOT_DIR / "data" / "sample" / "policies"
DEFAULT_BENCHMARK_JSON = ROOT_DIR / "docs" / "assets" / "retrieval_benchmark_v03.json"


@dataclass(frozen=True)
class RetrieverMetricsRow:
    """Measured IR metrics for one retriever or chunking configuration."""

    label: str
    num_chunks: int
    hit_rate_at_1: float
    hit_rate_at_3: float
    hit_rate_at_5: float
    mrr: float
    ndcg_at_3: float
    ndcg_at_5: float
    mean_latency_ms: float


@dataclass(frozen=True)
class HNSWTradeoffRow:
    """Recall-vs-latency measurement for one Chroma HNSW `search_ef` setting."""

    index_label: str
    corpus_size: int
    hnsw_m: int
    search_ef: int
    recall_at_5_vs_exact: float
    hit_rate_at_3: float
    mean_latency_ms: float


def _tokenize_bm25(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:-[a-z0-9]+)?", text.lower())


def _compute_ir_metrics(
    ranked_section_lists: list[list[str]],
    expected_sections: list[str],
) -> tuple[float, float, float, float, float, float]:
    """Compute Hit@1, Hit@3, Hit@5, MRR, NDCG@3, and NDCG@5."""
    n = max(1, len(expected_sections))
    hits_1 = hits_3 = hits_5 = 0
    mrr_sum = ndcg3_sum = ndcg5_sum = 0.0

    for retrieved_secs, target in zip(ranked_section_lists, expected_sections, strict=True):
        target_upper = target.upper()
        norm_secs = [s.upper() for s in retrieved_secs]

        if norm_secs[:1] and target_upper in norm_secs[:1]:
            hits_1 += 1
        if target_upper in norm_secs[:3]:
            hits_3 += 1
        if target_upper in norm_secs[:5]:
            hits_5 += 1

        # Reciprocal Rank (first occurrence of target clause section)
        first_rank = next(
            (rank for rank, sec in enumerate(norm_secs, start=1) if sec == target_upper),
            None,
        )
        if first_rank is not None:
            mrr_sum += 1.0 / first_rank

        # Binary-relevance NDCG@k (deduplicating repeated section chunks to measure distinct clause gain)
        for k_val, acc_name in ((3, "ndcg3"), (5, "ndcg5")):
            dcg = 0.0
            seen_relevant = False
            for pos, sec in enumerate(norm_secs[:k_val], start=1):
                if sec == target_upper and not seen_relevant:
                    dcg += 1.0 / math.log2(pos + 1)
                    seen_relevant = True
            idcg = 1.0  # 1 relevant target clause section
            if acc_name == "ndcg3":
                ndcg3_sum += dcg / idcg
            else:
                ndcg5_sum += dcg / idcg

    return (
        round(100.0 * hits_1 / n, 2),
        round(100.0 * hits_3 / n, 2),
        round(100.0 * hits_5 / n, 2),
        round(mrr_sum / n, 4),
        round(ndcg3_sum / n, 4),
        round(ndcg5_sum / n, 4),
    )


def _ingest_policy_pdfs(
    policies_dir: Path = DEFAULT_POLICIES_DIR,
    chunk_size: int = 512,
    chunk_overlap: int = 80,
    respect_sections: bool = True,
) -> list[DocumentChunk]:
    chunks: list[DocumentChunk] = []
    for pdf_path in sorted(policies_dir.glob("*.pdf")):
        _, doc_chunks, _ = ingest_pdf_document(
            pdf_path=pdf_path,
            doc_type="policy",
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            mask_pii=False,
            respect_sections=respect_sections,
        )
        chunks.extend(doc_chunks)
    return chunks


def _build_query_text(item: dict[str, Any]) -> str:
    """Combine audit question + concise hospital bill snippet (no policy text leaked!)."""
    return f"{item['question']} {item['bill_context']}"


def _eval_tfidf(
    chunks: list[DocumentChunk],
    queries: list[str],
    expected_sections: list[str],
) -> RetrieverMetricsRow:
    corpus = [c.text for c in chunks]
    vectorizer = TfidfVectorizer(ngram_range=(1, 2), stop_words="english")
    doc_mat = vectorizer.fit_transform(corpus)

    ranked_lists: list[list[str]] = []
    latencies_ms: list[float] = []
    for q in queries:
        t0 = time.perf_counter()
        q_vec = vectorizer.transform([q])
        scores = (doc_mat @ q_vec.T).toarray().ravel()
        top_idx = np.argsort(-scores)[:5]
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        ranked_lists.append([chunks[int(i)].section for i in top_idx])

    h1, h3, h5, mrr, n3, n5 = _compute_ir_metrics(ranked_lists, expected_sections)
    return RetrieverMetricsRow(
        label="TF-IDF (1-2gram Cosine)",
        num_chunks=len(chunks),
        hit_rate_at_1=h1,
        hit_rate_at_3=h3,
        hit_rate_at_5=h5,
        mrr=mrr,
        ndcg_at_3=n3,
        ndcg_at_5=n5,
        mean_latency_ms=round(sum(latencies_ms) / max(1, len(latencies_ms)), 3),
    )


def _eval_bm25(
    chunks: list[DocumentChunk],
    queries: list[str],
    expected_sections: list[str],
) -> tuple[RetrieverMetricsRow, list[list[int]]]:
    tokenized_corpus = [_tokenize_bm25(c.text) for c in chunks]
    bm25 = BM25Okapi(tokenized_corpus)

    ranked_lists: list[list[str]] = []
    ranked_indices: list[list[int]] = []
    latencies_ms: list[float] = []
    for q in queries:
        t0 = time.perf_counter()
        scores = bm25.get_scores(_tokenize_bm25(q))
        top_idx = [int(i) for i in np.argsort(-scores)[:10]]
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        ranked_indices.append(top_idx)
        ranked_lists.append([chunks[i].section for i in top_idx[:5]])

    h1, h3, h5, mrr, n3, n5 = _compute_ir_metrics(ranked_lists, expected_sections)
    row = RetrieverMetricsRow(
        label="BM25 (Okapi)",
        num_chunks=len(chunks),
        hit_rate_at_1=h1,
        hit_rate_at_3=h3,
        hit_rate_at_5=h5,
        mrr=mrr,
        ndcg_at_3=n3,
        ndcg_at_5=n5,
        mean_latency_ms=round(sum(latencies_ms) / max(1, len(latencies_ms)), 3),
    )
    return row, ranked_indices


def _eval_dense(
    chunks: list[DocumentChunk],
    queries: list[str],
    expected_sections: list[str],
    embedder: EmbeddingBackend,
    label: str,
) -> tuple[RetrieverMetricsRow, list[list[int]], list[float]]:
    doc_embs = np.array(embedder.embed_texts([c.text for c in chunks]), dtype=np.float32)

    ranked_lists: list[list[str]] = []
    ranked_indices: list[list[int]] = []
    top1_scores: list[float] = []
    latencies_ms: list[float] = []

    for q in queries:
        t0 = time.perf_counter()
        q_emb = np.array(embedder.embed_texts([q])[0], dtype=np.float32)
        scores = doc_embs @ q_emb
        top_idx = [int(i) for i in np.argsort(-scores)[:10]]
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        ranked_indices.append(top_idx)
        top1_scores.append(float(scores[top_idx[0]]))
        ranked_lists.append([chunks[i].section for i in top_idx[:5]])

    h1, h3, h5, mrr, n3, n5 = _compute_ir_metrics(ranked_lists, expected_sections)
    row = RetrieverMetricsRow(
        label=label,
        num_chunks=len(chunks),
        hit_rate_at_1=h1,
        hit_rate_at_3=h3,
        hit_rate_at_5=h5,
        mrr=mrr,
        ndcg_at_3=n3,
        ndcg_at_5=n5,
        mean_latency_ms=round(sum(latencies_ms) / max(1, len(latencies_ms)), 3),
    )
    return row, ranked_indices, top1_scores


def _eval_hybrid_rrf(
    chunks: list[DocumentChunk],
    bm25_ranks: list[list[int]],
    dense_ranks: list[list[int]],
    expected_sections: list[str],
    combined_latency_ms: float,
    rrf_k: int = 60,
) -> RetrieverMetricsRow:
    ranked_lists: list[list[str]] = []
    for b_list, d_list in zip(bm25_ranks, dense_ranks, strict=True):
        rrf_scores: dict[int, float] = {}
        for rank, idx in enumerate(b_list, start=1):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (rrf_k + rank)
        for rank, idx in enumerate(d_list, start=1):
            rrf_scores[idx] = rrf_scores.get(idx, 0.0) + 1.0 / (rrf_k + rank)
        fused = [
            idx
            for idx, _ in sorted(rrf_scores.items(), key=lambda kv: kv[1], reverse=True)[:5]
        ]
        ranked_lists.append([chunks[i].section for i in fused])

    h1, h3, h5, mrr, n3, n5 = _compute_ir_metrics(ranked_lists, expected_sections)
    return RetrieverMetricsRow(
        label="Hybrid RRF (BM25 + Dense)",
        num_chunks=len(chunks),
        hit_rate_at_1=h1,
        hit_rate_at_3=h3,
        hit_rate_at_5=h5,
        mrr=mrr,
        ndcg_at_3=n3,
        ndcg_at_5=n5,
        mean_latency_ms=round(combined_latency_ms, 3),
    )


def _eval_hnsw_tradeoff(
    base_chunks: list[DocumentChunk],
    queries: list[str],
    expected_sections: list[str],
    embedder: EmbeddingBackend,
    num_distractors: int = 240,
) -> list[HNSWTradeoffRow]:
    """Compare Chroma HNSW (`search_ef` = 10, 50, 200) against exact brute-force cosine."""
    # Expand corpus with synthetic distractor riders/endorsements so HNSW graph traversal is non-trivial
    distractor_topics = [
        "Domiciliary hospitalization nursing schedule",
        "AYUSH inpatient yoga and naturopathy sub-limit",
        "Air ambulance emergency evacuation zone tariff",
        "Organ donor harvesting surgery administrative guideline",
        "Annual preventive master health checkup voucher",
        "Bariatric surgery BMI medical necessity criteria",
        "Modern oral chemotherapy outpatient daycare schedule",
        "Mental illness inpatient psychiatric ward protocol",
    ]
    distractors = [
        DocumentChunk(
            chunk_id=f"DIST-POL::p{(i % 20) + 1}::EX-{i:03d}::c{i}",
            doc_id="DIST-POL-SYNTH",
            doc_type="policy",
            page=(i % 20) + 1,
            section=f"EX-{i:03d}",
            source_file="synthetic_distractors.pdf",
            chunk_index=i,
            text=(
                f"Endorsement EX-{i:03d}: {distractor_topics[i % len(distractor_topics)]} "
                f"for synthetic regional zone {i % 12} with annual review schedule batch {i}."
            ),
        )
        for i in range(num_distractors)
    ]
    full_corpus = list(base_chunks) + distractors
    corpus_embs = np.array(
        embedder.embed_texts([c.text for c in full_corpus]), dtype=np.float32
    )
    query_embs = np.array(embedder.embed_texts(queries), dtype=np.float32)

    # Exact brute-force top-5 reference
    exact_top5_ids: list[set[str]] = []
    exact_ranked_secs: list[list[str]] = []
    exact_lats: list[float] = []
    for q_vec in query_embs:
        t0 = time.perf_counter()
        sims = corpus_embs @ q_vec
        top5 = [int(i) for i in np.argsort(-sims)[:5]]
        exact_lats.append((time.perf_counter() - t0) * 1000.0)
        exact_top5_ids.append({full_corpus[i].chunk_id for i in top5})
        exact_ranked_secs.append([full_corpus[i].section for i in top5])

    _, exact_h3, _, _, _, _ = _compute_ir_metrics(exact_ranked_secs, expected_sections)
    rows: list[HNSWTradeoffRow] = [
        HNSWTradeoffRow(
            index_label="Exact Brute-Force Cosine",
            corpus_size=len(full_corpus),
            hnsw_m=0,
            search_ef=0,
            recall_at_5_vs_exact=100.0,
            hit_rate_at_3=exact_h3,
            mean_latency_ms=round(sum(exact_lats) / max(1, len(exact_lats)), 3),
        )
    ]

    for ef in (10, 50, 200):
        store = ChromaVectorStore(
            embedder=embedder,
            collection_name=f"bench_hnsw_ef_{ef}",
            persist_dir=None,
            hnsw_m=16,
            hnsw_construction_ef=100,
            hnsw_search_ef=ef,
        )
        store.upsert_chunks(full_corpus)

        recalls: list[float] = []
        ranked_secs: list[list[str]] = []
        lats: list[float] = []
        for q_vec, exact_set in zip(query_embs, exact_top5_ids, strict=True):
            t0 = time.perf_counter()
            res = store._collection.query(
                query_embeddings=[q_vec.tolist()],
                n_results=5,
                include=["metadatas"],
            )
            lats.append((time.perf_counter() - t0) * 1000.0)
            got_ids = set((res.get("ids") or [[]])[0])
            got_metas = (res.get("metadatas") or [[]])[0]
            recalls.append(len(got_ids & exact_set) / 5.0)
            ranked_secs.append([str(m["section"]) for m in got_metas])

        _, h3, _, _, _, _ = _compute_ir_metrics(ranked_secs, expected_sections)
        rows.append(
            HNSWTradeoffRow(
                index_label=f"Chroma HNSW (ef={ef})",
                corpus_size=len(full_corpus),
                hnsw_m=16,
                search_ef=ef,
                recall_at_5_vs_exact=round(100.0 * sum(recalls) / max(1, len(recalls)), 2),
                hit_rate_at_3=h3,
                mean_latency_ms=round(sum(lats) / max(1, len(lats)), 3),
            )
        )

    return rows


def run_retrieval_benchmark(
    policies_dir: Path = DEFAULT_POLICIES_DIR,
    fast_offline: bool = False,
    output_json: str | Path | None = DEFAULT_BENCHMARK_JSON,
) -> dict[str, Any]:
    """Run complete CO3 retrieval benchmark and persist JSON results."""
    dataset = load_golden_set()
    all_items: list[dict[str, Any]] = dataset["items"]
    supported_items = [
        it for it in all_items if it["expected_decision"] != "REFUSE_UNSUPPORTED"
    ]
    unsupported_items = [
        it for it in all_items if it["expected_decision"] == "REFUSE_UNSUPPORTED"
    ]

    queries = [_build_query_text(it) for it in supported_items]
    expected_sections = [str(it["expected_clause_ref"]) for it in supported_items]
    unsupported_queries = [_build_query_text(it) for it in unsupported_items]

    embedder: EmbeddingBackend = (
        DeterministicHashEmbedder(dim=256)
        if fast_offline
        else SentenceTransformerEmbedder("sentence-transformers/all-MiniLM-L6-v2")
    )

    # 1. Retriever Comparison on standard 512/80 section-aware chunks
    base_chunks = _ingest_policy_pdfs(
        policies_dir=policies_dir, chunk_size=512, chunk_overlap=80, respect_sections=True
    )
    tfidf_row = _eval_tfidf(base_chunks, queries, expected_sections)
    bm25_row, bm25_ranks = _eval_bm25(base_chunks, queries, expected_sections)
    dense_row, dense_ranks, sup_top1_scores = _eval_dense(
        base_chunks,
        queries,
        expected_sections,
        embedder=embedder,
        label=f"Dense ({embedder.name.split('/')[-1]})",
    )
    hybrid_row = _eval_hybrid_rrf(
        base_chunks,
        bm25_ranks,
        dense_ranks,
        expected_sections,
        combined_latency_ms=bm25_row.mean_latency_ms + dense_row.mean_latency_ms,
    )
    retriever_rows = [tfidf_row, bm25_row, dense_row, hybrid_row]

    # 2. Chunk Size & Strategy Ablation (Dense)
    chunk_configs = [
        ("Section-Aware 256 / 40", 256, 40, True),
        ("Section-Aware 512 / 80", 512, 80, True),
        ("Section-Aware 1024 / 160", 1024, 160, True),
        ("Flat Sliding 512 / 80", 512, 80, False),
    ]
    chunk_rows: list[RetrieverMetricsRow] = []
    for lbl, c_size, c_ov, resp_sec in chunk_configs:
        c_chunks = _ingest_policy_pdfs(
            policies_dir=policies_dir,
            chunk_size=c_size,
            chunk_overlap=c_ov,
            respect_sections=resp_sec,
        )
        c_row, _, _ = _eval_dense(
            c_chunks, queries, expected_sections, embedder=embedder, label=lbl
        )
        chunk_rows.append(c_row)

    # 3. Chroma HNSW Recall-vs-Latency
    hnsw_rows = _eval_hnsw_tradeoff(
        base_chunks=base_chunks,
        queries=queries,
        expected_sections=expected_sections,
        embedder=embedder,
        num_distractors=60 if fast_offline else 240,
    )

    # 4. Supported vs Unsupported Similarity Calibration
    base_embs = np.array(
        embedder.embed_texts([c.text for c in base_chunks]), dtype=np.float32
    )
    unsup_top1_scores: list[float] = []
    for uq in unsupported_queries:
        uq_emb = np.array(embedder.embed_texts([uq])[0], dtype=np.float32)
        unsup_top1_scores.append(float(np.max(base_embs @ uq_emb)))

    calibration = {
        "supported_count": len(sup_top1_scores),
        "supported_mean_sim": round(float(np.mean(sup_top1_scores)), 4),
        "supported_min_sim": round(float(np.min(sup_top1_scores)), 4),
        "unsupported_count": len(unsup_top1_scores),
        "unsupported_mean_sim": round(float(np.mean(unsup_top1_scores)), 4),
        "unsupported_max_sim": round(float(np.max(unsup_top1_scores)), 4),
        "recommended_min_threshold": round(
            0.5 * (float(np.min(sup_top1_scores)) + float(np.max(unsup_top1_scores))),
            4,
        ),
    }

    report = {
        "evaluated_at_utc": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "embedder": embedder.name,
        "supported_queries": len(queries),
        "retriever_comparison": [asdict(r) for r in retriever_rows],
        "chunk_ablation": [asdict(r) for r in chunk_rows],
        "hnsw_tradeoff": [asdict(r) for r in hnsw_rows],
        "refusal_calibration": calibration,
    }

    if output_json is not None:
        out = Path(output_json)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


def format_retriever_table(rows: list[dict[str, Any]]) -> str:
    header = (
        f"| {'Method / Config':<28} | {'Chunks':>6} | {'Hit@1':>7} | {'Hit@3':>7} | "
        f"{'Hit@5':>7} | {'MRR':>7} | {'NDCG@3':>7} | {'NDCG@5':>7} | {'Latency':>9} |"
    )
    divider = (
        f"|{'-' * 30}|{'-' * 8}|{'-' * 9}|{'-' * 9}|"
        f"{'-' * 9}|{'-' * 9}|{'-' * 9}|{'-' * 9}|{'-' * 11}|"
    )
    lines = [header, divider]
    for r in rows:
        lines.append(
            f"| {r['label']:<28} | {r['num_chunks']:>6} | {r['hit_rate_at_1']:>6.2f}% | "
            f"{r['hit_rate_at_3']:>6.2f}% | {r['hit_rate_at_5']:>6.2f}% | "
            f"{r['mrr']:>7.4f} | {r['ndcg_at_3']:>7.4f} | {r['ndcg_at_5']:>7.4f} | "
            f"{r['mean_latency_ms']:>6.2f} ms |"
        )
    return "\n".join(lines)


def format_hnsw_table(rows: list[dict[str, Any]]) -> str:
    header = (
        f"| {'Index Setting':<26} | {'Corpus':>6} | {'M':>3} | {'search_ef':>9} | "
        f"{'Recall@5 vs Exact':>17} | {'Hit@3':>7} | {'Latency':>9} |"
    )
    divider = (
        f"|{'-' * 28}|{'-' * 8}|{'-' * 5}|{'-' * 11}|{'-' * 19}|{'-' * 9}|{'-' * 11}|"
    )
    lines = [header, divider]
    for r in rows:
        lines.append(
            f"| {r['index_label']:<26} | {r['corpus_size']:>6} | {r['hnsw_m']:>3} | "
            f"{r['search_ef']:>9} | {r['recall_at_5_vs_exact']:>16.2f}% | "
            f"{r['hit_rate_at_3']:>6.2f}% | {r['mean_latency_ms']:>6.3f} ms |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run ClaimShield v0.3 TF-IDF vs BM25 vs Dense + Chunk + HNSW benchmark."
    )
    parser.add_argument("--fast-offline", action="store_true")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args(argv)

    report = run_retrieval_benchmark(
        fast_offline=args.fast_offline,
        output_json=None if args.no_save else DEFAULT_BENCHMARK_JSON,
    )
    print(
        "=========================================================================================="
    )
    print(
        f"ClaimShield v0.3 (CO3) — Retrieval Benchmark ({report['embedder']}, N={report['supported_queries']} queries)"
    )
    print(
        "=========================================================================================="
    )
    print("\n1. RETRIEVER FAMILY COMPARISON (TF-IDF vs BM25 vs Dense vs Hybrid RRF)")
    print(format_retriever_table(report["retriever_comparison"]))
    print("\n2. CHUNK SIZE & OVERLAP ABLATION (Dense)")
    print(format_retriever_table(report["chunk_ablation"]))
    print("\n3. CHROMA HNSW RECALL-VS-LATENCY TRADEOFF")
    print(format_hnsw_table(report["hnsw_tradeoff"]))
    print("\n4. REFUSAL THRESHOLD CALIBRATION (Supported vs Unsupported Queries)")
    print(json.dumps(report["refusal_calibration"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
