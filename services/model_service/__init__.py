"""ClaimShield Model Service — Provider-agnostic LLM client & dual-sink telemetry."""

from services.model_service.attention import (
    MultiHeadAttention,
    create_causal_mask,
    scaled_dot_product_attention,
)
from services.model_service.audit_schemas import (
    AppealDraft,
    AuditFinding,
    AuditReport,
    BillLineItem,
    PolicyClause,
)
from services.model_service.client import LLMClient, LLMConfig, LLMProviderError
from services.model_service.logger import CallLogger
from services.model_service.pricing import estimate_cost_usd, estimate_tokens_fallback
from services.model_service.router import (
    TIER_ESTIMATED_COST_USD,
    LearnedRouter,
    RouteDecision,
    RouteTier,
)
from services.model_service.schemas import (
    CallLogRecord,
    ChatMessage,
    LLMRequest,
    LLMResponse,
)
from services.model_service.structured_output import (
    StructuredGenerationResult,
    StructuredOutputRunner,
    safe_fallback_appeal_draft,
    safe_fallback_audit_report,
)
from services.model_service.tools import (
    ALLOWED_TOOLS,
    ToolCallLogger,
    ToolCallLogRecord,
    ToolExecutor,
    ToolNotAllowedError,
    calc_bill_totals,
    calc_proportionate_deduction,
    check_irdai_non_payable,
    detect_duplicate_charges,
)

__all__ = [
    "ALLOWED_TOOLS",
    "TIER_ESTIMATED_COST_USD",
    "AppealDraft",
    "AuditFinding",
    "AuditReport",
    "BillLineItem",
    "CallLogRecord",
    "CallLogger",
    "ChatMessage",
    "LLMClient",
    "LLMConfig",
    "LLMProviderError",
    "LLMRequest",
    "LLMResponse",
    "LearnedRouter",
    "MultiHeadAttention",
    "PolicyClause",
    "RouteDecision",
    "RouteTier",
    "StructuredGenerationResult",
    "StructuredOutputRunner",
    "ToolCallLogRecord",
    "ToolCallLogger",
    "ToolExecutor",
    "ToolNotAllowedError",
    "calc_bill_totals",
    "calc_proportionate_deduction",
    "check_irdai_non_payable",
    "create_causal_mask",
    "detect_duplicate_charges",
    "estimate_cost_usd",
    "estimate_tokens_fallback",
    "safe_fallback_appeal_draft",
    "safe_fallback_audit_report",
    "scaled_dot_product_attention",
]
