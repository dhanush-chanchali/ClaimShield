"""Structured MongoDB call logger with automatic local JSONL fallback."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pymongo import MongoClient
from pymongo.collection import Collection
from pymongo.errors import PyMongoError

from services.model_service.schemas import CallLogRecord

LogSink = Literal["mongodb", "jsonl_fallback"]


class CallLogger:
    """Persists LLM call telemetry to MongoDB and falls back to local JSONL when offline."""

    def __init__(
        self,
        mongodb_uri: str | None = None,
        db_name: str = "claimshield",
        collection_name: str = "llm_call_logs",
        connect_timeout_ms: int = 1500,
        fallback_log_path: str | Path = "logs/llm_calls.jsonl",
        mongo_collection: Collection[dict[str, Any]] | Any | None = None,
    ) -> None:
        self.mongodb_uri = mongodb_uri
        self.db_name = db_name
        self.collection_name = collection_name
        self.connect_timeout_ms = connect_timeout_ms
        self.fallback_log_path = Path(fallback_log_path)
        self._collection = mongo_collection
        self._client: MongoClient[dict[str, Any]] | None = None
        self._mongo_disabled_until_reset = False

    def _get_collection(self) -> Any | None:
        """Lazily initialize MongoDB collection if a URI was supplied."""
        if self._collection is not None:
            return self._collection
        if self._mongo_disabled_until_reset or not self.mongodb_uri:
            return None
        try:
            self._client = MongoClient(
                self.mongodb_uri,
                serverSelectionTimeoutMS=self.connect_timeout_ms,
                connectTimeoutMS=self.connect_timeout_ms,
            )
            # Verify server reachability promptly so offline runs fail over fast.
            self._client.admin.command("ping")
            self._collection = self._client[self.db_name][self.collection_name]
            return self._collection
        except (PyMongoError, OSError):
            self._mongo_disabled_until_reset = True
            return None

    def log(self, record: CallLogRecord) -> LogSink:
        """Write structured telemetry record to MongoDB or local JSONL fallback."""
        payload = record.model_dump()
        collection = self._get_collection()
        if collection is not None:
            try:
                # Pass a copy because pymongo mutates dicts in-place by adding `_id`.
                collection.insert_one(dict(payload))
                return "mongodb"
            except (PyMongoError, OSError):
                self._mongo_disabled_until_reset = True
                self._collection = None

        self._write_jsonl_fallback(payload)
        return "jsonl_fallback"

    def _write_jsonl_fallback(self, payload: dict[str, Any]) -> None:
        """Append one JSON record line to the local fallback log file."""
        self.fallback_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.fallback_log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def close(self) -> None:
        """Close underlying MongoClient if owned by this logger."""
        if self._client is not None:
            self._client.close()
            self._client = None
