"""Strict Pydantic v2 Domain Schemas for ClaimShield (Release v0.4 / CO4).

Defines validated contracts for:
- `PolicyClause`
- `BillLineItem`
- `AuditFinding`
- `AuditReport`
- `AppealDraft`
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

AuditDecision = Literal[
    "APPROVE",
    "PARTIAL_DEDUCTION",
    "FLAG_DUPLICATE",
    "REQUEST_DOCS",
    "REJECT_WAITING_PERIOD",
    "REFUSE_UNSUPPORTED",
]

BillCategory = Literal[
    "room_rent",
    "icu_rent",
    "associated_medical",
    "consumables",
    "pharmacy",
    "diagnostics",
    "implants",
    "surgical_package",
    "other",
]

AppealLanguageCode = Literal["en", "te", "hi"]

_CLAUSE_REF_RE = re.compile(r"^(?:NONE|[A-Z]{2}-\d+\.\d+)$")
_INLINE_CITE_RE = re.compile(r"^\[Policy:\s*p\.\d+,\s*§[A-Z]{2}-\d+\.\d+\]$")


class PolicyClause(BaseModel):
    """Canonical representation of an extracted health insurance policy clause."""

    model_config = ConfigDict(extra="forbid")

    clause_id: str = Field(..., min_length=3, max_length=24)
    title: str = Field(..., min_length=3, max_length=160)
    page: int = Field(..., ge=1)
    text: str = Field(..., min_length=10)
    doc_id: str = Field(..., min_length=2)
    sub_limit_inr: int | None = Field(default=None, ge=0)
    waiting_period_months: int | None = Field(default=None, ge=0, le=120)

    @field_validator("clause_id")
    @classmethod
    def _validate_clause_id(cls, value: str) -> str:
        upper = value.strip().upper()
        if not re.match(r"^[A-Z]{2}-\d+\.\d+$", upper):
            raise ValueError(f"Invalid clause_id '{value}'; expected format like 'CL-3.1'")
        return upper


class BillLineItem(BaseModel):
    """Single itemized hospital bill line item."""

    model_config = ConfigDict(extra="forbid")

    line_no: int = Field(..., ge=1)
    description: str = Field(..., min_length=2, max_length=300)
    category: BillCategory
    amount_inr: int = Field(..., ge=0)
    quantity: int = Field(default=1, ge=1)
    unit_price_inr: int | None = Field(default=None, ge=0)
    timestamp: str | None = Field(default=None, max_length=64)
    lab_order_id: str | None = Field(default=None, max_length=64)
    invoice_no: str | None = Field(default=None, max_length=64)


class AuditFinding(BaseModel):
    """Single grounded finding inside an `AuditReport`."""

    model_config = ConfigDict(extra="forbid")

    finding_id: str = Field(..., min_length=2, max_length=32)
    category: str = Field(..., min_length=2, max_length=64)
    decision: AuditDecision
    disallowed_amount_inr: int = Field(default=0, ge=0)
    clause_ref: str = Field(default="NONE")
    citation: str | None = Field(default=None)
    explanation: str = Field(..., min_length=5, max_length=600)
    tool_used: str | None = Field(default=None, max_length=64)

    @field_validator("clause_ref")
    @classmethod
    def _validate_clause_ref(cls, value: str) -> str:
        upper = value.strip().upper()
        if not _CLAUSE_REF_RE.match(upper):
            raise ValueError(
                f"clause_ref must be 'NONE' or match 'XX-N.N', got '{value}'"
            )
        return upper

    @field_validator("citation")
    @classmethod
    def _validate_citation(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        cleaned = value.strip()
        if not _INLINE_CITE_RE.match(cleaned):
            raise ValueError(
                f"citation must match '[Policy: p.X, §Y]', got '{cleaned}'"
            )
        return cleaned


class AuditReport(BaseModel):
    """Complete structured audit report combining policy grounding & tool-computed math."""

    model_config = ConfigDict(extra="forbid")

    bill_id: str = Field(..., min_length=2, max_length=64)
    policy_id: str = Field(..., min_length=2, max_length=64)
    overall_decision: AuditDecision
    total_billed_inr: int = Field(..., ge=0)
    total_disallowed_inr: int = Field(..., ge=0)
    net_payable_inr: int = Field(..., ge=0)
    findings: list[AuditFinding] = Field(default_factory=list)
    missing_documents: list[str] = Field(default_factory=list)
    refused: bool = False
    fallback_used: bool = False
    validation_attempts: int = Field(default=1, ge=1)

    @model_validator(mode="after")
    def _check_arithmetic_consistency(self) -> AuditReport:
        if self.total_disallowed_inr > self.total_billed_inr and self.total_billed_inr > 0:
            raise ValueError(
                f"total_disallowed_inr ({self.total_disallowed_inr}) cannot exceed "
                f"total_billed_inr ({self.total_billed_inr})"
            )
        expected_net = max(0, self.total_billed_inr - self.total_disallowed_inr)
        if self.net_payable_inr != expected_net:
            raise ValueError(
                f"Arithmetic invariant violated: net_payable_inr ({self.net_payable_inr}) "
                f"!= total_billed_inr - total_disallowed_inr ({expected_net})"
            )
        return self


class AppealDraft(BaseModel):
    """Structured multilingual appeal letter contesting disallowed deductions."""

    model_config = ConfigDict(extra="forbid")

    bill_id: str = Field(..., min_length=2, max_length=64)
    policy_id: str = Field(..., min_length=2, max_length=64)
    language: AppealLanguageCode
    subject: str = Field(..., min_length=5, max_length=200)
    salutation: str = Field(..., min_length=2, max_length=120)
    body: str = Field(..., min_length=20, max_length=4000)
    disputed_amount_inr: int = Field(..., ge=0)
    cited_clauses: list[str] = Field(default_factory=list)
    fallback_used: bool = False
