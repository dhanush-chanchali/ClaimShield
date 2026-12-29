"""Policy & IRDAI Clause Retriever scaffold for ClaimShield.

Vector indexing (ChromaDB) and hybrid BM25 + dense retrieval are scheduled for CO2.
In v0.1 (CO1), this module exposes the typed ClauseChunk contract consumed by downstream evaluators.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ClauseChunk:
    """Represents an indexed policy clause chunk."""

    clause_id: str
    section_title: str
    text: str
    source_document: str


def retrieve_stub(query: str, top_k: int = 3) -> list[ClauseChunk]:
    """Placeholder retrieval interface for v0.1 architecture wiring."""
    _ = (query, top_k)
    return []
