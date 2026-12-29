"""Strict Pydantic Structured-Output Runner with Bounded Retries & Safe Fallbacks (Release v0.4 / CO4)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from services.model_service.audit_schemas import (
    AppealDraft,
    AppealLanguageCode,
    AuditFinding,
    AuditReport,
)
from services.model_service.client import LLMClient
from services.model_service.schemas import ChatMessage

TModel = TypeVar("TModel", bound=BaseModel)

_JSON_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", flags=re.IGNORECASE)


@dataclass(frozen=True)
class StructuredGenerationResult[TModel: BaseModel]:
    """Validated Pydantic object plus retry & fallback telemetry."""

    data: TModel
    attempts: int
    used_fallback: bool
    validation_errors: list[str]


def _extract_json_candidate(raw_text: str) -> str:
    """Strip outer markdown fences if present while preserving strict schema validation."""
    stripped = raw_text.strip()
    if stripped.startswith("```"):
        stripped = _JSON_FENCE_RE.sub("", stripped).strip()
    return stripped


def safe_fallback_audit_report(
    bill_id: str,
    policy_id: str,
    total_billed_inr: int = 0,
    reason: str = "Structured LLM output failed strict Pydantic schema validation after bounded retries.",
    attempts: int = 1,
) -> AuditReport:
    """Fail-closed conservative fallback `AuditReport` (never silently approves!)."""
    return AuditReport(
        bill_id=bill_id,
        policy_id=policy_id,
        overall_decision="REQUEST_DOCS",
        total_billed_inr=max(0, total_billed_inr),
        total_disallowed_inr=0,
        net_payable_inr=max(0, total_billed_inr),
        findings=[
            AuditFinding(
                finding_id="F-FALLBACK",
                category="schema_validation_fallback",
                decision="REQUEST_DOCS",
                disallowed_amount_inr=0,
                clause_ref="NONE",
                citation=None,
                explanation=f"Manual TPA review required: {reason}",
                tool_used=None,
            )
        ],
        missing_documents=["Manual TPA verification due to automated output schema fallback"],
        refused=False,
        fallback_used=True,
        validation_attempts=max(1, attempts),
    )


def safe_fallback_appeal_draft(
    bill_id: str,
    policy_id: str,
    language: AppealLanguageCode,
    disputed_amount_inr: int,
    cited_clauses: list[str] | None = None,
) -> AppealDraft:
    """Safe deterministic multilingual fallback `AppealDraft` when JSON generation fails."""
    clauses = cited_clauses or []
    clause_str = ", ".join(clauses) if clauses else "applicable policy wording"
    templates: dict[AppealLanguageCode, tuple[str, str, str]] = {
        "en": (
            f"Request for Claim Reconsideration — Policy {policy_id} / Bill {bill_id}",
            "Dear Claims Grievance Officer,",
            (
                f"I respectfully request reconsideration of INR {disputed_amount_inr:,} deducted "
                f"on hospital bill {bill_id} under policy {policy_id} ({clause_str}). "
                "Please re-verify the itemized invoice and supporting medical records."
            ),
        ),
        "te": (
            f"క్లెయిమ్ పునఃపరిశీలన అభ్యర్థన — పాలసీ {policy_id} / బిల్లు {bill_id}",
            "గౌరవనీయ క్లెయిమ్స్ ఫిర్యాదు అధికారి గారికి,",
            (
                f"పాలసీ {policy_id} క్రింద ఆసుపత్రి బిల్లు {bill_id} పై తగ్గించిన రూ. {disputed_amount_inr:,} "
                f"మొత్తాన్ని ({clause_str}) దయచేసి పునఃపరిశీలించాలని అభ్యర్థిస్తున్నాను."
            ),
        ),
        "hi": (
            f"क्लेम पुनर्विचार अनुरोध — पॉलिसी {policy_id} / बिल {bill_id}",
            "आदरणीय क्लेम शिकायत अधिकारी महोदय,",
            (
                f"पॉलिसी {policy_id} के अंतर्गत अस्पताल बिल {bill_id} पर काटी गई INR {disputed_amount_inr:,} "
                f"राशि ({clause_str}) का कृपया पुनर्विचार करने का अनुरोध है।"
            ),
        ),
    }
    subject, salutation, body = templates[language]
    return AppealDraft(
        bill_id=bill_id,
        policy_id=policy_id,
        language=language,
        subject=subject,
        salutation=salutation,
        body=body,
        disputed_amount_inr=max(0, disputed_amount_inr),
        cited_clauses=clauses,
        fallback_used=True,
    )


class StructuredOutputRunner:
    """Executes LLM generation -> strict Pydantic validation -> bounded repair retries -> safe fallback."""

    def __init__(
        self,
        llm_client: LLMClient,
        max_validation_retries: int = 2,
    ) -> None:
        self.llm_client = llm_client
        self.max_validation_retries = max(0, max_validation_retries)

    def run(
        self,
        model_cls: type[TModel],
        system_prompt: str,
        user_prompt: str,
        fallback_factory: Callable[[int, list[str]], TModel],
        max_tokens: int = 384,
    ) -> StructuredGenerationResult[TModel]:
        """Request JSON matching `model_cls`, retry up to `max_validation_retries`, or invoke safe fallback."""
        messages: list[ChatMessage] = [
            ChatMessage(role="system", content=system_prompt),
            ChatMessage(role="user", content=user_prompt),
        ]
        errors: list[str] = []
        total_attempts = self.max_validation_retries + 1

        for attempt in range(1, total_attempts + 1):
            # ADR-001 decoding policy: T=0.0 on attempt 1, T=0.2/k=20/p=0.85 on repair retries
            temp = 0.0 if attempt == 1 else 0.2
            resp = self.llm_client.chat(
                messages=messages,
                temperature=temp,
                top_k=20,
                top_p=0.85,
                max_tokens=max_tokens,
            )
            candidate = _extract_json_candidate(resp.content)
            try:
                parsed = model_cls.model_validate_json(candidate)
                return StructuredGenerationResult(
                    data=parsed,
                    attempts=attempt,
                    used_fallback=False,
                    validation_errors=errors,
                )
            except (ValidationError, json.JSONDecodeError, ValueError) as exc:
                err_text = str(exc).splitlines()[0][:280]
                errors.append(f"Attempt {attempt}: {err_text}")
                if attempt < total_attempts:
                    messages.append(ChatMessage(role="assistant", content=resp.content))
                    messages.append(
                        ChatMessage(
                            role="user",
                            content=(
                                f"Your previous output failed strict Pydantic validation for {model_cls.__name__}: "
                                f"{err_text}. Return ONLY a valid raw JSON object matching the exact schema."
                            ),
                        )
                    )

        fallback_obj = fallback_factory(total_attempts, errors)
        return StructuredGenerationResult(
            data=fallback_obj,
            attempts=total_attempts,
            used_fallback=True,
            validation_errors=errors,
        )
