"""Langfuse Distributed Tracing with Safe Local Fallback & Cost Dashboard Aggregation (Release v1.0 / CO6).

Creates one trace per ClaimShield request propagating `trace_id` across:
  gateway -> rag_service -> model_service -> allow-listed Python tools

If `langfuse` is installed and `LANGFUSE_PUBLIC_KEY` + `LANGFUSE_SECRET_KEY` are configured,
spans and generations are exported to Langfuse Cloud / self-hosted Langfuse.
Whenever Langfuse is offline or unconfigured, traces safely persist to local JSONL
(`logs/langfuse_fallback_traces.jsonl`) and power the live Admin Governance Cost Dashboard.
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:
    from langfuse import Langfuse  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional runtime SDK
    Langfuse = None


@dataclass
class SpanRecord:
    """Single timed span inside a distributed ClaimShield trace."""

    span_id: str
    trace_id: str
    service: str
    name: str
    started_at: str
    latency_ms: float
    status: str = "ok"
    tokens_in: int = 0
    tokens_out: int = 0
    cost_usd: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class TraceRecord:
    """Complete request trace aggregating gateway, RAG, model, and tool spans."""

    trace_id: str
    name: str
    started_at: str
    route_tier: str = "unknown"
    privacy_mode: bool = False
    total_latency_ms: float = 0.0
    total_tokens_in: int = 0
    total_tokens_out: int = 0
    total_cost_usd: float = 0.0
    status: str = "ok"
    sink: str = "local_fallback"
    spans: list[SpanRecord] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


class TraceContext:
    """Active request trace passed across gateway -> RAG -> model -> tool calls."""

    def __init__(
        self,
        manager: TraceManager,
        name: str,
        trace_id: str | None = None,
        privacy_mode: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        self._manager = manager
        self.trace_id = trace_id or f"tr-{uuid.uuid4().hex[:16]}"
        self.name = name
        self.privacy_mode = privacy_mode
        self._start_perf = time.perf_counter()
        self.record = TraceRecord(
            trace_id=self.trace_id,
            name=name,
            started_at=datetime.now(UTC).isoformat(),
            privacy_mode=privacy_mode,
            metadata=dict(metadata or {}),
        )
        self._langfuse_trace: Any = manager._create_langfuse_trace(
            trace_id=self.trace_id,
            name=name,
            metadata=self.record.metadata,
        )

    def add_span(
        self,
        service: str,
        name: str,
        latency_ms: float,
        status: str = "ok",
        tokens_in: int = 0,
        tokens_out: int = 0,
        cost_usd: float = 0.0,
        metadata: dict[str, Any] | None = None,
    ) -> SpanRecord:
        span = SpanRecord(
            span_id=f"sp-{uuid.uuid4().hex[:10]}",
            trace_id=self.trace_id,
            service=service,
            name=name,
            started_at=datetime.now(UTC).isoformat(),
            latency_ms=round(max(0.0, latency_ms), 3),
            status=status,
            tokens_in=max(0, tokens_in),
            tokens_out=max(0, tokens_out),
            cost_usd=round(max(0.0, cost_usd), 8),
            metadata=dict(metadata or {}),
        )
        self.record.spans.append(span)
        self.record.total_tokens_in += span.tokens_in
        self.record.total_tokens_out += span.tokens_out
        self.record.total_cost_usd = round(self.record.total_cost_usd + span.cost_usd, 8)

        if self._langfuse_trace is not None:
            try:
                self._langfuse_trace.span(
                    name=f"{service}.{name}",
                    metadata={
                        **span.metadata,
                        "latency_ms": span.latency_ms,
                        "tokens_in": span.tokens_in,
                        "tokens_out": span.tokens_out,
                        "cost_usd": span.cost_usd,
                        "status": span.status,
                    },
                )
            except Exception:  # noqa: BLE001 - tracing must never crash production request
                self.record.sink = "local_fallback"
        return span

    def finish(
        self,
        status: str = "ok",
        route_tier: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> TraceRecord:
        self.record.total_latency_ms = round(
            (time.perf_counter() - self._start_perf) * 1000.0, 3
        )
        self.record.status = status
        if route_tier is not None:
            self.record.route_tier = route_tier
        if metadata:
            self.record.metadata.update(metadata)
        return self._manager._commit_trace(self.record, self._langfuse_trace)


class TraceManager:
    """Thread-safe Langfuse tracer with automatic offline JSONL fallback and cost metrics."""

    def __init__(
        self,
        fallback_path: str | Path = "logs/langfuse_fallback_traces.jsonl",
        max_memory_traces: int = 200,
    ) -> None:
        self.fallback_path = Path(fallback_path)
        self._lock = threading.Lock()
        self._recent: deque[TraceRecord] = deque(maxlen=max_memory_traces)
        self._total_requests = 0
        self._total_tokens_in = 0
        self._total_tokens_out = 0
        self._total_cost_usd = 0.0
        self._tier_counts: dict[str, int] = {}
        self._langfuse_client: Any = self._init_langfuse()

    @property
    def langfuse_enabled(self) -> bool:
        return self._langfuse_client is not None

    def _init_langfuse(self) -> Any:
        pub = os.getenv("LANGFUSE_PUBLIC_KEY", "").strip()
        sec = os.getenv("LANGFUSE_SECRET_KEY", "").strip()
        host = os.getenv("LANGFUSE_HOST", "https://cloud.langfuse.com").strip()
        if Langfuse is None or not pub or not sec or pub.startswith("your_"):
            return None
        try:
            return Langfuse(public_key=pub, secret_key=sec, host=host)
        except Exception:  # noqa: BLE001 - safe fallback if Langfuse unreachable
            return None

    def _create_langfuse_trace(
        self,
        trace_id: str,
        name: str,
        metadata: dict[str, Any],
    ) -> Any:
        if self._langfuse_client is None:
            return None
        try:
            return self._langfuse_client.trace(id=trace_id, name=name, metadata=metadata)
        except Exception:  # noqa: BLE001
            return None

    def start_trace(
        self,
        name: str,
        trace_id: str | None = None,
        privacy_mode: bool = False,
        metadata: dict[str, Any] | None = None,
    ) -> TraceContext:
        return TraceContext(
            manager=self,
            name=name,
            trace_id=trace_id,
            privacy_mode=privacy_mode,
            metadata=metadata,
        )

    def _commit_trace(self, record: TraceRecord, lf_trace: Any) -> TraceRecord:
        if lf_trace is not None and self._langfuse_client is not None:
            try:
                self._langfuse_client.flush()
                record.sink = "langfuse"
            except Exception:  # noqa: BLE001
                record.sink = "local_fallback"
        else:
            record.sink = "local_fallback"

        with self._lock:
            self._recent.appendleft(record)
            self._total_requests += 1
            self._total_tokens_in += record.total_tokens_in
            self._total_tokens_out += record.total_tokens_out
            self._total_cost_usd = round(self._total_cost_usd + record.total_cost_usd, 8)
            self._tier_counts[record.route_tier] = (
                self._tier_counts.get(record.route_tier, 0) + 1
            )

        self.fallback_path.parent.mkdir(parents=True, exist_ok=True)
        with self.fallback_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(record), ensure_ascii=False) + "\n")
        return record

    def get_dashboard_summary(self, daily_cost_cap_usd: float = 25.0) -> dict[str, Any]:
        """Return live telemetry snapshot for the Admin / Governance Cost Dashboard."""
        with self._lock:
            recent_list = [
                {
                    "trace_id": t.trace_id,
                    "name": t.name,
                    "started_at": t.started_at,
                    "route_tier": t.route_tier,
                    "privacy_mode": t.privacy_mode,
                    "total_latency_ms": t.total_latency_ms,
                    "total_tokens_in": t.total_tokens_in,
                    "total_tokens_out": t.total_tokens_out,
                    "total_cost_usd": t.total_cost_usd,
                    "status": t.status,
                    "sink": t.sink,
                    "span_count": len(t.spans),
                    "spans": [asdict(s) for s in t.spans],
                }
                for t in list(self._recent)[:25]
            ]
            return {
                "langfuse_connected": self.langfuse_enabled,
                "active_sink": "langfuse" if self.langfuse_enabled else "local_jsonl_fallback",
                "total_requests": self._total_requests,
                "total_tokens_in": self._total_tokens_in,
                "total_tokens_out": self._total_tokens_out,
                "total_cost_usd": round(self._total_cost_usd, 6),
                "daily_cost_cap_usd": daily_cost_cap_usd,
                "budget_utilization_pct": round(
                    100.0 * self._total_cost_usd / max(0.01, daily_cost_cap_usd), 2
                ),
                "tier_breakdown": dict(self._tier_counts),
                "recent_traces": recent_list,
            }


_GLOBAL_TRACER: TraceManager | None = None


def get_global_tracer() -> TraceManager:
    global _GLOBAL_TRACER
    if _GLOBAL_TRACER is None:
        _GLOBAL_TRACER = TraceManager()
    return _GLOBAL_TRACER
