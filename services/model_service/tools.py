"""Controlled, Allow-Listed Python Tool-Calling Layer for ClaimShield (Release v0.4 / CO4).

Architectural invariant: THE LLM NEVER PERFORMS ARITHMETIC.
All rupee totals, duplicate detections, proportionate room-rent deductions, and IRDAI
List-I consumable admissibility checks run inside deterministic, Pydantic-validated Python
functions registered on an explicit allow-list, with every invocation logged structurally.
"""

from __future__ import annotations

import json
import time
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from services.model_service.audit_schemas import BillLineItem


class ToolNotAllowedError(PermissionError):
    """Raised when an agent or untrusted prompt attempts to call a non-allow-listed tool."""


# =============================================================================
# Strict Pydantic Argument & Result Schemas
# =============================================================================


class CalcBillTotalsArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BillLineItem] = Field(..., min_length=1)


class CalcBillTotalsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_billed_inr: int
    item_count: int
    totals_by_category: dict[str, int]


class DetectDuplicateChargesArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BillLineItem] = Field(..., min_length=1)


class DuplicateFlag(BaseModel):
    model_config = ConfigDict(extra="forbid")
    duplicate_line_no: int
    original_line_no: int
    reason: str
    disallowed_amount_inr: int


class DetectDuplicateChargesResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    has_duplicates: bool
    duplicate_count: int
    duplicate_disallowance_inr: int
    flags: list[DuplicateFlag]


class CalcProportionateDeductionArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    room_charge: int = Field(..., ge=0, description="Actual occupied daily room rent (INR)")
    room_cap: int = Field(..., ge=0, description="Policy eligible daily room rent cap (INR)")
    eligible_fees: int = Field(
        ...,
        ge=0,
        description="Associated medical fees subject to proportionate deduction (surgeon, anaesthetist, OT — excluding pharmacy, diagnostics, implants, ICU)",
    )
    days: int = Field(default=1, ge=1, le=365)


class CalcProportionateDeductionResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cap_exceeded: bool
    excess_room_per_day_inr: int
    room_excess_total_inr: int
    deduction_ratio: float
    associated_fee_deduction_inr: int
    total_deduction_inr: int


class CheckIrdaiNonPayableArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_name: str = Field(..., min_length=2, max_length=300)
    consumables_rider_active: bool = False


class CheckIrdaiNonPayableResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_name: str
    is_irdai_list_1_non_payable: bool
    is_payable_after_riders: bool
    matched_keyword: str | None
    irdai_category: str
    clause_ref: str


class ToolCallLogRecord(BaseModel):
    """Structured telemetry record emitted for every tool invocation."""

    tool_name: str
    arguments: dict[str, Any]
    result: dict[str, Any] | None = None
    status: str
    error_message: str | None = None
    latency_ms: float
    timestamp: str = Field(default_factory=lambda: datetime.now(UTC).isoformat())


# =============================================================================
# Deterministic Python Tool Implementations
# =============================================================================

# Curated IRDAI Guidelines Annexure-I List-I routine non-payable consumables
IRDAI_LIST_1_NON_PAYABLE_KEYWORDS: tuple[str, ...] = (
    "examination gloves",
    "nitrile gloves",
    "non-sterile gloves",
    "gloves",
    "face mask",
    "surgical mask",
    "hand sanitizer",
    "sanitizer",
    "admission kit",
    "registration kit",
    "digital thermometer",
    "thermometer",
    "tissue roll",
    "tissue paper",
    "adult diaper",
    "baby diaper",
    "diaper",
    "toiletries",
    "attendant food",
    "attendant meal",
    "mineral water",
    "housekeeping kit",
    "shoe cover",
    "bed underpad",
    "underpad",
    "shaving kit",
    "razor kit",
    "plastic apron",
)

# Medical consumables covered when Consumables Shield Rider (E-11) is active
RIDER_COVERED_MEDICAL_CONSUMABLES: tuple[str, ...] = (
    "gloves",
    "mask",
    "sanitizer",
    "syringe",
    "gauze",
    "thermometer",
    "underpad",
    "shoe cover",
    "apron",
)

