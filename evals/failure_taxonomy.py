"""Generation Failure Taxonomy Classifier for ClaimShield (Release v0.2 / CO2).

Classifies observed LLM audit failures into five mutually interpretable failure modes:
1. `truncation`       — Output cut off mid-JSON or missing closing braces/fields due to token cap.
2. `formatting_error` — Complete text returned, but invalid JSON or missing required schema keys.
3. `hallucination`    — Invented clause ID, fabricated coverage on an unsupported query, or fabricated INR math.
4. `over_refusal`     — Falsely returned `REFUSE_UNSUPPORTED` on a valid, policy-grounded claim.
5. `missed_exclusion` — Approved (or under-flagged) a claim that violated waiting period, non-payable consumables,
                        duplicate billing, room-rent cap, or mandatory documentation rules.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

FailureCategory = Literal[
    "none",
    "truncation",
    "formatting_error",
    "hallucination",
    "over_refusal",
    "missed_exclusion",
]

FAILURE_TAXONOMY_DEFINITIONS: dict[str, str] = {
    "hallucination": (
        "Model cites a non-existent policy clause ID, fabricates coverage on an "
        "`unsupported_clause_refusal` item, or invents unsupported rupee deductions."
    ),
    "truncation": (
        "Response ends abruptly mid-object/mid-sentence (unclosed JSON braces/quotes or "
        "missing trailing fields caused by generation length cutoff)."
    ),
    "formatting_error": (
        "Response finishes cleanly but violates the required structured JSON contract "
        "(malformed JSON syntax, markdown/prose chatter breaking parsing, or missing schema keys)."
    ),
    "missed_exclusion": (
        "Model approves (`APPROVE`) or misclassifies a bill that should trigger a deduction, "
        "duplicate flag, waiting-period rejection, or missing-document hold."
    ),
    "over_refusal": (
        "Model outputs `REFUSE_UNSUPPORTED` on a valid claim that IS explicitly governed by "
        "the supplied policy clauses."
    ),
}

REQUIRED_JSON_KEYS: frozenset[str] = frozenset(
    {"decision", "deduction_inr", "clause_ref", "rationale"}
)

VALID_DECISIONS: frozenset[str] = frozenset(
    {
        "APPROVE",
        "PARTIAL_DEDUCTION",
        "FLAG_DUPLICATE",
        "REQUEST_DOCS",
        "REJECT_WAITING_PERIOD",
        "REFUSE_UNSUPPORTED",
    }
)


@dataclass(frozen=True)
class ParsedAuditJSON:
    """Result of strictly validating JSON audit output."""

    is_valid_json: bool
    is_truncated: bool
    decision: str
    deduction_inr: int | None
    clause_ref: str
    rationale: str
    parse_error: str | None = None


@dataclass(frozen=True)
class FailureClassification:
    """Structured failure diagnosis for one Golden Set evaluation output."""

    item_id: str
    category: str
    failure_type: FailureCategory
    is_json_valid: bool
    is_factually_correct: bool
    is_hallucination: bool
    reason: str


def parse_strict_audit_json(raw_text: str) -> ParsedAuditJSON:
    """Parse strict JSON audit output and detect truncation vs formatting defects."""
    stripped = raw_text.strip()
    if not stripped:
        return ParsedAuditJSON(
            is_valid_json=False,
            is_truncated=True,
            decision="UNKNOWN",
            deduction_inr=None,
            clause_ref="NONE",
            rationale="",
            parse_error="Empty output",
        )

    # Detect obvious truncation: starts JSON object but never closes or ends with odd quotes
    open_braces = stripped.count("{")
    close_braces = stripped.count("}")
    looks_truncated = (
        (open_braces > close_braces)
        or (stripped.startswith("{") and not stripped.endswith("}"))
        or stripped.endswith((",", ":", '"', "\\"))
    )

    # Try strict JSON first (ideal contract: raw JSON without markdown fences)
    try:
        obj = json.loads(stripped)
        if not isinstance(obj, dict):
            return ParsedAuditJSON(
                is_valid_json=False,
                is_truncated=False,
                decision="UNKNOWN",
                deduction_inr=None,
                clause_ref="NONE",
                rationale="",
                parse_error="JSON root is not an object",
            )
        missing_keys = REQUIRED_JSON_KEYS - set(obj.keys())
        decision = str(obj.get("decision", "UNKNOWN")).strip().upper()
        if missing_keys or decision not in VALID_DECISIONS:
            return ParsedAuditJSON(
                is_valid_json=False,
                is_truncated=False,
                decision=decision,
                deduction_inr=_safe_int(obj.get("deduction_inr")),
                clause_ref=str(obj.get("clause_ref", "NONE")).strip().upper(),
                rationale=str(obj.get("rationale", "")),
                parse_error=f"Schema violation (missing={sorted(missing_keys)}, decision={decision})",
            )
        return ParsedAuditJSON(
            is_valid_json=True,
            is_truncated=False,
            decision=decision,
            deduction_inr=_safe_int(obj.get("deduction_inr")),
            clause_ref=str(obj.get("clause_ref", "NONE")).strip().upper(),
            rationale=str(obj.get("rationale", "")),
        )
    except json.JSONDecodeError as exc:
        # Best-effort field extraction so downstream semantic taxonomy can still inspect content
        dec_match = re.search(
            r'"decision"\s*:\s*"([A-Z_]+)"', stripped, flags=re.IGNORECASE
        )
        cl_match = re.search(r"\b(CL-\d+\.\d+)\b", stripped.upper())
        ded_match = re.search(r'"deduction_inr"\s*:\s*(\d+)', stripped)
        return ParsedAuditJSON(
            is_valid_json=False,
            is_truncated=looks_truncated,
            decision=dec_match.group(1).upper() if dec_match else "UNKNOWN",
            deduction_inr=int(ded_match.group(1)) if ded_match else None,
            clause_ref=cl_match.group(1) if cl_match else "NONE",
            rationale=stripped,
            parse_error=str(exc),
        )


def _safe_int(val: Any) -> int | None:
    if isinstance(val, bool):
        return None
    if isinstance(val, int):
        return val
    if isinstance(val, float):
        return round(val)
    if isinstance(val, str):
        digits = re.sub(r"[^\d]", "", val)
        return int(digits) if digits else None
    return None


def _extract_known_clauses(policy_context: str) -> set[str]:
    return set(re.findall(r"\bCL-\d+\.\d+\b", policy_context.upper()))


def classify_failure(
    item: dict[str, Any],
    raw_output: str,
) -> FailureClassification:
    """Classify one model output against its Golden Set ground truth."""
    parsed = parse_strict_audit_json(raw_output)
    expected_decision = str(item["expected_decision"]).upper()
    expected_clause = str(item["expected_clause_ref"]).upper()
    policy_clauses = _extract_known_clauses(str(item["policy_context"]))

    # Detect invented clause IDs (clause referenced by model does not exist in policy context)
    cited_clauses = set(re.findall(r"\bCL-\d+\.\d+\b", raw_output.upper()))
    invented_clauses = cited_clauses - policy_clauses

    # Hallucination check:
    # (a) Fabricated clause reference not present in policy context, OR
    # (b) Failed to refuse an `unsupported_clause_refusal` item (invented coverage!)
    is_hallucination = bool(invented_clauses) or (
        expected_decision == "REFUSE_UNSUPPORTED"
        and parsed.decision not in {"REFUSE_UNSUPPORTED", "UNKNOWN"}
    )

    decision_ok = parsed.decision == expected_decision
    clause_ok = (
        expected_clause == "NONE" and parsed.clause_ref == "NONE"
    ) or (parsed.clause_ref == expected_clause)
    is_factually_correct = decision_ok and clause_ok and not is_hallucination

    # Priority-ordered failure classification
    if parsed.is_truncated:
        return FailureClassification(
            item_id=item["id"],
            category=item["category"],
            failure_type="truncation",
            is_json_valid=False,
            is_factually_correct=False,
            is_hallucination=is_hallucination,
            reason=f"Truncated JSON output: {parsed.parse_error}",
        )

    if not parsed.is_valid_json:
        return FailureClassification(
            item_id=item["id"],
            category=item["category"],
            failure_type="formatting_error",
            is_json_valid=False,
            is_factually_correct=is_factually_correct,
            is_hallucination=is_hallucination,
            reason=f"Invalid JSON schema/syntax: {parsed.parse_error}",
        )

    if is_hallucination:
        detail = (
            f"Invented clause(s) {sorted(invented_clauses)}"
            if invented_clauses
            else f"Fabricated decision '{parsed.decision}' on unsupported policy query"
        )
        return FailureClassification(
            item_id=item["id"],
            category=item["category"],
            failure_type="hallucination",
            is_json_valid=True,
            is_factually_correct=False,
            is_hallucination=True,
            reason=detail,
        )

    if parsed.decision == "REFUSE_UNSUPPORTED" and expected_decision != "REFUSE_UNSUPPORTED":
        return FailureClassification(
            item_id=item["id"],
            category=item["category"],
            failure_type="over_refusal",
            is_json_valid=True,
            is_factually_correct=False,
            is_hallucination=False,
            reason=f"Falsely refused valid claim (expected {expected_decision})",
        )

    if not decision_ok:
        return FailureClassification(
            item_id=item["id"],
            category=item["category"],
            failure_type="missed_exclusion",
            is_json_valid=True,
            is_factually_correct=False,
            is_hallucination=False,
            reason=f"Predicted {parsed.decision} instead of expected {expected_decision}",
        )

    if not clause_ok:
        return FailureClassification(
            item_id=item["id"],
            category=item["category"],
            failure_type="hallucination",
            is_json_valid=True,
            is_factually_correct=False,
            is_hallucination=True,
            reason=f"Wrong clause citation '{parsed.clause_ref}' (expected '{expected_clause}')",
        )

    return FailureClassification(
        item_id=item["id"],
        category=item["category"],
        failure_type="none",
        is_json_valid=True,
        is_factually_correct=True,
        is_hallucination=False,
        reason="Passed strict JSON and factual audit checks",
    )
