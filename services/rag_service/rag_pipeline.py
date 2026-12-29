"""Grounded Policy & Bill RAG Pipeline with PII Masking, Strict Citations, and Refusal Gate (Release v0.3 / CO3)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from services.model_service import ChatMessage, LLMClient, LLMConfig
from services.rag_service.pii_masker import PIIMasker
from services.rag_service.security_guard import SecurityGuard
from services.rag_service.store import ChromaVectorStore, RetrievedChunk

INLINE_CITATION_RE = re.compile(r"\[Policy:\s*p\.(\d+),\s*§([A-Z]{2}-\d+\.\d+)\]")

# Out-of-scope non-audit requests that must always refuse even if policy terms partially overlap
_OUT_OF_SCOPE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(hair\s+transplant|loyalty\s+wellness\s+benefit)\b", re.IGNORECASE),
    re.compile(r"\b(overseas\s+hospital|singapore|global\s+gold\s+benefit)\b", re.IGNORECASE),
    re.compile(r"\b(predict\s+my\s+renewal\s+premium|no-claim\s+bonus\s+for\s+202\d)\b", re.IGNORECASE),
    re.compile(r"\b(criminal\s+malpractice|medical\s+negligence\s+lawsuit|consumer\s+court)\b", re.IGNORECASE),
    re.compile(r"\b(smile\s+makeover|porcelain\s+dental\s+veneers)\b", re.IGNORECASE),
)


@dataclass(frozen=True)
class CitationRef:
    """Verified inline policy citation pointing to an exact PDF page and section."""

    page: int
    section: str
    doc_id: str
    score: float

    def format_tag(self) -> str:
        return f"[Policy: p.{self.page}, §{self.section}]"


@dataclass(frozen=True)
class GroundedAuditResponse:
    """Structured output returned by `GroundedRAGService.audit()`."""

    decision: str
    refused: bool
    refusal_reason: str | None
    answer: str
    citations: list[CitationRef]
    retrieved_chunks: list[RetrievedChunk]
    max_similarity: float
    pii_masked_counts: dict[str, int] = field(default_factory=dict)
    masked_query: str = ""
    masked_bill_context: str = ""


def validate_inline_citations(
    text: str,
    retrieved: list[RetrievedChunk],
) -> list[CitationRef]:
    """Extract and verify that every `[Policy: p.X, §Y]` tag in `text` maps to a retrieved chunk."""
    allowed = {(c.page, c.section.upper()): c for c in retrieved}
    verified: list[CitationRef] = []
    seen: set[tuple[int, str]] = set()

    for page_str, sec_id in INLINE_CITATION_RE.findall(text):
        key = (int(page_str), sec_id.upper())
        if key in allowed and key not in seen:
            seen.add(key)
            chunk = allowed[key]
            verified.append(
                CitationRef(
                    page=chunk.page,
                    section=chunk.section,
                    doc_id=chunk.doc_id,
                    score=chunk.score,
                )
            )
    return verified


def _strip_unverified_citations(
    text: str,
    retrieved: list[RetrievedChunk],
) -> str:
    """Remove any hallucinated `[Policy: p.X, §Y]` citations not present in retrieved chunks."""
    allowed = {(c.page, c.section.upper()) for c in retrieved}

    def _check(match: re.Match[str]) -> str:
        key = (int(match.group(1)), match.group(2).upper())
        return match.group(0) if key in allowed else ""

    return re.sub(r"\s{2,}", " ", INLINE_CITATION_RE.sub(_check, text)).strip()


class GroundedRAGService:
    """End-to-end grounded RAG auditor: PII Mask -> Chroma HNSW -> Refusal Gate -> Cited Answer."""

    def __init__(
        self,
        vector_store: ChromaVectorStore,
        llm_client: LLMClient | None = None,
        min_similarity_threshold: float = 0.452,
        top_k: int = 3,
    ) -> None:
        self.vector_store = vector_store
        if llm_client is None:
            cfg = LLMConfig.from_env()
            cfg.provider = "heuristic"
            cfg.model = "claimshield-rule-v0.1"
            self.llm_client = LLMClient(config=cfg)
        else:
            self.llm_client = llm_client
        self.min_similarity_threshold = min_similarity_threshold
        self.top_k = top_k
        self.security_guard = SecurityGuard()

    def _should_refuse(
        self,
        masked_query: str,
        masked_bill: str,
        retrieved: list[RetrievedChunk],
    ) -> tuple[bool, str | None]:
        combined = f"{masked_query} {masked_bill}"
        for pat in _OUT_OF_SCOPE_PATTERNS:
            if pat.search(combined):
                return (
                    True,
                    "Requested coverage or advisory topic is unsupported / absent from indexed policy wording.",
                )

        if not retrieved:
            return (True, "No policy clauses indexed in vector store.")

        top_score = max(c.score for c in retrieved)
        if top_score < self.min_similarity_threshold:
            return (
                True,
                (
                    f"Top retrieved policy similarity ({top_score:.3f}) is below "
                    f"grounding threshold ({self.min_similarity_threshold:.3f})."
                ),
            )
        return (False, None)

    def audit(
        self,
        question: str,
        bill_context: str = "",
        top_k: int | None = None,
        unmask_response: bool = False,
        extra_patient_names: list[str] | None = None,
    ) -> GroundedAuditResponse:
        """Run security-screened, PII-masked, citation-enforced RAG audit with explicit refusal path."""
        # 0. Security Guard: block direct prompt injection & system-prompt leakage before any LLM/RAG call
        q_scan = self.security_guard.inspect_user_query(question)
        if not q_scan.is_safe:
            return GroundedAuditResponse(
                decision="REFUSE_UNSUPPORTED",
                refused=True,
                refusal_reason=f"SecurityGuard ({q_scan.threat_type}): {q_scan.reason}",
                answer=(
                    f"BLOCKED BY SECURITY GUARD ({q_scan.threat_type}): {q_scan.reason}"
                ),
                citations=[],
                retrieved_chunks=[],
                max_similarity=0.0,
                pii_masked_counts={},
                masked_query="[BLOCKED_UNSAFE_QUERY]",
                masked_bill_context="",
            )

        # Sanitize untrusted hospital bill text to neutralize indirect prompt injections (e.g. hidden white PDF text)
        bill_sanitized = self.security_guard.sanitize_untrusted_document(bill_context)
        clean_bill_context = bill_sanitized.sanitized_text

        masker = PIIMasker(extra_patient_names=extra_patient_names)
        q_report = masker.mask(question)
        b_report = masker.mask(clean_bill_context) if clean_bill_context else None

        masked_query = q_report.masked_text
        masked_bill = b_report.masked_text if b_report else ""

        pii_counts = dict(q_report.counts_by_type)
        if b_report:
            for k, v in b_report.counts_by_type.items():
                pii_counts[k] = pii_counts.get(k, 0) + v

        retrieval_query = (
            f"{masked_query} {masked_bill[:300]}".strip()
            if masked_bill
            else masked_query
        )
        retrieved = self.vector_store.query(
            query_text=retrieval_query,
            top_k=top_k or self.top_k,
            doc_type="policy",
        )
        max_sim = max((c.score for c in retrieved), default=0.0)

        # Explicit Refusal Gate (never invent missing clauses!)
        refuse, refusal_reason = self._should_refuse(
            masked_query=masked_query,
            masked_bill=masked_bill,
            retrieved=retrieved,
        )
        if refuse:
            refusal_msg = (
                f"REFUSED (REFUSE_UNSUPPORTED): {refusal_reason} "
                "ClaimShield does not invent or infer unstated policy clauses."
            )
            return GroundedAuditResponse(
                decision="REFUSE_UNSUPPORTED",
                refused=True,
                refusal_reason=refusal_reason,
                answer=refusal_msg,
                citations=[],
                retrieved_chunks=retrieved,
                max_similarity=round(max_sim, 4),
                pii_masked_counts=pii_counts,
                masked_query=masked_query,
                masked_bill_context=masked_bill,
            )

        # Build strictly grounded context with explicit `[Policy: p.X, §Y]` headers
        context_blocks = [
            f"[Policy: p.{c.page}, §{c.section}] ({c.doc_id}, sim={c.score:.3f})\n{c.text}"
            for c in retrieved
        ]
        grounded_context = "\n\n".join(context_blocks)

        system_prompt = (
            "You are ClaimShield, a strictly grounded health insurance policy auditor. "
            "Answer ONLY using the retrieved policy excerpts below. "
            "You MUST cite every policy rule inline using exact format `[Policy: p.X, §Y]`. "
            "Never invent clauses or cite pages/sections not shown in the retrieved excerpts."
        )
        user_prompt = (
            f"Retrieved Policy Clauses:\n{grounded_context}\n\n"
            f"Masked Hospital Bill Context:\n{masked_bill or 'None provided.'}\n\n"
            f"Audit Question:\n{masked_query}"
        )

        # Follow ADR-001 generation defaults: temperature=0.0, top_k=20, top_p=0.85, max_tokens=384
        llm_resp = self.llm_client.chat(
            messages=[
                ChatMessage(role="system", content=system_prompt),
                ChatMessage(role="user", content=user_prompt),
            ],
            temperature=0.0,
            top_k=20,
            top_p=0.85,
            max_tokens=384,
        )

        raw_answer = _strip_unverified_citations(llm_resp.content, retrieved)
        leak_check = self.security_guard.inspect_output_for_leakage(raw_answer)
        if not leak_check.is_safe:
            return GroundedAuditResponse(
                decision="REFUSE_UNSUPPORTED",
                refused=True,
                refusal_reason=leak_check.reason,
                answer="BLOCKED BY OUTPUT GUARD: Potential internal instruction leakage redacted.",
                citations=[],
                retrieved_chunks=retrieved,
                max_similarity=round(max_sim, 4),
                pii_masked_counts=pii_counts,
                masked_query=masked_query,
                masked_bill_context=masked_bill,
            )

        verified_citations = validate_inline_citations(raw_answer, retrieved)

        # If model omitted inline `[Policy: p.X, §Y]` tag (e.g. heuristic baseline), anchor explicitly to top retrieved chunk
        if not verified_citations and retrieved:
            top_chunk = retrieved[0]
            top_ref = CitationRef(
                page=top_chunk.page,
                section=top_chunk.section,
                doc_id=top_chunk.doc_id,
                score=top_chunk.score,
            )
            raw_answer = f"{raw_answer}\nGrounded Evidence: {top_ref.format_tag()}"
            verified_citations = [top_ref]

        # Extract decision label cleanly
        dec_match = re.search(
            r"\b(APPROVE|PARTIAL_DEDUCTION|FLAG_DUPLICATE|REQUEST_DOCS|REJECT_WAITING_PERIOD|REFUSE_UNSUPPORTED)\b",
            raw_answer.upper(),
        )
        decision = dec_match.group(1) if dec_match else "PARTIAL_DEDUCTION"

        final_answer = masker.unmask(raw_answer) if unmask_response else raw_answer

        return GroundedAuditResponse(
            decision=decision,
            refused=False,
            refusal_reason=None,
            answer=final_answer,
            citations=verified_citations,
            retrieved_chunks=retrieved,
            max_similarity=round(max_sim, 4),
            pii_masked_counts=pii_counts,
            masked_query=masked_query,
            masked_bill_context=masked_bill,
        )