# Internal surgical implants explicitly payable under CL-5.3 (never List-I non-payable)
PAYABLE_IMPLANT_KEYWORDS: tuple[str, ...] = (
    "titanium",
    "locking plate",
    "bone screw",
    "intramedullary",
    "cardiac stent",
    "drug-eluting stent",
    "intraocular lens",
    "iol",
    "prosthesis",
)


def calc_bill_totals(items: list[BillLineItem | dict[str, Any]]) -> CalcBillTotalsResult:
    """Compute exact integer bill total and per-category subtotals (zero LLM arithmetic)."""
    validated = CalcBillTotalsArgs(
        items=[it if isinstance(it, BillLineItem) else BillLineItem(**it) for it in items]
    )
    by_cat: dict[str, int] = defaultdict(int)
    total = 0
    for item in validated.items:
        total += item.amount_inr
        by_cat[item.category] += item.amount_inr
    return CalcBillTotalsResult(
        total_billed_inr=total,
        item_count=len(validated.items),
        totals_by_category=dict(by_cat),
    )


def detect_duplicate_charges(
    items: list[BillLineItem | dict[str, Any]],
) -> DetectDuplicateChargesResult:
    """Detect exact duplicate line items, overlapping Ward+ICU rent, and surgical package unbundling."""
    validated = DetectDuplicateChargesArgs(
        items=[it if isinstance(it, BillLineItem) else BillLineItem(**it) for it in items]
    )
    flags: list[DuplicateFlag] = []
    seen_exact: dict[tuple[str, int, str], int] = {}
    seen_invoices: dict[str, int] = {}
    icu_dates: dict[str, int] = {}
    package_lines: list[BillLineItem] = [
        it
        for it in validated.items
        if it.category == "surgical_package" or "all-inclusive" in it.description.lower() or "package" in it.description.lower()
    ]

    # First index ICU dates so Ward+ICU overlap detection works regardless of row ordering
    for it in validated.items:
        desc_l = it.description.lower()
        date_key = (it.timestamp or "")[:10]
        if date_key and (it.category == "icu_rent" or "icu bed" in desc_l):
            icu_dates[date_key] = it.line_no

    for it in validated.items:
        desc_norm = " ".join(
            it.description.lower()
            .replace("(billed twice)", "")
            .replace("(duplicate posting)", "")
            .split()
        )
        ts_norm = (it.timestamp or "").strip()
        exact_key = (desc_norm, it.amount_inr, ts_norm)

        # 1. Duplicate invoice / lab order ID
        ref_id = (it.invoice_no or it.lab_order_id or "").strip().upper()
        if ref_id and ref_id in seen_invoices:
            flags.append(
                DuplicateFlag(
                    duplicate_line_no=it.line_no,
                    original_line_no=seen_invoices[ref_id],
                    reason=f"Duplicate billing reference ID '{ref_id}' on identical charge",
                    disallowed_amount_inr=it.amount_inr,
                )
            )
            continue
        if ref_id:
            seen_invoices[ref_id] = it.line_no

        # 2. Identical normalized description + amount + timestamp
        if exact_key in seen_exact:
            flags.append(
                DuplicateFlag(
                    duplicate_line_no=it.line_no,
                    original_line_no=seen_exact[exact_key],
                    reason=f"Duplicate charge for '{it.description}' at timestamp '{ts_norm or 'same window'}'",
                    disallowed_amount_inr=it.amount_inr,
                )
            )
            continue
        seen_exact[exact_key] = it.line_no

        # 3. Simultaneous Ward + ICU bed rent on overlapping calendar day
        date_key = ts_norm[:10]
        if (
            date_key
            and date_key in icu_dates
            and icu_dates[date_key] != it.line_no
            and ("ward room" in desc_norm or "simultaneously billed" in desc_norm)
        ):
            flags.append(
                DuplicateFlag(
                    duplicate_line_no=it.line_no,
                    original_line_no=icu_dates[date_key],
                    reason=f"Overlapping Ward room rent billed simultaneously during ICU occupancy ({date_key})",
                    disallowed_amount_inr=it.amount_inr,
                )
            )
            continue

        # 4. Unbundled surgeon / OT microscope fee alongside an active all-inclusive surgical package
        if package_lines and it not in package_lines and any(
            kw in desc_norm
            for kw in ("already included in package", "unbundled from package", "microscope usage fee")
        ):
            flags.append(
                DuplicateFlag(
                    duplicate_line_no=it.line_no,
                    original_line_no=package_lines[0].line_no,
                    reason=f"Unbundled fee already included in package line #{package_lines[0].line_no}",
                    disallowed_amount_inr=it.amount_inr,
                )
            )

    total_dup = sum(f.disallowed_amount_inr for f in flags)
    return DetectDuplicateChargesResult(
        has_duplicates=bool(flags),
        duplicate_count=len(flags),
        duplicate_disallowance_inr=total_dup,
        flags=flags,
    )


