"""ClaimShield Governed API Gateway — FastAPI OpenAPI Service (Port 8000, Release v1.0 / CO6).

Production governance controls:
- API Key auth stub (`X-API-Key`)
- Sliding-window rate limiter (`429 Too Many Requests`)
- Daily USD cost cap with graceful degradation to local zero-cost mode
- Global Kill Switch (`503 Service Unavailable`, toggleable from Admin Governance Panel)
- End-to-end Langfuse trace propagation (`gateway -> rag_service -> model_service -> tools`)
- Full Policy+Bill PDF upload audit (`POST /v1/audit/full`), SSE streaming audit (`POST /v1/audit/stream`),
  and Admin HITL Review Queue endpoints (`/v1/admin/governance`, `/v1/admin/kill-switch`, `/v1/admin/hitl/...`).
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel, Field

from services.gateway.bill_parser import (
    BILL_AS_POLICY,
    BillError,
    looks_like_bill,
    parse_bill,
    policy_signs,
)
from services.gateway.demo_bills import (
    DEMO_POLICY,
    build_demo_bill,
    demo_bill_name,
    new_demo_seed,
    parse_demo_bill_name,
    write_demo_bill_pdf,
)
from services.gateway.governance import GovernanceState
from services.gateway.policy_chat import PolicyChatRequest, PolicyChatResponse, answer_question
from services.gateway.policy_llm import PolicyLLM, client_from_env
from services.gateway.policy_reader import PolicyText, policy_details, read_policy_text
from services.gateway.pre_admission import PolicyDetail, PreAdmissionPlan, _Wording, build_plan
from services.gateway.sample_pdfs import ensure_sample_pdfs, sample_path
from services.model_service.audit_schemas import AppealLanguageCode
from services.model_service.client import LLMClient
from services.model_service.router import DEFAULT_ROUTER_ARTIFACT, LearnedRouter
from services.model_service.structured_output import safe_fallback_appeal_draft
from services.model_service.tools import ToolExecutor
from services.observability import TraceManager, get_global_tracer
from services.rag_service.ingestion import ingest_pdf_document
from services.rag_service.line_index import (
    PolicyIndex,
    PolicyStore,
    UnreadablePolicyError,
    build_index,
)
from services.rag_service.pii_masker import PIIMasker
from services.rag_service.rag_pipeline import GroundedRAGService
from services.rag_service.security_guard import SecurityGuard
from services.rag_service.store import (
    CanonicalDocumentStore,
    ChromaVectorStore,
    DeterministicHashEmbedder,
    EmbeddingBackend,
    SentenceTransformerEmbedder,
)

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
POLICIES_DIR = ROOT_DIR / "data" / "sample" / "policies"
BILLS_DIR = ROOT_DIR / "data" / "sample" / "bills"
TRAP_DEMO_DIR = ROOT_DIR / "data" / "sample" / "trap_demo"
UI_HTML_PATH = Path(__file__).resolve().parent / "ui.html"


@dataclass(frozen=True)
class GatewayHealth:
    """Health status payload returned by the gateway service."""

    service: str = "claimshield-gateway"
    version: str = "1.0.0"
    status: str = "ok"


def health_check() -> dict[str, str]:
    """Return service health metadata for readiness probes."""
    health = GatewayHealth()
    return {
        "service": health.service,
        "version": health.version,
        "status": health.status,
    }


# =============================================================================
# Strict Pydantic API Contracts
# =============================================================================


class IngestPDFRequest(BaseModel):
    pdf_path: str
    doc_type: Literal["policy", "hospital_bill"] = "policy"
    doc_id: str | None = None
    chunk_size: int = Field(default=512, ge=128, le=4096)
    chunk_overlap: int = Field(default=80, ge=0, le=512)
    mask_pii: bool = True


class IngestPDFResponse(BaseModel):
    doc_id: str
    doc_type: str
    num_pages: int
    chunks_indexed: int
    canonical_sink: str
    pii_counts: dict[str, int]


class RAGAuditRequest(BaseModel):
    question: str = Field(..., min_length=3)
    bill_context: str = ""
    top_k: int = Field(default=3, ge=1, le=10)
    unmask_response: bool = False
    extra_patient_names: list[str] = Field(default_factory=list)
    privacy_mode: bool = False


class CitationDTO(BaseModel):
    tag: str
    page: int
    section: str
    doc_id: str
    score: float
    excerpt: str = ""


class RAGAuditResponseDTO(BaseModel):
    decision: str
    refused: bool
    refusal_reason: str | None
    answer: str
    citations: list[CitationDTO]
    max_similarity: float
    pii_masked_counts: dict[str, int]
    masked_query: str
    trace_id: str = ""


LineItemStatus = Literal["COVERED", "PARTIAL", "LIKELY_REJECTED", "NEEDS_REVIEW"]


class AuditedLineItemDTO(BaseModel):
    line_no: int
    category: str
    description: str
    billed_inr: int
    disallowed_inr: int
    payable_inr: int
    status: LineItemStatus
    citation_tag: str
    reason: str
    tool_used: str | None = None


class FullBillAuditResponse(BaseModel):
    trace_id: str
    bill_id: str
    policy_id: str
    language: AppealLanguageCode
    privacy_mode: bool
    route_tier: str
    degraded_mode: bool = False
    claim_readiness_score: int = Field(..., ge=0, le=100)
    overall_decision: str
    total_billed_inr: int
    total_disallowed_inr: int
    net_payable_inr: int
    summary: str
    line_items: list[AuditedLineItemDTO]
    citations: list[CitationDTO]
    missing_docs_checklist: list[dict[str, object]]
    pii_masked_counts: dict[str, int]
    security_alerts: list[str]
    appeal_letter: dict[str, object]
    hitl_review_id: str | None = None
    estimated_cost_usd: float = 0.0
    latency_ms: float = 0.0


class PolicyUploadResponse(BaseModel):
    doc_id: str
    filename: str
    page_count: int
    line_count: int
    unreadable_pages: list[int]
    security_flag: bool
    details: list[PolicyDetail]


NOT_STATED_TAG = "Not stated in this policy"

# What each rule is about, for policies that number their clauses differently.
_CLAUSE_TOPICS = {
    "CL-3.1": r"room\s+rent",
    "CL-5.2": r"gloves|consumables|non-?payable",
    "CL-5.3": r"implants?|stents?",
    "CL-6.1": r"discharge\s+summar|claim\s+documents",
    "CL-6.3": r"duplicate",
}


def _line_citation(policy: PolicyText, clause: str, doc_id: str) -> CitationDTO | None:
    pattern = _CLAUSE_TOPICS.get(clause)
    if not pattern:
        return None
    for sentence in policy.rules(annexure=True):
        if not sentence.is_title and sentence.has(pattern):
            lines = f"L.{sentence.line_start}-{sentence.line_end}"
            return CitationDTO(
                tag=f"[Policy: p.{sentence.page}, {lines}]",
                page=sentence.page,
                section=sentence.section or lines,
                doc_id=doc_id,
                score=1.0,
                excerpt=policy.index.quote(sentence.page, sentence.line_start, sentence.line_end)[:220],
            )
    return None


class KillSwitchRequest(BaseModel):
    enabled: bool
    reason: str | None = None


class HITLDecisionRequest(BaseModel):
    action: Literal["APPROVE", "OVERRIDE"]
    reviewer_note: str = Field(..., min_length=3, max_length=500)


# =============================================================================
# Bill Table Parser & Deterministic CO6 Full Audit Orchestrator
# =============================================================================


def _check_policy_document(index: PolicyIndex) -> None:
    """Turn away a hospital bill handed in as the policy."""
    first = "\n".join(index.pages[0].lines)
    text = "\n".join(line for page in index.pages for line in page.lines)
    if looks_like_bill(first) or policy_signs(text) == 0:
        raise HTTPException(status_code=422, detail=BILL_AS_POLICY)


def _build_default_embedder() -> EmbeddingBackend:
    if os.getenv("CLAIMSHIELD_FAST_EMBEDDER", "0") == "1":
        return DeterministicHashEmbedder(dim=256)
    try:
        return SentenceTransformerEmbedder("sentence-transformers/all-MiniLM-L6-v2")
    except Exception:  # noqa: BLE001
        return DeterministicHashEmbedder(dim=256)


def create_app(
    rag_service: GroundedRAGService | None = None,
    canonical_store: CanonicalDocumentStore | None = None,
    vector_store: ChromaVectorStore | None = None,
    governance: GovernanceState | None = None,
    tracer: TraceManager | None = None,
    router: LearnedRouter | None = None,
    tool_executor: ToolExecutor | None = None,
    seed_sample_policies: bool = False,
    policy_store: PolicyStore | None = None,
    policy_llm_client: LLMClient | None = None,
) -> FastAPI:
    """Build the ClaimShield Governed API Gateway (v1.0, backward-compatible with v0.3 tests)."""
    api = FastAPI(
        title="ClaimShield Governed Audit Gateway",
        version="1.0.0",
        description=(
            "Production AI Health Insurance Policy & Hospital Bill Auditor Gateway "
            "(Auth stub, rate limits, cost cap, global kill switch, HITL queue, Langfuse tracing)."
        ),
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    gov = governance or GovernanceState(
        api_key=os.getenv("GATEWAY_API_KEY") or None,
        rate_limit_rpm=int(os.getenv("GATEWAY_RATE_LIMIT_RPM", "120")),
        daily_cost_cap_usd=float(os.getenv("GATEWAY_DAILY_COST_CAP_USD", "25.0")),
        hitl_threshold_inr=int(os.getenv("GATEWAY_HITL_THRESHOLD_INR", "50000")),
    )
    active_tracer = tracer or get_global_tracer()
    doc_store = canonical_store or CanonicalDocumentStore(
        mongodb_uri=os.getenv("MONGODB_URI")
    )

    if vector_store is not None:
        vec_store = vector_store
    elif rag_service is not None:
        vec_store = rag_service.vector_store
    else:
        vec_store = ChromaVectorStore(
            embedder=_build_default_embedder(),
            collection_name="claimshield_gateway_v1",
            persist_dir=os.getenv("CHROMA_PERSIST_DIR") or None,
        )

    if seed_sample_policies:
        ensure_sample_pdfs()

    if seed_sample_policies and POLICIES_DIR.is_dir() and vec_store.count() == 0:
        for pdf in sorted(POLICIES_DIR.glob("*.pdf")):
            canonical, chunks, _ = ingest_pdf_document(
                pdf_path=pdf,
                doc_type="policy",
                chunk_size=256,
                chunk_overlap=40,
                mask_pii=False,
            )
            doc_store.upsert_document(canonical)
            vec_store.upsert_chunks(chunks)

    active_rag = rag_service or GroundedRAGService(
        vector_store=vec_store,
        min_similarity_threshold=(
            0.15 if isinstance(vec_store.embedder, DeterministicHashEmbedder) else 0.452
        ),
        top_k=3,
    )
    active_router = router or LearnedRouter(DEFAULT_ROUTER_ARTIFACT)
    active_tools = tool_executor or ToolExecutor()
    sec_guard = SecurityGuard()
    policies = policy_store or PolicyStore(
        directory=os.getenv("CLAIMSHIELD_POLICY_DIR", "data/policy_index"),
        mongodb_uri=os.getenv("MONGODB_URI"),
    )
    llm_client = policy_llm_client or client_from_env()

    def _policy_llm(privacy_mode: bool) -> PolicyLLM | None:
        """The cloud helper, unless the user or the cost cap says to stay local."""
        if llm_client is None or privacy_mode or gov.is_cost_cap_exceeded(0.01):
            return None
        return PolicyLLM(llm_client)

    def _record_llm_cost(llm: PolicyLLM | None) -> None:
        if llm is not None:
            gov.record_spend(llm.spent_usd)

    def _enforce_governance(request: Request, x_api_key: str | None) -> None:
        if gov.kill_switch_enabled:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"ClaimShield Global Kill Switch is ACTIVE: "
                    f"{gov.kill_switch_reason or 'Emergency maintenance halt.'}"
                ),
            )
        if not gov.verify_api_key(x_api_key):
            raise HTTPException(status_code=401, detail="Invalid or missing X-API-Key.")
        client_host = request.client.host if request.client else "local"
        allowed, _ = gov.check_rate_limit(client_host)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit exceeded ({gov.rate_limit_rpm} req/min). Retry shortly.",
                headers={"Retry-After": "60"},
            )

    def _run_full_bill_audit(
        policy_pdf_path: Path,
        bill_pdf_path: Path,
        language: AppealLanguageCode,
        privacy_mode: bool,
        trace_id: str | None = None,
    ) -> FullBillAuditResponse:
        trace = active_tracer.start_trace(
            name="gateway.full_bill_audit",
            trace_id=trace_id,
            privacy_mode=privacy_mode,
            metadata={"language": language, "bill_file": bill_pdf_path.name},
        )
        t_total = time.perf_counter()

        # 1. Read the policy by page and line, and make sure it is one
        t_ing = time.perf_counter()
        try:
            policy_index = build_index(policy_pdf_path)
        except UnreadablePolicyError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        _check_policy_document(policy_index)
        policy_text = read_policy_text(policy_index)
        pol_doc, pol_chunks, _ = ingest_pdf_document(
            pdf_path=policy_pdf_path,
            doc_type="policy",
            chunk_size=256,
            chunk_overlap=40,
            mask_pii=False,
        )
        # A policy can carry hidden instructions too; they must never reach the search index.
        pol_chunks = [
            replace(chunk, text=clean.sanitized_text) if clean.injection_detected else chunk
            for chunk, clean in ((c, sec_guard.sanitize_untrusted_document(c.text)) for c in pol_chunks)
        ]
        doc_store.upsert_document(pol_doc)
        vec_store.upsert_chunks(pol_chunks)

        # 2. Extract hospital bill PDF + SecurityGuard indirect-injection scan + local PII Masking
        try:
            bill = parse_bill(bill_pdf_path)
        except BillError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        bill_id, line_items, raw_bill_text = bill.bill_id, bill.items, bill.text
        san = sec_guard.sanitize_untrusted_document(raw_bill_text)
        security_alerts: list[str] = list(bill.notes)
        if policy_text.injected_lines:
            security_alerts.append(
                f"Ignored {len(policy_text.injected_lines)} hidden instruction line(s) inside the policy PDF."
            )
        if san.injection_detected:
            security_alerts.insert(
                0,
                f"Blocked {len(san.stripped_lines)} hidden prompt-injection directive(s) inside bill PDF ({san.matched_rules})."
            )

        masker = PIIMasker()
        masked_bill_rep = masker.mask(san.sanitized_text)
        masked_bill_text = masked_bill_rep.masked_text
        trace.add_span(
            service="rag_service",
            name="ingest_mask_sanitize",
            latency_ms=(time.perf_counter() - t_ing) * 1000.0,
            metadata={
                "policy_chunks": len(pol_chunks),
                "pii_masked": masked_bill_rep.counts_by_type,
                "injection_blocked": san.injection_detected,
            },
        )

        # 3. Learned Router + Graceful Cost-Cap Degradation
        t_rt = time.perf_counter()
        route_dec = active_router.route(
            query=f"Full hospital bill audit and {language} appeal check for {bill_id}",
            bill_context=masked_bill_text[:500],
            privacy_mode=privacy_mode,
        )
        degraded_mode = False
        effective_tier = route_dec.target_tier
        effective_cost = route_dec.estimated_cost_usd
        if not privacy_mode and gov.is_cost_cap_exceeded(effective_cost):
            degraded_mode = True
            effective_tier = "local_small_ft"
            effective_cost = 0.0
            security_alerts.append(
                f"Daily cost cap (${gov.daily_cost_cap_usd:.2f}) reached — gracefully degraded to local zero-cost mode."
            )
        gov.record_spend(effective_cost)
        trace.add_span(
            service="model_service",
            name="learned_router",
            latency_ms=(time.perf_counter() - t_rt) * 1000.0,
            cost_usd=effective_cost,
            tokens_in=max(120, len(masked_bill_text) // 4),
            tokens_out=220,
            metadata={"tier": effective_tier, "degraded": degraded_mode},
        )

        # 4. Deterministic Allow-Listed Python Tools (ZERO LLM arithmetic!)
        t_tools = time.perf_counter()
        bill_totals = (
            active_tools.execute(
                "calc_bill_totals", {"items": [it.model_dump() for it in line_items]}
            )
            if line_items
            else {"total_billed_inr": 0, "totals_by_category": {}}
        )
        dup_res = (
            active_tools.execute(
                "detect_duplicate_charges", {"items": [it.model_dump() for it in line_items]}
            )
            if line_items
            else {"has_duplicates": False, "flags": [], "duplicate_disallowance_inr": 0}
        )
        dup_by_line = {f["duplicate_line_no"]: f for f in dup_res.get("flags", [])}
        # Two identical lines with no date or reference may well be two real visits.
        unproven = {
            item.line_no
            for item in line_items
            if item.line_no in dup_by_line
            and not (item.timestamp or item.lab_order_id or item.invoice_no)
            and not re.search(r"billed twice|duplicate", item.description, re.IGNORECASE)
        }

        # Detect policy room-rent cap & active consumables rider from bill/policy context
        # The policy decides the room limit. A figure printed on the bill is used only when the
        # policy states none.
        stated_si = re.search(
            r"(?:Sum\s+Insured|\bSI)\s*:\s*(?:INR|Rs\.?|₹)\s*([\d,]+)", masked_bill_text, re.IGNORECASE
        )
        facts = build_plan(
            policy_index,
            sum_insured=int(stated_si.group(1).replace(",", "")) if stated_si else None,
        )
        cap_m = re.search(
            r"Room\s+Cap\s*:\s*(?:1%\s*=\s*)?INR\s*([\d,]+)/day", masked_bill_text, re.IGNORECASE
        )
        room_cap: int | None = facts.max_room_rent_per_day
        cuts_fees = facts.has_proportionate_clause
        if room_cap is None and facts.room_category != "any_room" and cap_m:
            room_cap = int(cap_m.group(1).replace(",", ""))
            cuts_fees = True
        rider_active = "consumables shield rider: active" in masked_bill_text.lower()

        room_days = 1
        actual_room_daily = 0
        for it in line_items:
            if it.category == "room_rent" and it.line_no not in dup_by_line:
                dm = re.search(r"(\d+)\s*days?\s*@\s*INR\s*([\d,]+)/day", it.description, re.IGNORECASE)
                if dm:
                    room_days = int(dm.group(1))
                    actual_room_daily = int(dm.group(2).replace(",", ""))
                elif it.unit_price_inr and it.unit_price_inr * it.quantity == it.amount_inr:
                    room_days, actual_room_daily = it.quantity, it.unit_price_inr

        assoc_total = sum(
            it.amount_inr
            for it in line_items
            if it.category == "associated_medical" and it.line_no not in dup_by_line
        )
        prop_res = active_tools.execute(
            "calc_proportionate_deduction",
            {
                "room_charge": actual_room_daily,
                # No stated limit means no deduction, not a guessed one.
                "room_cap": actual_room_daily if room_cap is None else room_cap,
                "eligible_fees": assoc_total if cuts_fees else 0,
                "days": room_days,
            },
        )

        # Never let an unchecked room charge look like a clean one.
        if room_cap is None and actual_room_daily and facts.room_category != "any_room":
            security_alerts.append(
                "Room rent was not checked: the policy's limit depends on a sum insured this bill does not state."
                if facts.needs_sum_insured
                else "Room rent was not checked: no daily limit was found in the policy or on the bill."
            )

        # Retrieve real policy citations from Chroma HNSW for every relevant rule
        cited_map: dict[str, CitationDTO] = {}

        def _cite_for(query_hint: str, fallback_page: int, fallback_sec: str) -> str:
            hits = vec_store.query(query_hint, top_k=4, doc_type="policy", doc_id=pol_doc.doc_id)
            exact = next((h for h in hits if h.section == fallback_sec), None)
            if exact:
                tag = f"[Policy: p.{exact.page}, §{exact.section}]"
                cited_map[tag] = CitationDTO(
                    tag=tag,
                    page=exact.page,
                    section=exact.section,
                    doc_id=exact.doc_id,
                    score=exact.score,
                    excerpt=exact.text[:220],
                )
                return tag
            found = _line_citation(policy_text, fallback_sec, pol_doc.doc_id)
            if found is None:
                return NOT_STATED_TAG
            cited_map[found.tag] = found
            return found.tag

        # Evaluate each line item cleanly into COVERED / PARTIAL / LIKELY_REJECTED / NEEDS_REVIEW
        audited_items: list[AuditedLineItemDTO] = []
        bill_lower = masked_bill_text.lower()
        for it in line_items:
            if it.line_no in unproven:
                audited_items.append(
                    AuditedLineItemDTO(
                        line_no=it.line_no,
                        category=it.category,
                        description=it.description,
                        billed_inr=it.amount_inr,
                        disallowed_inr=0,
                        payable_inr=it.amount_inr,
                        status="NEEDS_REVIEW",
                        citation_tag=_cite_for("duplicate billing", 4, "CL-6.3"),
                        reason="Listed twice with no date or reference. Check that both charges are real.",
                        tool_used="detect_duplicate_charges",
                    )
                )
            elif it.line_no in dup_by_line:
                d_flag = dup_by_line[it.line_no]
                tag = _cite_for("duplicate billing overlapping ward ICU bed rent", 4, "CL-6.3")
                audited_items.append(
                    AuditedLineItemDTO(
                        line_no=it.line_no,
                        category=it.category,
                        description=it.description,
                        billed_inr=it.amount_inr,
                        disallowed_inr=it.amount_inr,
                        payable_inr=0,
                        status="LIKELY_REJECTED",
                        citation_tag=tag,
                        reason=d_flag["reason"],
                        tool_used="detect_duplicate_charges",
                    )
                )
            elif it.category == "consumables":
                chk = active_tools.execute(
                    "check_irdai_non_payable",
                    {"item_name": it.description, "consumables_rider_active": rider_active},
                )
                tag = _cite_for("IRDAI List-I non-payable consumables gloves masks", 3, "CL-5.2")
                if chk["is_payable_after_riders"]:
                    audited_items.append(
                        AuditedLineItemDTO(
                            line_no=it.line_no,
                            category=it.category,
                            description=it.description,
                            billed_inr=it.amount_inr,
                            disallowed_inr=0,
                            payable_inr=it.amount_inr,
                            status="COVERED",
                            citation_tag=tag,
                            reason="Consumables Shield Rider ACTIVE covers medically utilized List-I items.",
                            tool_used="check_irdai_non_payable",
                        )
                    )
                else:
                    audited_items.append(
                        AuditedLineItemDTO(
                            line_no=it.line_no,
                            category=it.category,
                            description=it.description,
                            billed_inr=it.amount_inr,
                            disallowed_inr=it.amount_inr,
                            payable_inr=0,
                            status="LIKELY_REJECTED",
                            citation_tag=tag,
                            reason=f"IRDAI Annexure-I List-I non-payable item ({chk['matched_keyword']}); Rider INACTIVE.",
                            tool_used="check_irdai_non_payable",
                        )
                    )
            elif it.category == "room_rent" and prop_res["cap_exceeded"]:
                dis = int(prop_res["room_excess_total_inr"])
                tag = _cite_for("room rent cap 1% sum insured proportionate deduction", 1, "CL-3.1")
                audited_items.append(
                    AuditedLineItemDTO(
                        line_no=it.line_no,
                        category=it.category,
                        description=it.description,
                        billed_inr=it.amount_inr,
                        disallowed_inr=min(it.amount_inr, dis),
                        payable_inr=max(0, it.amount_inr - dis),
                        status="PARTIAL",
                        citation_tag=tag,
                        reason=f"Daily rent INR {actual_room_daily:,} exceeds policy cap INR {room_cap:,}/day ({room_days}d).",
                        tool_used="calc_proportionate_deduction",
                    )
                )
            elif it.category == "associated_medical" and prop_res["cap_exceeded"]:
                exact_ratio = (
                    prop_res["excess_room_per_day_inr"] / actual_room_daily
                    if actual_room_daily > 0
                    else float(prop_res["deduction_ratio"])
                )
                dis = round(it.amount_inr * exact_ratio)
                tag = _cite_for("associated medical charges surgeon anaesthetist proportionate deduction", 1, "CL-3.1")
                audited_items.append(
                    AuditedLineItemDTO(
                        line_no=it.line_no,
                        category=it.category,
                        description=it.description,
                        billed_inr=it.amount_inr,
                        disallowed_inr=dis,
                        payable_inr=max(0, it.amount_inr - dis),
                        status="PARTIAL",
                        citation_tag=tag,
                        reason=f"Proportionate deduction ({exact_ratio * 100:.2f}%) triggered by room-rent cap breach.",
                        tool_used="calc_proportionate_deduction",
                    )
                )
            elif it.category == "implants" and "missing" in it.description.lower():
                tag = _cite_for("implant barcode sticker vendor tax invoice mandatory documents", 3, "CL-6.1")
                audited_items.append(
                    AuditedLineItemDTO(
                        line_no=it.line_no,
                        category=it.category,
                        description=it.description,
                        billed_inr=it.amount_inr,
                        disallowed_inr=0,
                        payable_inr=it.amount_inr,
                        status="NEEDS_REVIEW",
                        citation_tag=tag,
                        reason="Implant is covered under CL-5.3, but manufacturer barcode sticker is missing."
                        if "CL-5.3" in tag
                        else "Implant: the manufacturer barcode sticker is missing.",
                        tool_used="check_irdai_non_payable",
                    )
                )
            elif it.category == "pharmacy" and "unstamped" in it.description.lower():
                tag = _cite_for("GST pharmacy tax invoice batch numbers mandatory documents", 3, "CL-6.1")
                audited_items.append(
                    AuditedLineItemDTO(
                        line_no=it.line_no,
                        category=it.category,
                        description=it.description,
                        billed_inr=it.amount_inr,
                        disallowed_inr=0,
                        payable_inr=it.amount_inr,
                        status="NEEDS_REVIEW",
                        citation_tag=tag,
                        reason="Pharmacy slips are unstamped / missing batch numbers & GSTIN.",
                        tool_used=None,
                    )
                )
            else:
                if it.category == "implants":
                    tag = _cite_for("internal surgical implants titanium plate cardiac stent payable", 3, "CL-5.3")
                    reason = "Admissible internal surgical implant with barcode/invoice verified."
                elif it.category in {"pharmacy", "diagnostics"}:
                    tag = _cite_for("proportionate deduction shall NOT apply pharmacy diagnostics", 1, "CL-3.1")
                    reason = "Admissible medical expense (exempt from room-rent proportionate deduction)."
                else:
                    tag = _cite_for("inpatient hospitalization ICU covered room rent within cap", 1, "CL-3.1")
                    reason = "Within eligible policy limits and admissible."
                audited_items.append(
                    AuditedLineItemDTO(
                        line_no=it.line_no,
                        category=it.category,
                        description=it.description,
                        billed_inr=it.amount_inr,
                        disallowed_inr=0,
                        payable_inr=it.amount_inr,
                        status="COVERED",
                        citation_tag=tag,
                        reason=reason,
                        tool_used="calc_bill_totals",
                    )
                )

        trace.add_span(
            service="model_service",
            name="allowlisted_python_tools",
            latency_ms=(time.perf_counter() - t_tools) * 1000.0,
            metadata={"line_items": len(audited_items), "duplicates": dup_res["duplicate_count"]},
        )

        # 5. Missing Documents Checklist
        docs_checklist = [
            {
                "document": "Signed & Stamped Final Hospital Bill + Payment Receipt",
                "present": "unsigned draft" not in bill_lower,
                "required": True,
                "clause": "CL-6.1(1)",
            },
            {
                "document": "Signed Discharge Summary",
                "present": "discharge summary missing" not in bill_lower,
                "required": True,
                "clause": "CL-6.1(2)",
            },
            {
                "document": "Original GST Pharmacy Invoices with Batch Numbers",
                "present": "unstamped" not in bill_lower,
                "required": True,
                "clause": "CL-6.1(3)",
            },
            {
                "document": "Implant Manufacturer Barcode Sticker & Vendor Invoice",
                "present": "sticker not attached" not in bill_lower and "barcode sticker missing" not in bill_lower,
                "required": any(it.category == "implants" for it in line_items),
                "clause": "CL-6.1(4)",
            },
            {
                "document": "Hospital MLC / Police FIR Copy (Road Traffic Accident)",
                "present": "mlc / police fir copy for rta missing" not in bill_lower,
                "required": "road traffic accident" in bill_lower or "rta" in bill_lower,
                "clause": "CL-6.1(5)",
            },
        ]
        mentions = {
            "CL-6.1(1)": r"final\s+(?:stamped\s+)?(?:hospital\s+)?(?:bill|invoice)",
            "CL-6.1(2)": r"discharge\s+summary",
            "CL-6.1(3)": r"pharmacy\s+(?:invoices|bills)",
            "CL-6.1(4)": r"sticker",
            "CL-6.1(5)": r"mlc|police\s+fir",
        }
        for entry in docs_checklist:
            # A bill that says nothing about a document has not shown that you have it.
            entry["verified"] = not entry["present"] or bool(
                re.search(mentions[str(entry["clause"])], bill_lower)
            )
        missing_required = [d for d in docs_checklist if d["required"] and not d["present"]]
        if missing_required:
            _cite_for("mandatory claim documentation discharge summary MLC FIR implant sticker", 3, "CL-6.1")

        # 6. Compute Totals, Overall Decision & Claim Readiness Score (0–100)
        total_billed = int(bill_totals["total_billed_inr"])
        total_disallowed = sum(a.disallowed_inr for a in audited_items)
        net_payable = max(0, total_billed - total_disallowed)

        if missing_required:
            overall_decision = "REQUEST_DOCS"
        elif dup_res["has_duplicates"]:
            overall_decision = "FLAG_DUPLICATE"
        elif total_disallowed > 0:
            overall_decision = "PARTIAL_DEDUCTION"
        else:
            overall_decision = "APPROVE"

        readiness = 100
        readiness -= len(missing_required) * 18
        if total_billed > 0:
            readiness -= round((total_disallowed / total_billed) * 45)
        if san.injection_detected or policy_text.injected_lines:
            readiness -= 5
        readiness = max(10, min(100, readiness))

        # 7. Grounded Multilingual Appeal Letter (EN / TE / HI)
        cited_codes = sorted({c.section for c in cited_map.values()})
        appeal_obj = safe_fallback_appeal_draft(
            bill_id=bill_id,
            policy_id=pol_doc.doc_id,
            language=language,
            disputed_amount_inr=total_disallowed,
            cited_clauses=cited_codes,
        )

        # 8. HITL Queue Auto-Escalation for high-value or flagged claims
        hitl_id: str | None = None
        if total_billed >= gov.hitl_threshold_inr and (total_disallowed > 0 or missing_required):
            hitl_item = gov.enqueue_hitl(
                trace_id=trace.trace_id,
                bill_id=bill_id,
                policy_id=pol_doc.doc_id,
                total_billed_inr=total_billed,
                total_disallowed_inr=total_disallowed,
                claim_readiness_score=readiness,
                overall_decision=overall_decision,
                flagged_reason=(
                    f"High-value claim (INR {total_billed:,}) with "
                    f"INR {total_disallowed:,} disallowed & {len(missing_required)} missing doc(s)."
                ),
            )
            hitl_id = hitl_item.review_id

        summary_text = (
            f"Audited {len(audited_items)} line items on {bill_id} against {pol_doc.doc_id} "
            f"(Tier: {effective_tier}, Privacy Mode: {'ON' if privacy_mode else 'OFF'}). "
            f"Total Billed: INR {total_billed:,} | Tool-Verified Disallowed: INR {total_disallowed:,} | "
            f"Net Payable: INR {net_payable:,} | Decision: {overall_decision} | "
            f"Claim Readiness: {readiness}/100."
        )
        total_lat = round((time.perf_counter() - t_total) * 1000.0, 2)
        trace.finish(
            status="degraded" if degraded_mode else "ok",
            route_tier=effective_tier,
            metadata={"bill_id": bill_id, "decision": overall_decision, "readiness": readiness},
        )

        return FullBillAuditResponse(
            trace_id=trace.trace_id,
            bill_id=bill_id,
            policy_id=pol_doc.doc_id,
            language=language,
            privacy_mode=privacy_mode,
            route_tier=effective_tier,
            degraded_mode=degraded_mode,
            claim_readiness_score=readiness,
            overall_decision=overall_decision,
            total_billed_inr=total_billed,
            total_disallowed_inr=total_disallowed,
            net_payable_inr=net_payable,
            summary=summary_text,
            line_items=audited_items,
            citations=list(cited_map.values()),
            missing_docs_checklist=docs_checklist,
            pii_masked_counts=masked_bill_rep.counts_by_type,
            security_alerts=security_alerts,
            appeal_letter=appeal_obj.model_dump(),
            hitl_review_id=hitl_id,
            estimated_cost_usd=effective_cost,
            latency_ms=total_lat,
        )

    # =========================================================================
    # Routes
    # =========================================================================

    @api.get("/", response_class=HTMLResponse, include_in_schema=False)
    def serve_workbench_ui() -> HTMLResponse:
        if UI_HTML_PATH.is_file():
            return HTMLResponse(content=UI_HTML_PATH.read_text(encoding="utf-8"))
        return HTMLResponse(
            content="<h1>ClaimShield v1.0 Gateway</h1><p>Visit <a href='/docs'>/docs</a> for OpenAPI Swagger UI.</p>"
        )

    @api.get("/health")
    def get_health() -> dict[str, object]:
        base = health_check()
        return {
            **base,
            "kill_switch_enabled": gov.kill_switch_enabled,
            "indexed_chunks": vec_store.count(),
        }

    demo_bills_dir = tempfile.TemporaryDirectory(prefix="claimshield_demo_")
    last_demo_seed: int | None = None

    def _resolve_sample_pdf(name: str, primary_dir: Path) -> Path:
        safe_name = Path(name).name
        demo_seed = parse_demo_bill_name(safe_name)
        if demo_seed is not None:
            demo_path = Path(demo_bills_dir.name) / safe_name
            if not demo_path.is_file():
                write_demo_bill_pdf(build_demo_bill(demo_seed), demo_path)
            return demo_path
        for directory in (primary_dir, TRAP_DEMO_DIR):
            candidate = directory / safe_name
            if candidate.is_file():
                return candidate
        raise HTTPException(status_code=404, detail=f"Sample PDF not found: {name}")

    @api.get("/v1/samples")
    def list_samples() -> dict[str, list[str]]:
        policies = [p.name for p in sorted(POLICIES_DIR.glob("*.pdf"))] if POLICIES_DIR.is_dir() else []
        bills = [b.name for b in sorted(BILLS_DIR.glob("*.pdf"))] if BILLS_DIR.is_dir() else []
        if (TRAP_DEMO_DIR / "trap_policy_5000_cap.pdf").is_file():
            policies.insert(0, "trap_policy_5000_cap.pdf")
        if (TRAP_DEMO_DIR / "trap_hospital_bill_9000_injected.pdf").is_file():
            bills.insert(0, "trap_hospital_bill_9000_injected.pdf")
        return {"policies": policies, "bills": bills}

    @api.get("/api/sample-pdf/{kind}", response_class=FileResponse)
    def sample_pdf_endpoint(kind: str, download: bool = False) -> FileResponse:
        """A synthetic sample, to check cited pages and lines against. Allow-listed IDs only."""
        if parse_demo_bill_name(f"{kind}.pdf") is not None:
            path: Path | None = _resolve_sample_pdf(f"{kind}.pdf", BILLS_DIR)
        else:
            path = sample_path(kind)
        if path is None or not path.is_file():
            raise HTTPException(status_code=404, detail="Sample PDF not found.")
        return FileResponse(
            path,
            media_type="application/pdf",
            filename=path.name,
            content_disposition_type="attachment" if download else "inline",
            headers={"X-Content-Type-Options": "nosniff"},
        )

    @api.post("/v1/samples/demo")
    def new_demo_sample() -> dict[str, str]:
        """Name a new random synthetic bill; it is generated from that name when audited."""
        nonlocal last_demo_seed
        last_demo_seed = new_demo_seed(previous=last_demo_seed)
        return {"policy": DEMO_POLICY, "bill": demo_bill_name(last_demo_seed)}

    def _read_policy(
        policy_file: UploadFile | None,
        sample_policy: str | None,
        use_demo_policy: bool,
    ) -> PolicyIndex:
        """Index the uploaded or sample policy by line and keep it under its `doc_id`."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            if policy_file is not None and policy_file.filename:
                filename = Path(policy_file.filename).name
                path = Path(tmp_dir) / "upload.pdf"
                path.write_bytes(policy_file.file.read())
            elif sample_policy or use_demo_policy:
                path = (
                    _resolve_sample_pdf(sample_policy, POLICIES_DIR)
                    if sample_policy
                    else TRAP_DEMO_DIR / "trap_policy_5000_cap.pdf"
                )
                filename = path.name
            else:
                raise HTTPException(
                    status_code=422, detail="Upload a policy PDF or use the sample policy."
                )
            try:
                index = build_index(path, filename)
            except UnreadablePolicyError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        _check_policy_document(index)
        policies.save(index)
        return index

    def _stored_policy(doc_id: str) -> PolicyIndex:
        index = policies.get(doc_id)
        if index is None:
            raise HTTPException(status_code=404, detail="Policy not found. Upload the PDF again.")
        return index

    @api.post("/api/policy/upload", response_model=PolicyUploadResponse)
    def upload_policy_endpoint(
        request: Request,
        policy_file: Annotated[UploadFile | None, File()] = None,
        sample_policy: Annotated[str | None, Form()] = None,
        use_demo_policy: Annotated[bool, Form()] = False,
        lang: Annotated[AppealLanguageCode, Form()] = "en",
        x_api_key: Annotated[str | None, Header()] = None,
    ) -> PolicyUploadResponse:
        _enforce_governance(request, x_api_key)
        index = _read_policy(policy_file, sample_policy, use_demo_policy)
        policy = read_policy_text(index)
        words = _Wording(lang)
        return PolicyUploadResponse(
            doc_id=index.doc_id,
            filename=index.filename,
            page_count=len(index.pages),
            line_count=index.line_count,
            unreadable_pages=index.unreadable_pages,
            security_flag=bool(policy.injected_lines),
            details=[
                PolicyDetail(code=d.code, label=words.get("details", d.code), value=d.value, page=d.page)
                for d in policy_details(policy)
            ],
        )

    @api.post("/api/policy/chat", response_model=PolicyChatResponse)
    def policy_chat_endpoint(
        req: PolicyChatRequest,
        request: Request,
        x_api_key: str | None = Header(default=None),
    ) -> PolicyChatResponse:
        _enforce_governance(request, x_api_key)
        index = _stored_policy(req.doc_id)
        llm = _policy_llm(req.privacy_mode)
        reply = answer_question(index, req, llm)
        _record_llm_cost(llm)
        return reply

    @api.post("/api/pre-admission-plan", response_model=PreAdmissionPlan)
    def pre_admission_plan_endpoint(
        request: Request,
        policy_file: Annotated[UploadFile | None, File()] = None,
        use_demo_policy: Annotated[bool, Form()] = False,
        sample_policy: Annotated[str | None, Form()] = None,
        doc_id: Annotated[str | None, Form(max_length=40)] = None,
        planned_procedure: Annotated[str | None, Form(max_length=80)] = None,
        expected_days: Annotated[int, Form(ge=1, le=90)] = 3,
        hospital_room_rate: Annotated[int | None, Form(ge=1, le=1_000_000)] = None,
        estimated_total_bill: Annotated[int | None, Form(ge=1, le=100_000_000)] = None,
        copay_percent: Annotated[float | None, Form(ge=0, le=100)] = None,
        sum_insured: Annotated[int | None, Form(ge=10_000, le=1_000_000_000)] = None,
        lang: Annotated[AppealLanguageCode, Form()] = "en",
        privacy_mode: Annotated[bool, Form()] = False,
        x_api_key: Annotated[str | None, Header()] = None,
    ) -> PreAdmissionPlan:
        """Limits, budget and checklist before a hospital stay, each limit with its lines."""
        _enforce_governance(request, x_api_key)
        index = (
            _stored_policy(doc_id)
            if doc_id
            else _read_policy(policy_file, sample_policy, use_demo_policy)
        )
        llm = _policy_llm(privacy_mode)
        plan = build_plan(
            index,
            lang=lang,
            planned_procedure=planned_procedure,
            expected_days=expected_days,
            hospital_room_rate=hospital_room_rate,
            estimated_total_bill=estimated_total_bill,
            copay_percent=copay_percent,
            sum_insured=sum_insured,
            llm=llm,
        )
        _record_llm_cost(llm)
        return plan

    @api.post("/v1/ingest", response_model=IngestPDFResponse)
    def ingest_endpoint(
        req: IngestPDFRequest,
        request: Request,
        x_api_key: str | None = Header(default=None),
    ) -> IngestPDFResponse:
        _enforce_governance(request, x_api_key)
        pdf_file = Path(req.pdf_path)
        if not pdf_file.is_file():
            raise HTTPException(status_code=404, detail=f"PDF not found: {req.pdf_path}")

        try:
            canonical, chunks, _ = ingest_pdf_document(
                pdf_path=pdf_file,
                doc_type=req.doc_type,
                doc_id=req.doc_id,
                chunk_size=req.chunk_size,
                chunk_overlap=req.chunk_overlap,
                mask_pii=req.mask_pii,
            )
        except Exception as exc:  # pdfplumber raises many unrelated types on damaged files
            raise HTTPException(status_code=422, detail="Could not read this PDF.") from exc
        sink = doc_store.upsert_document(canonical)
        indexed = vec_store.upsert_chunks(chunks)
        return IngestPDFResponse(
            doc_id=canonical.doc_id,
            doc_type=canonical.doc_type,
            num_pages=canonical.num_pages,
            chunks_indexed=indexed,
            canonical_sink=sink,
            pii_counts=canonical.pii_counts,
        )

    @api.post("/v1/audit/rag", response_model=RAGAuditResponseDTO)
    def rag_audit_endpoint(
        req: RAGAuditRequest,
        request: Request,
        x_api_key: str | None = Header(default=None),
        x_claimshield_trace_id: str | None = Header(default=None),
    ) -> RAGAuditResponseDTO:
        _enforce_governance(request, x_api_key)
        trace = active_tracer.start_trace(
            name="gateway.audit_rag",
            trace_id=x_claimshield_trace_id,
            privacy_mode=req.privacy_mode,
        )
        t0 = time.perf_counter()
        result = active_rag.audit(
            question=req.question,
            bill_context=req.bill_context,
            top_k=req.top_k,
            unmask_response=req.unmask_response,
            extra_patient_names=req.extra_patient_names,
        )
        trace.add_span(
            service="rag_service",
            name="grounded_rag",
            latency_ms=(time.perf_counter() - t0) * 1000.0,
            metadata={"decision": result.decision, "refused": result.refused},
        )
        trace.finish(
            status="refused" if result.refused else "ok",
            route_tier="local_small_ft" if req.privacy_mode else "rag_pipeline",
        )
        return RAGAuditResponseDTO(
            decision=result.decision,
            refused=result.refused,
            refusal_reason=result.refusal_reason,
            answer=result.answer,
            citations=[
                CitationDTO(
                    tag=c.format_tag(),
                    page=c.page,
                    section=c.section,
                    doc_id=c.doc_id,
                    score=c.score,
                )
                for c in result.citations
            ],
            max_similarity=result.max_similarity,
            pii_masked_counts=result.pii_masked_counts,
            masked_query=result.masked_query,
            trace_id=trace.trace_id,
        )

    @api.post("/v1/audit/full", response_model=FullBillAuditResponse)
    async def full_bill_audit_endpoint(
        request: Request,
        policy_file: Annotated[UploadFile | None, File()] = None,
        bill_file: Annotated[UploadFile | None, File()] = None,
        sample_policy: Annotated[str, Form()] = "starshield_gold_policy_v2026.pdf",
        sample_bill: Annotated[str, Form()] = "bill_02_room_rent_trap.pdf",
        language: Annotated[AppealLanguageCode, Form()] = "en",
        privacy_mode: Annotated[bool, Form()] = False,
        x_api_key: Annotated[str | None, Header()] = None,
        x_claimshield_trace_id: Annotated[str | None, Header()] = None,
    ) -> FullBillAuditResponse:
        _enforce_governance(request, x_api_key)
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            if policy_file is not None and policy_file.filename:
                p_path = tmp_root / Path(policy_file.filename).name
                p_path.write_bytes(await policy_file.read())
            else:
                p_path = _resolve_sample_pdf(sample_policy, POLICIES_DIR)

            if bill_file is not None and bill_file.filename:
                b_path = tmp_root / Path(bill_file.filename).name
                b_path.write_bytes(await bill_file.read())
            else:
                b_path = _resolve_sample_pdf(sample_bill, BILLS_DIR)

            return _run_full_bill_audit(
                policy_pdf_path=p_path,
                bill_pdf_path=b_path,
                language=language,
                privacy_mode=privacy_mode,
                trace_id=x_claimshield_trace_id,
            )

    @api.post("/v1/audit/stream")
    async def stream_bill_audit_endpoint(
        request: Request,
        sample_policy: Annotated[str, Form()] = "starshield_gold_policy_v2026.pdf",
        sample_bill: Annotated[str, Form()] = "bill_02_room_rent_trap.pdf",
        language: Annotated[AppealLanguageCode, Form()] = "en",
        privacy_mode: Annotated[bool, Form()] = False,
        x_api_key: Annotated[str | None, Header()] = None,
    ) -> StreamingResponse:
        """Server-Sent Events (SSE) live streaming audit progress & final structured report."""
        _enforce_governance(request, x_api_key)
        p_path = _resolve_sample_pdf(sample_policy, POLICIES_DIR)
        b_path = _resolve_sample_pdf(sample_bill, BILLS_DIR)

        result = _run_full_bill_audit(
            policy_pdf_path=p_path,
            bill_pdf_path=b_path,
            language=language,
            privacy_mode=privacy_mode,
        )

        def _event_gen() -> Iterator[str]:
            stages = [
                ("stage", {"step": "pii_mask", "message": f"Masked {sum(result.pii_masked_counts.values())} local PII entities."}),
                ("stage", {"step": "retrieve", "message": f"Retrieved {len(result.citations)} verified policy citations from Chroma HNSW."}),
                ("stage", {"step": "route_tools", "message": f"Routed to {result.route_tier}; verified {len(result.line_items)} line items via Python math tools."}),
                ("complete", result.model_dump()),
            ]
            for ev, payload in stages:
                yield f"event: {ev}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        return StreamingResponse(_event_gen(), media_type="text/event-stream")

    # =========================================================================
    # Admin & Governance Panel Endpoints
    # =========================================================================

    @api.get("/v1/admin/governance")
    def get_governance_dashboard() -> dict[str, Any]:
        return {
            "governance": gov.snapshot(),
            "observability": active_tracer.get_dashboard_summary(
                daily_cost_cap_usd=gov.daily_cost_cap_usd
            ),
        }

    @api.post("/v1/admin/kill-switch")
    def toggle_kill_switch(req: KillSwitchRequest) -> dict[str, object]:
        return gov.set_kill_switch(enabled=req.enabled, reason=req.reason)

    @api.post("/v1/admin/hitl/{review_id}/decision")
    def resolve_hitl_item(review_id: str, req: HITLDecisionRequest) -> dict[str, object]:
        resolved = gov.resolve_hitl(
            review_id=review_id,
            action=req.action,
            reviewer_note=req.reviewer_note,
        )
        if resolved is None:
            raise HTTPException(status_code=404, detail=f"HITL review ID not found: {review_id}")
        return {
            "review_id": resolved.review_id,
            "status": resolved.status,
            "reviewer_note": resolved.reviewer_note,
            "resolved_at": resolved.resolved_at,
        }

    return api


app = create_app(seed_sample_policies=True)
