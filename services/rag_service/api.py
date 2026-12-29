"""ClaimShield RAG Microservice — FastAPI OpenAPI Service (Port 8001, Release v1.0 / CO6).

Exposes:
- `GET  /health`
- `POST /v1/pii/mask`        — Local reversible PII masking
- `POST /v1/documents/upload` — Multipart PDF upload -> extract tables -> mask PII -> MongoDB + Chroma HNSW
- `POST /v1/retrieve`        — Hybrid BM25 + Chroma HNSW cosine retrieval with provenance metadata
- `POST /v1/rag/audit`       — Grounded RAG audit with strict `[Policy: p.X, §Y]` citations & refusal gate
"""

from __future__ import annotations

import os
import re
import tempfile
import time
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from rank_bm25 import BM25Okapi

from services.observability import TraceManager, get_global_tracer
from services.rag_service.ingestion import DocumentChunk, ingest_pdf_document
from services.rag_service.pii_masker import PIIMasker
from services.rag_service.rag_pipeline import GroundedRAGService
from services.rag_service.store import (
    CanonicalDocumentStore,
    ChromaVectorStore,
    DeterministicHashEmbedder,
    EmbeddingBackend,
    SentenceTransformerEmbedder,
)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent


class PIIMaskRequest(BaseModel):
    text: str = Field(..., min_length=1)
    extra_patient_names: list[str] = Field(default_factory=list)


class PIIMaskResponse(BaseModel):
    masked_text: str
    counts_by_type: dict[str, int]
    total_masked: int


class RetrieveRequest(BaseModel):
    query: str = Field(..., min_length=2)
    top_k: int = Field(default=3, ge=1, le=10)
    doc_type: Literal["policy", "hospital_bill"] | None = "policy"
    use_hybrid_rrf: bool = True


class RetrievedChunkDTO(BaseModel):
    chunk_id: str
    doc_id: str
    doc_type: str
    page: int
    section: str
    source_file: str
    citation_tag: str
    score: float
    text: str


class RetrieveResponse(BaseModel):
    trace_id: str
    query_masked: str
    chunks: list[RetrievedChunkDTO]
    latency_ms: float


class UploadDocumentResponse(BaseModel):
    trace_id: str
    doc_id: str
    doc_type: str
    source_file: str
    num_pages: int
    chunks_indexed: int
    canonical_sink: str
    pii_counts: dict[str, int]


class RAGServiceAuditRequest(BaseModel):
    question: str = Field(..., min_length=3)
    bill_context: str = ""
    top_k: int = Field(default=3, ge=1, le=10)


class RAGServiceAuditResponse(BaseModel):
    trace_id: str
    decision: str
    refused: bool
    refusal_reason: str | None
    answer: str
    citations: list[dict[str, object]]
    max_similarity: float
    pii_masked_counts: dict[str, int]


def _build_default_embedder() -> EmbeddingBackend:
    if os.getenv("CLAIMSHIELD_FAST_EMBEDDER", "0") == "1":
        return DeterministicHashEmbedder(dim=256)
    try:
        return SentenceTransformerEmbedder("sentence-transformers/all-MiniLM-L6-v2")
    except Exception:  # noqa: BLE001 - safe offline fallback
        return DeterministicHashEmbedder(dim=256)