def calc_proportionate_deduction(
    room_charge: int,
    room_cap: int,
    eligible_fees: int,
    days: int = 1,
) -> CalcProportionateDeductionResult:
    """Compute IRDAI room-rent excess + proportionate deduction on eligible associated fees."""
    args = CalcProportionateDeductionArgs(
        room_charge=room_charge,
        room_cap=room_cap,
        eligible_fees=eligible_fees,
        days=days,
    )
    if args.room_charge <= args.room_cap or args.room_charge == 0:
        return CalcProportionateDeductionResult(
            cap_exceeded=False,
            excess_room_per_day_inr=0,
            room_excess_total_inr=0,
            deduction_ratio=0.0,
            associated_fee_deduction_inr=0,
            total_deduction_inr=0,
        )

    excess_per_day = args.room_charge - args.room_cap
    room_excess_total = excess_per_day * args.days
    ratio = excess_per_day / args.room_charge
    assoc_deduction = round(args.eligible_fees * ratio)
    total_deduction = room_excess_total + assoc_deduction

    return CalcProportionateDeductionResult(
        cap_exceeded=True,
        excess_room_per_day_inr=excess_per_day,
        room_excess_total_inr=room_excess_total,
        deduction_ratio=round(ratio, 4),
        associated_fee_deduction_inr=assoc_deduction,
        total_deduction_inr=total_deduction,
    )


def check_irdai_non_payable(
    item_name: str,
    consumables_rider_active: bool = False,
) -> CheckIrdaiNonPayableResult:
    """Check whether a hospital bill item is an IRDAI Annexure-I List-I non-payable consumable."""
    args = CheckIrdaiNonPayableArgs(
        item_name=item_name,
        consumables_rider_active=consumables_rider_active,
    )
    lower = args.item_name.lower()

    # Internal surgical implants are explicitly payable under CL-5.3
    for implant_kw in PAYABLE_IMPLANT_KEYWORDS:
        if implant_kw in lower:
            return CheckIrdaiNonPayableResult(
                item_name=args.item_name,
                is_irdai_list_1_non_payable=False,
                is_payable_after_riders=True,
                matched_keyword=implant_kw,
                irdai_category="payable_internal_implant",
                clause_ref="CL-5.3",
            )

    for kw in IRDAI_LIST_1_NON_PAYABLE_KEYWORDS:
        if kw in lower:
            is_medical_consumable = any(mk in lower for mk in RIDER_COVERED_MEDICAL_CONSUMABLES)
            payable_via_rider = args.consumables_rider_active and is_medical_consumable
            return CheckIrdaiNonPayableResult(
                item_name=args.item_name,
                is_irdai_list_1_non_payable=True,
                is_payable_after_riders=payable_via_rider,
                matched_keyword=kw,
                irdai_category="irdai_list_1_non_payable",
                clause_ref="CL-5.2",
            )

    return CheckIrdaiNonPayableResult(
        item_name=args.item_name,
        is_irdai_list_1_non_payable=False,
        is_payable_after_riders=True,
        matched_keyword=None,
        irdai_category="admissible_medical_expense",
        clause_ref="CL-1.1",
    )


