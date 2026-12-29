"""Gateway Governance Controls: Auth Stub, Rate Limiting, Cost Cap, Global Kill Switch, & HITL Queue (Release v1.0 / CO6)."""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime


@dataclass
class HITLReviewItem:
    """Flagged high-value or disputed claim queued for Human-in-the-Loop TPA review."""

    review_id: str
    trace_id: str
    bill_id: str
    policy_id: str
    total_billed_inr: int
    total_disallowed_inr: int
    claim_readiness_score: int
    overall_decision: str
    flagged_reason: str
    status: str = "PENDING"  # PENDING | APPROVED | OVERRIDDEN
    reviewer_note: str | None = None
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())
    resolved_at: str | None = None


class GovernanceState:
    """Thread-safe runtime governance state for the ClaimShield API Gateway."""

    def __init__(
        self,
        api_key: str | None = None,
        rate_limit_rpm: int = 120,
        daily_cost_cap_usd: float = 25.0,
        hitl_threshold_inr: int = 50000,
    ) -> None:
        self._lock = threading.Lock()
        self.api_key = api_key
        self.rate_limit_rpm = max(1, rate_limit_rpm)
        self.daily_cost_cap_usd = max(0.01, daily_cost_cap_usd)
        self.hitl_threshold_inr = max(0, hitl_threshold_inr)

        self.kill_switch_enabled: bool = False
        self.kill_switch_reason: str | None = None
        self.kill_switch_updated_at: str | None = None

        self._request_timestamps: dict[str, deque[float]] = {}
        self._daily_spend_usd: float = 0.0
        self._hitl_queue: dict[str, HITLReviewItem] = {}

    def verify_api_key(self, provided_key: str | None) -> bool:
        """Validate `X-API-Key` header when auth enforcement is enabled."""
        if not self.api_key:
            return True
        return provided_key == self.api_key

    def check_rate_limit(self, client_id: str) -> tuple[bool, int]:
        """Sliding 60-second window rate limiter returning `(allowed, remaining)`."""
        now = time.monotonic()
        with self._lock:
            bucket = self._request_timestamps.setdefault(client_id, deque())
            while bucket and now - bucket[0] > 60.0:
                bucket.popleft()
            if len(bucket) >= self.rate_limit_rpm:
                return False, 0
            bucket.append(now)
            return True, max(0, self.rate_limit_rpm - len(bucket))

    def set_kill_switch(self, enabled: bool, reason: str | None = None) -> dict[str, object]:
        with self._lock:
            self.kill_switch_enabled = enabled
            self.kill_switch_reason = reason if enabled else None
            self.kill_switch_updated_at = datetime.now(UTC).isoformat()
            return {
                "kill_switch_enabled": self.kill_switch_enabled,
                "reason": self.kill_switch_reason,
                "updated_at": self.kill_switch_updated_at,
            }

    def record_spend(self, cost_usd: float) -> float:
        with self._lock:
            self._daily_spend_usd = round(self._daily_spend_usd + max(0.0, cost_usd), 8)
            return self._daily_spend_usd

    def is_cost_cap_exceeded(self, projected_cost_usd: float = 0.0) -> bool:
        with self._lock:
            return (self._daily_spend_usd + projected_cost_usd) > self.daily_cost_cap_usd

    def enqueue_hitl(
        self,
        trace_id: str,
        bill_id: str,
        policy_id: str,
        total_billed_inr: int,
        total_disallowed_inr: int,
        claim_readiness_score: int,
        overall_decision: str,
        flagged_reason: str,
    ) -> HITLReviewItem:
        item = HITLReviewItem(
            review_id=f"HITL-{uuid.uuid4().hex[:8].upper()}",
            trace_id=trace_id,
            bill_id=bill_id,
            policy_id=policy_id,
            total_billed_inr=total_billed_inr,
            total_disallowed_inr=total_disallowed_inr,
            claim_readiness_score=claim_readiness_score,
            overall_decision=overall_decision,
            flagged_reason=flagged_reason,
        )
        with self._lock:
            self._hitl_queue[item.review_id] = item
        return item

    def resolve_hitl(
        self,
        review_id: str,
        action: str,
        reviewer_note: str,
    ) -> HITLReviewItem | None:
        with self._lock:
            item = self._hitl_queue.get(review_id)
            if item is None:
                return None
            item.status = "APPROVED" if action.upper() == "APPROVE" else "OVERRIDDEN"
            item.reviewer_note = reviewer_note
            item.resolved_at = datetime.now(UTC).isoformat()
            return item

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            queue_items = [asdict(v) for v in reversed(list(self._hitl_queue.values()))]
            return {
                "kill_switch_enabled": self.kill_switch_enabled,
                "kill_switch_reason": self.kill_switch_reason,
                "kill_switch_updated_at": self.kill_switch_updated_at,
                "rate_limit_rpm": self.rate_limit_rpm,
                "daily_cost_cap_usd": self.daily_cost_cap_usd,
                "daily_spend_usd": round(self._daily_spend_usd, 6),
                "hitl_threshold_inr": self.hitl_threshold_inr,
                "hitl_pending_count": sum(1 for q in queue_items if q["status"] == "PENDING"),
                "hitl_queue": queue_items,
            }
