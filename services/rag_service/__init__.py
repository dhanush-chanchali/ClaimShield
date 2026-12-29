"""ClaimShield RAG Service — PII Masking, PDF Ingestion, Chroma HNSW, and Grounded Audit RAG."""

from services.rag_service.ingestion import (
    CanonicalDocument,
    DocumentChunk,
    chunk_text_with_overlap,
    extract_pdf_pages,
    ingest_pdf_document,
)
from services.rag_service.pii_masker import PIIMasker, PIIMaskReport
from services.rag_service.rag_pipeline import (
    CitationRef,
    GroundedAuditResponse,
    GroundedRAGService,
    validate_inline_citations,
)
from services.rag_service.retriever import ClauseChunk, retrieve_stub
from services.rag_service.security_guard import (
    DocumentSanitizationResult,
    SecurityGuard,
    SecurityScanResult,
)
from services.rag_service.store import (
    CanonicalDocumentStore,
    ChromaVectorStore,
    DeterministicHashEmbedder,
    EmbeddingBackend,
    RetrievedChunk,
    SentenceTransformerEmbedder,
)

__all__ = [
    "CanonicalDocument",
    "CanonicalDocumentStore",
    "ChromaVectorStore",
    "CitationRef",
    "ClauseChunk",
    "DeterministicHashEmbedder",
    "DocumentChunk",
    "DocumentSanitizationResult",
    "EmbeddingBackend",
    "GroundedAuditResponse",
    "GroundedRAGService",
    "PIIMaskReport",
    "PIIMasker",
    "RetrievedChunk",
    "SecurityGuard",
    "SecurityScanResult",
    "SentenceTransformerEmbedder",
    "chunk_text_with_overlap",
    "extract_pdf_pages",
    "ingest_pdf_document",
    "retrieve_stub",
    "validate_inline_citations",
]