# =============================================================================
# Allow-Listed Tool Executor with Pydantic Validation & Structured Telemetry
# =============================================================================

ALLOWED_TOOLS: dict[str, tuple[type[BaseModel], Callable[..., BaseModel]]] = {
    "calc_bill_totals": (CalcBillTotalsArgs, calc_bill_totals),
    "detect_duplicate_charges": (DetectDuplicateChargesArgs, detect_duplicate_charges),
    "calc_proportionate_deduction": (
        CalcProportionateDeductionArgs,
        calc_proportionate_deduction,
    ),
    "check_irdai_non_payable": (CheckIrdaiNonPayableArgs, check_irdai_non_payable),
}


class ToolCallLogger:
    """Logs every allow-listed tool invocation to MongoDB (or local JSONL fallback)."""

    def __init__(
        self,
        mongodb_uri: str | None = None,
        db_name: str = "claimshield",
        collection_name: str = "tool_call_logs",
        fallback_log_path: str | Path = "logs/tool_calls.jsonl",
        mongo_collection: Any | None = None,
    ) -> None:
        self.mongodb_uri = mongodb_uri
        self.db_name = db_name
        self.collection_name = collection_name
        self.fallback_log_path = Path(fallback_log_path)
        self._collection = mongo_collection
        self._mongo_disabled = False
        self.history: list[ToolCallLogRecord] = []

    def _get_collection(self) -> Any | None:
        if self._collection is not None:
            return self._collection
        if self._mongo_disabled or not self.mongodb_uri:
            return None
        try:
            client: MongoClient[dict[str, Any]] = MongoClient(
                self.mongodb_uri,
                serverSelectionTimeoutMS=1500,
                connectTimeoutMS=1500,
            )
            client.admin.command("ping")
            self._collection = client[self.db_name][self.collection_name]
            return self._collection
        except (PyMongoError, OSError):
            self._mongo_disabled = True
            return None

    def log(self, record: ToolCallLogRecord) -> str:
        self.history.append(record)
        payload = record.model_dump()
        col = self._get_collection()
        if col is not None:
            try:
                col.insert_one(dict(payload))
                return "mongodb"
            except (PyMongoError, OSError):
                self._mongo_disabled = True
                self._collection = None

        self.fallback_log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.fallback_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return "jsonl_fallback"


class ToolExecutor:
    """Controlled dispatcher enforcing strict allow-list, Pydantic validation, and logging."""

    def __init__(self, logger: ToolCallLogger | None = None) -> None:
        self.logger = logger or ToolCallLogger()

    @property
    def allow_list(self) -> tuple[str, ...]:
        return tuple(ALLOWED_TOOLS.keys())

    def execute(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Validate tool name against allow-list, validate args with Pydantic, run, and log."""
        t0 = time.perf_counter()
        if tool_name not in ALLOWED_TOOLS:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            self.logger.log(
                ToolCallLogRecord(
                    tool_name=tool_name,
                    arguments=arguments,
                    status="blocked_not_allowlisted",
                    error_message=f"Tool '{tool_name}' is not on the ClaimShield allow-list.",
                    latency_ms=latency_ms,
                )
            )
            raise ToolNotAllowedError(
                f"Blocked unauthorized tool call '{tool_name}'. Allowed tools: {list(ALLOWED_TOOLS)}"
            )

        args_schema, fn = ALLOWED_TOOLS[tool_name]
        try:
            validated_args = args_schema.model_validate(arguments)
            result_model = fn(**validated_args.model_dump())
            result_dict = result_model.model_dump()
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            self.logger.log(
                ToolCallLogRecord(
                    tool_name=tool_name,
                    arguments=validated_args.model_dump(),
                    result=result_dict,
                    status="success",
                    latency_ms=latency_ms,
                )
            )
            return result_dict
        except Exception as exc:
            latency_ms = round((time.perf_counter() - t0) * 1000.0, 3)
            self.logger.log(
                ToolCallLogRecord(
                    tool_name=tool_name,
                    arguments=arguments,
                    status="validation_error",
                    error_message=str(exc)[:300],
                    latency_ms=latency_ms,
                )
            )
            raise
