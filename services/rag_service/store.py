"""Canonical Document Store (MongoDB + JSON fallback) and ChromaDB HNSW Vector Store (Release v0.3 / CO3)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Protocol

import chromadb
import numpy as np
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from sentence_transformers import SentenceTransformer

from services.rag_service.ingestion import CanonicalDocument, DocumentChunk


class EmbeddingBackend(Protocol):
    """Uniform protocol for dense text embedding models."""

    name: str

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a list of strings into L2-normalized float vectors."""


class SentenceTransformerEmbedder:
    """Dense embedding wrapper around `sentence-transformers` (default: `all-MiniLM-L6-v2`)."""

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
    ) -> None:
        self.name = model_name
        self._model = SentenceTransformer(model_name)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        vectors = self._model.encode(
            texts,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [vec.tolist() for vec in vectors]


class DeterministicHashEmbedder:
    """Fast offline lexical-hash embedding backend for lightweight unit testing (zero network)."""

    def __init__(self, dim: int = 256) -> None:
        self.name = f"hash-embed-{dim}"
        self.dim = dim

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        result: list[list[float]] = []
        for text in texts:
            vec = np.zeros(self.dim, dtype=np.float32)
            tokens = re.findall(r"[a-z0-9]+", text.lower())
            # Unigrams + character trigrams for robust fuzzy lexical overlap
            features = list(tokens) + [
                f"{tokens[i]}_{tokens[i + 1]}" for i in range(len(tokens) - 1)
            ]
            for feat in features:
                digest = hashlib.sha256(feat.encode("utf-8")).digest()
                bucket = int.from_bytes(digest[:4], "little") % self.dim
                sign = 1.0 if (digest[4] & 1) == 0 else -1.0
                vec[bucket] += sign
            norm = float(np.linalg.norm(vec))
            if norm > 0.0:
                vec /= norm
            result.append(vec.tolist())
        return result


class CanonicalDocumentStore:
    """Stores canonical ingested documents in MongoDB with seamless local JSON fallback."""

    def __init__(
        self,
        mongodb_uri: str | None = None,
        db_name: str = "claimshield",
        collection_name: str = "canonical_documents",
        connect_timeout_ms: int = 1500,
        fallback_path: str | Path = "logs/canonical_documents.json",
        mongo_collection: Any | None = None,
    ) -> None:
        self.mongodb_uri = mongodb_uri
        self.db_name = db_name
        self.collection_name = collection_name
        self.connect_timeout_ms = connect_timeout_ms
        self.fallback_path = Path(fallback_path)
        self._collection = mongo_collection
        self._client: MongoClient[dict[str, Any]] | None = None
        self._mongo_disabled = False

    def _get_collection(self) -> Any | None:
        if self._collection is not None:
            return self._collection
        if self._mongo_disabled or not self.mongodb_uri:
            return None
        try:
            self._client = MongoClient(
                self.mongodb_uri,
                serverSelectionTimeoutMS=self.connect_timeout_ms,
                connectTimeoutMS=self.connect_timeout_ms,
            )
            self._client.admin.command("ping")
            self._collection = self._client[self.db_name][self.collection_name]
            return self._collection
        except (PyMongoError, OSError):
            self._mongo_disabled = True
            return None

    def upsert_document(self, doc: CanonicalDocument) -> str:
        """Persist canonical document to MongoDB (or local JSON store if MongoDB is offline)."""
        payload = asdict(doc)
        col = self._get_collection()
        if col is not None:
            try:
                col.replace_one({"doc_id": doc.doc_id}, dict(payload), upsert=True)
                return "mongodb"
            except (PyMongoError, OSError):
                self._mongo_disabled = True
                self._collection = None

        self.fallback_path.parent.mkdir(parents=True, exist_ok=True)
        existing: dict[str, Any] = {}
        if self.fallback_path.is_file():
            try:
                existing = json.loads(self.fallback_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                existing = {}
        existing[doc.doc_id] = payload
        self.fallback_path.write_text(
            json.dumps(existing, indent=2), encoding="utf-8"
        )
        return "json_fallback"

    def get_document(self, doc_id: str) -> dict[str, Any] | None:
        col = self._get_collection()
        if col is not None:
            try:
                found = col.find_one({"doc_id": doc_id}, {"_id": 0})
                return dict(found) if found else None
            except (PyMongoError, OSError):
                self._mongo_disabled = True
        if self.fallback_path.is_file():
            data = json.loads(self.fallback_path.read_text(encoding="utf-8"))
            return data.get(doc_id)
        return None


@dataclass(frozen=True)
class RetrievedChunk:
    """Single retrieved chunk with cosine similarity score and provenance metadata."""

    chunk_id: str
    text: str
    score: float
    doc_id: str
    doc_type: str
    page: int
    section: str
    source_file: str


class ChromaVectorStore:
    """ChromaDB HNSW vector index storing chunk embeddings + metadata (`doc_id`, `page`, `section`, `doc_type`)."""

    def __init__(
        self,
        embedder: EmbeddingBackend,
        collection_name: str = "claimshield_clauses",
        persist_dir: str | Path | None = None,
        hnsw_m: int = 16,
        hnsw_construction_ef: int = 100,
        hnsw_search_ef: int = 50,
    ) -> None:
        self.embedder = embedder
        self.collection_name = collection_name
        if persist_dir is not None:
            persist_path = Path(persist_dir)
            persist_path.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(persist_path))
        else:
            self._client = chromadb.EphemeralClient()

        self._collection = self._client.get_or_create_collection(
            name=collection_name,
            metadata={
                "hnsw:space": "cosine",
                "hnsw:M": hnsw_m,
                "hnsw:construction_ef": hnsw_construction_ef,
                "hnsw:search_ef": hnsw_search_ef,
            },
        )

    def reset(self) -> None:
        """Drop and recreate the collection with the same HNSW configuration."""
        meta = dict(self._collection.metadata or {"hnsw:space": "cosine"})
        self._client.delete_collection(name=self.collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self.collection_name,
            metadata=meta,
        )

    def upsert_chunks(self, chunks: list[DocumentChunk]) -> int:
        """Embed and upsert `DocumentChunk` objects into Chroma HNSW."""
        if not chunks:
            return 0
        ids = [c.chunk_id for c in chunks]
        documents = [c.text for c in chunks]
        metadatas = [c.to_metadata() for c in chunks]
        embeddings = self.embedder.embed_texts(documents)
        self._collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
            embeddings=embeddings,
        )
        return len(chunks)

    def count(self) -> int:
        return int(self._collection.count())

    def query(
        self,
        query_text: str,
        top_k: int = 3,
        doc_type: str | None = None,
        doc_id: str | None = None,
    ) -> list[RetrievedChunk]:
        """Run HNSW cosine nearest-neighbor search and return ranked `RetrievedChunk`s."""
        total = self.count()
        if total == 0:
            return []
        q_emb = self.embedder.embed_texts([query_text])
        filters = [{k: v} for k, v in (("doc_type", doc_type), ("doc_id", doc_id)) if v is not None]
        where_filter = {"$and": filters} if len(filters) > 1 else (filters[0] if filters else None)
        res = self._collection.query(
            query_embeddings=q_emb,
            n_results=min(top_k, total),
            where=where_filter,
            include=["documents", "metadatas", "distances"],
        )

        ids = (res.get("ids") or [[]])[0]
        docs = (res.get("documents") or [[]])[0]
        metas = (res.get("metadatas") or [[]])[0]
        dists = (res.get("distances") or [[]])[0]

        hits: list[RetrievedChunk] = []
        for cid, txt, meta, dist in zip(ids, docs, metas, dists, strict=True):
            # Chroma cosine distance = 1 - cosine_similarity
            cosine_sim = round(max(-1.0, min(1.0, 1.0 - float(dist))), 4)
            hits.append(
                RetrievedChunk(
                    chunk_id=str(cid),
                    text=str(txt),
                    score=cosine_sim,
                    doc_id=str(meta["doc_id"]),
                    doc_type=str(meta["doc_type"]),
                    page=int(meta["page"]),
                    section=str(meta["section"]),
                    source_file=str(meta["source_file"]),
                )
            )
        return hits