def create_rag_app(
    vector_store: ChromaVectorStore | None = None,
    canonical_store: CanonicalDocumentStore | None = None,
    tracer: TraceManager | None = None,
    seed_sample_policies: bool = True,
) -> FastAPI:
    """Create the ClaimShield RAG & PII Microservice FastAPI app."""
    api = FastAPI(
        title="ClaimShield RAG & PII Microservice",
        version="1.0.0",
        description="PDF/table ingestion, reversible local PII masking, MongoDB + Chroma HNSW hybrid RAG.",
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    active_tracer = tracer or get_global_tracer()
    doc_store = canonical_store or CanonicalDocumentStore(
        mongodb_uri=os.getenv("MONGODB_URI"),
    )
    if vector_store is None:
        embedder = _build_default_embedder()
        persist_dir = os.getenv("CHROMA_PERSIST_DIR") or None
        vec_store = ChromaVectorStore(
            embedder=embedder,
            collection_name="claimshield_v1_clauses",
            persist_dir=persist_dir,
            hnsw_m=16,
            hnsw_construction_ef=100,
            hnsw_search_ef=50,
        )
    else:
        vec_store = vector_store

    # In-memory chunk registry for Hybrid BM25 + Dense RRF
    indexed_chunks: dict[str, DocumentChunk] = {}

    def _index_pdf(path: Path, doc_type: Literal["policy", "hospital_bill"], doc_id: str | None = None, mask_pii: bool = True) -> tuple[str, int, int, str, dict[str, int]]:
        try:
            canonical, chunks, _ = ingest_pdf_document(
                pdf_path=path,
                doc_type=doc_type,
                doc_id=doc_id,
                chunk_size=256 if doc_type == "policy" else 512,
                chunk_overlap=40 if doc_type == "policy" else 80,
                mask_pii=mask_pii,
            )
        except Exception as exc:  # pdfplumber raises many unrelated types on damaged files
            raise HTTPException(status_code=422, detail="Could not read this PDF.") from exc
        sink = doc_store.upsert_document(canonical)
        count = vec_store.upsert_chunks(chunks)
        for ch in chunks:
            indexed_chunks[ch.chunk_id] = ch
        return canonical.doc_id, canonical.num_pages, count, sink, canonical.pii_counts

    if seed_sample_policies:
        policies_dir = ROOT_DIR / "data" / "sample" / "policies"
        if policies_dir.is_dir():
            for pdf in sorted(policies_dir.glob("*.pdf")):
                _index_pdf(pdf, doc_type="policy", mask_pii=False)

    rag_pipeline = GroundedRAGService(
        vector_store=vec_store,
        min_similarity_threshold=(
            0.15 if isinstance(vec_store.embedder, DeterministicHashEmbedder) else 0.452
        ),
        top_k=3,
    )

    @api.get("/health")
    def health() -> dict[str, object]:
        return {
            "service": "claimshield-rag-service",
            "version": "1.0.0",
            "status": "ok",
            "indexed_chunks": vec_store.count(),
            "embedder": vec_store.embedder.name,
        }

    @api.post("/v1/pii/mask", response_model=PIIMaskResponse)
    def mask_pii_endpoint(req: PIIMaskRequest) -> PIIMaskResponse:
        masker = PIIMasker(extra_patient_names=req.extra_patient_names)
        rep = masker.mask(req.text)
        return PIIMaskResponse(
            masked_text=rep.masked_text,
            counts_by_type=rep.counts_by_type,
            total_masked=rep.total_masked,
        )

    @api.post("/v1/documents/upload", response_model=UploadDocumentResponse)
    async def upload_document(
        file: Annotated[UploadFile, File()],
        doc_type: Annotated[Literal["policy", "hospital_bill"], Form()] = "policy",
        doc_id: Annotated[str | None, Form()] = None,
        mask_pii: Annotated[bool, Form()] = True,
        x_claimshield_trace_id: Annotated[str | None, Header()] = None,
    ) -> UploadDocumentResponse:
        trace = active_tracer.start_trace(
            name="rag.document_upload",
            trace_id=x_claimshield_trace_id,
            metadata={"filename": file.filename, "doc_type": doc_type},
        )
        t0 = time.perf_counter()
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="Uploaded PDF file is empty.")

        filename = Path(file.filename or "upload.pdf").name
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_pdf = Path(tmp_dir) / filename
            tmp_pdf.write_bytes(raw_bytes)
            resolved_id, num_pages, chunks_count, sink, pii_counts = _index_pdf(
                tmp_pdf,
                doc_type=doc_type,
                doc_id=doc_id,
                mask_pii=mask_pii,
            )

        lat_ms = (time.perf_counter() - t0) * 1000.0
        trace.add_span(
            service="rag_service",
            name="ingest_pdf",
            latency_ms=lat_ms,
            metadata={"doc_id": resolved_id, "chunks": chunks_count, "pii_counts": pii_counts},
        )
        trace.finish(status="ok", route_tier="rag_pipeline")

        return UploadDocumentResponse(
            trace_id=trace.trace_id,
            doc_id=resolved_id,
            doc_type=doc_type,
            source_file=filename,
            num_pages=num_pages,
            chunks_indexed=chunks_count,
            canonical_sink=sink,
            pii_counts=pii_counts,
        )

    @api.post("/v1/retrieve", response_model=RetrieveResponse)
    def retrieve_chunks(
        req: RetrieveRequest,
        x_claimshield_trace_id: str | None = Header(default=None),
    ) -> RetrieveResponse:
        trace = active_tracer.start_trace(
            name="rag.retrieve",
            trace_id=x_claimshield_trace_id,
        )
        t0 = time.perf_counter()
        masker = PIIMasker()
        masked_q = masker.mask(req.query).masked_text

        dense_hits = vec_store.query(
            query_text=masked_q,
            top_k=max(req.top_k * 2, 6),
            doc_type=req.doc_type,
        )

        # Optional Hybrid RRF combining Chroma HNSW dense scores + BM25 lexical ranks
        final_hits = dense_hits[: req.top_k]
        if req.use_hybrid_rrf and indexed_chunks:
            pool = [
                ch
                for ch in indexed_chunks.values()
                if req.doc_type is None or ch.doc_type == req.doc_type
            ]
            if pool:
                tok_corpus = [re.findall(r"[a-z0-9]+", ch.text.lower()) for ch in pool]
                bm25 = BM25Okapi(tok_corpus)
                q_toks = re.findall(r"[a-z0-9]+", masked_q.lower())
                bm_scores = bm25.get_scores(q_toks)
                bm_ranked = sorted(
                    range(len(pool)), key=lambda i: bm_scores[i], reverse=True
                )[: max(req.top_k * 2, 6)]

                rrf: dict[str, float] = {}
                dense_by_id = {h.chunk_id: h for h in dense_hits}
                for rank, h in enumerate(dense_hits, start=1):
                    rrf[h.chunk_id] = rrf.get(h.chunk_id, 0.0) + 1.0 / (60 + rank)
                for rank, idx in enumerate(bm_ranked, start=1):
                    cid = pool[idx].chunk_id
                    rrf[cid] = rrf.get(cid, 0.0) + 1.0 / (60 + rank)

                ordered_ids = [
                    cid for cid, _ in sorted(rrf.items(), key=lambda kv: kv[1], reverse=True)
                ][: req.top_k]
                fused = []
                for cid in ordered_ids:
                    if cid in dense_by_id:
                        fused.append(dense_by_id[cid])
                    elif cid in indexed_chunks:
                        ch = indexed_chunks[cid]
                        from services.rag_service.store import RetrievedChunk

                        fused.append(
                            RetrievedChunk(
                                chunk_id=ch.chunk_id,
                                text=ch.text,
                                score=0.55,
                                doc_id=ch.doc_id,
                                doc_type=ch.doc_type,
                                page=ch.page,
                                section=ch.section,
                                source_file=ch.source_file,
                            )
                        )
                final_hits = fused

        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        trace.add_span(
            service="rag_service",
            name="hybrid_retrieve",
            latency_ms=lat_ms,
            metadata={"top_k": req.top_k, "returned": len(final_hits)},
        )
        trace.finish(status="ok", route_tier="rag_pipeline")

        return RetrieveResponse(
            trace_id=trace.trace_id,
            query_masked=masked_q,
            chunks=[
                RetrievedChunkDTO(
                    chunk_id=h.chunk_id,
                    doc_id=h.doc_id,
                    doc_type=h.doc_type,
                    page=h.page,
                    section=h.section,
                    source_file=h.source_file,
                    citation_tag=f"[Policy: p.{h.page}, §{h.section}]",
                    score=h.score,
                    text=h.text,
                )
                for h in final_hits
            ],
            latency_ms=lat_ms,
        )

    @api.post("/v1/rag/audit", response_model=RAGServiceAuditResponse)
    def rag_audit(
        req: RAGServiceAuditRequest,
        x_claimshield_trace_id: str | None = Header(default=None),
    ) -> RAGServiceAuditResponse:
        trace = active_tracer.start_trace(
            name="rag.audit",
            trace_id=x_claimshield_trace_id,
        )
        t0 = time.perf_counter()
        result = rag_pipeline.audit(
            question=req.question,
            bill_context=req.bill_context,
            top_k=req.top_k,
        )
        lat_ms = (time.perf_counter() - t0) * 1000.0
        trace.add_span(
            service="rag_service",
            name="grounded_audit",
            latency_ms=lat_ms,
            metadata={"decision": result.decision, "refused": result.refused},
        )
        trace.finish(status="ok", route_tier="rag_pipeline")

        return RAGServiceAuditResponse(
            trace_id=trace.trace_id,
            decision=result.decision,
            refused=result.refused,
            refusal_reason=result.refusal_reason,
            answer=result.answer,
            citations=[
                {
                    "tag": c.format_tag(),
                    "page": c.page,
                    "section": c.section,
                    "doc_id": c.doc_id,
                    "score": c.score,
                }
                for c in result.citations
            ],
            max_similarity=result.max_similarity,
            pii_masked_counts=result.pii_masked_counts,
        )

    return api


app = create_rag_app(seed_sample_policies=True)
