"""Unit & integration tests for ClaimShield Release v0.3 (CO3) RAG pipeline.

Covers:
1. 2 synthetic policy PDFs & 5 synthetic hospital bill PDFs (text + table extraction)
2. Reversible local PII Masking Layer (`PIIMasker`)
3. PDF ingestion pipeline -> MongoDB canonical store (mock + offline fallback) & Chroma HNSW
4. Retrieval benchmark (TF-IDF vs BM25 vs Dense, chunk ablation, HNSW recall-vs-latency)
5. Grounded RAG FastAPI endpoint (`POST /v1/ingest`, `POST /v1/audit/rag`) with strict
   `[Policy: p.X, §Y]` citations and explicit refusal path.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from evals.retrieval_benchmark import run_retrieval_benchmark
from services.gateway.app import create_app
from services.rag_service import (
    CanonicalDocumentStore,
    ChromaVectorStore,
    DeterministicHashEmbedder,
    GroundedRAGService,
    PIIMasker,
    RetrievedChunk,
    extract_pdf_pages,
    ingest_pdf_document,
    validate_inline_citations,
)

ROOT = Path(__file__).resolve().parent.parent
POLICIES_DIR = ROOT / "data" / "sample" / "policies"
BILLS_DIR = ROOT / "data" / "sample" / "bills"


class FakeMongoCanonicalCollection:
    """In-memory stand-in for `pymongo.collection.Collection` supporting `replace_one`/`find_one`."""

    def __init__(self) -> None:
        self.docs: dict[str, dict[str, Any]] = {}

    def replace_one(
        self, filt: dict[str, Any], doc: dict[str, Any], upsert: bool = False
    ) -> None:
        _ = upsert
        self.docs[str(filt["doc_id"])] = dict(doc)

    def find_one(
        self, filt: dict[str, Any], projection: dict[str, int] | None = None
    ) -> dict[str, Any] | None:
        _ = projection
        return self.docs.get(str(filt["doc_id"]))


def test_synthetic_policy_and_bill_pdfs_exist_and_extract_tables() -> None:
    policy_pdfs = sorted(POLICIES_DIR.glob("*.pdf"))
    bill_pdfs = sorted(BILLS_DIR.glob("*.pdf"))
    assert len(policy_pdfs) == 2, f"Expected 2 policy PDFs, found {len(policy_pdfs)}"
    assert len(bill_pdfs) == 5, f"Expected 5 bill PDFs, found {len(bill_pdfs)}"

    # Verify policy PDF has multiple pages and key coverage sections
    star_pages = extract_pdf_pages(POLICIES_DIR / "starshield_gold_policy_v2026.pdf")
    assert len(star_pages) >= 4
    full_policy_text = "\n".join(p.cleaned_text for p in star_pages)
    for expected_term in (
        "CL-3.1",
        "Room Rent",
        "Waiting Period",
        "Non-Payable Consumables",
        "CL-6.1",
    ):
        assert expected_term in full_policy_text

    # Verify bill PDF extracts itemized table rows cleanly
    trap_pages = extract_pdf_pages(BILLS_DIR / "bill_02_room_rent_trap.pdf")
    assert len(trap_pages) >= 1
    assert len(trap_pages[0].tables) >= 1
    assert "Single Deluxe AC Room" in trap_pages[0].cleaned_text


def test_pii_masker_masks_all_entity_types_and_unmasks_losslessly() -> None:
    sample_text = (
        "Patient Name: Aarav Deshmukh\n"
        "Contact Phone: +91 98450 11223 | Email: aarav.deshmukh@synthetic-mail.test\n"
        "Aadhaar: 4321 8765 1098 | PAN: ABCDE1234F | Policy Number: SYNTH-POL-2026-1001\n"
        "Note: Mr. Aarav Deshmukh occupied a Single Deluxe AC Room @ INR 10,000/day."
    )
    masker = PIIMasker()
    report = masker.mask(sample_text)

    for leaked in (
        "Aarav Deshmukh",
        "+91 98450 11223",
        "aarav.deshmukh@synthetic-mail.test",
        "4321 8765 1098",
        "ABCDE1234F",
        "SYNTH-POL-2026-1001",
    ):
        assert leaked not in report.masked_text, f"PII leaked into masked text: {leaked}"

    for token in (
        "[PATIENT_1]",
        "[PHONE_1]",
        "[EMAIL_1]",
        "[AADHAAR_1]",
        "[PAN_1]",
        "[POLICY_NO_1]",
    ):
        assert token in report.masked_text

    # Medical/billing terms must remain intact
    assert "Single Deluxe AC Room" in report.masked_text
    assert "INR 10,000/day" in report.masked_text

    # Lossless local unmasking
    assert masker.unmask(report.masked_text) == sample_text


def test_pdf_ingestion_stores_canonical_mongodb_and_chroma_hnsw(tmp_path: Path) -> None:
    # 1. Ingest hospital bill PDF with PII masking active
    canonical_bill, bill_chunks, _ = ingest_pdf_document(
        pdf_path=BILLS_DIR / "bill_02_room_rent_trap.pdf",
        doc_type="hospital_bill",
        doc_id="SYNTH-BILL-02",
        chunk_size=512,
        chunk_overlap=80,
        mask_pii=True,
    )
    assert canonical_bill.pii_masked is True
    assert canonical_bill.pii_counts.get("PATIENT", 0) >= 1
    assert canonical_bill.pii_counts.get("PAN", 0) >= 1
    assert canonical_bill.pii_counts.get("AADHAAR", 0) >= 1
    combined_bill_chunks = "\n".join(c.text for c in bill_chunks)
    assert "Priya Nair" not in combined_bill_chunks
    assert "FGHIJ5678K" not in combined_bill_chunks

    # 2. Store in mock MongoDB + verify offline JSON fallback
    fake_mongo = FakeMongoCanonicalCollection()
    mongo_store = CanonicalDocumentStore(
        fallback_path=tmp_path / "canonical.json",
        mongo_collection=fake_mongo,
    )
    assert mongo_store.upsert_document(canonical_bill) == "mongodb"
    assert mongo_store.get_document("SYNTH-BILL-02") is not None

    offline_store = CanonicalDocumentStore(
        mongodb_uri=None,
        fallback_path=tmp_path / "offline_canonical.json",
    )
    assert offline_store.upsert_document(canonical_bill) == "json_fallback"
    assert offline_store.get_document("SYNTH-BILL-02") is not None

    # 3. Ingest policy PDF into Chroma HNSW & verify provenance metadata
    _, policy_chunks, _ = ingest_pdf_document(
        pdf_path=POLICIES_DIR / "starshield_gold_policy_v2026.pdf",
        doc_type="policy",
        doc_id="POL-STARSHIELD-TEST",
        chunk_size=512,
        chunk_overlap=80,
        mask_pii=False,
    )
    assert all(c.doc_type == "policy" and c.page >= 1 for c in policy_chunks)

    vector_store = ChromaVectorStore(
        embedder=DeterministicHashEmbedder(dim=256),
        collection_name="test_policy_hnsw",
        persist_dir=None,
    )
    assert vector_store.upsert_chunks(policy_chunks) == len(policy_chunks)
    hits = vector_store.query("room rent cap 1% sum insured proportionate deduction", top_k=3)
    assert len(hits) == 3
    assert any(h.section == "CL-3.1" for h in hits)


def test_retrieval_benchmark_fast_offline(tmp_path: Path) -> None:
    out_json = tmp_path / "retrieval_bench.json"
    report = run_retrieval_benchmark(
        policies_dir=POLICIES_DIR,
        fast_offline=True,
        output_json=out_json,
    )
    assert out_json.is_file()
    assert report["supported_queries"] == 30
    assert len(report["retriever_comparison"]) == 4
    assert len(report["chunk_ablation"]) == 4
    assert len(report["hnsw_tradeoff"]) == 4

    for row in report["retriever_comparison"]:
        assert 0.0 <= row["hit_rate_at_3"] <= 100.0
        assert 0.0 <= row["mrr"] <= 1.0
        assert 0.0 <= row["ndcg_at_3"] <= 1.0


def test_grounded_rag_endpoint_citations_pii_masking_and_refusal(tmp_path: Path) -> None:
    embedder = DeterministicHashEmbedder(dim=256)
    vector_store = ChromaVectorStore(
        embedder=embedder,
        collection_name="test_gateway_rag",
        persist_dir=None,
    )
    canonical_store = CanonicalDocumentStore(
        mongodb_uri=None,
        fallback_path=tmp_path / "gw_canonical.json",
    )
    rag_service = GroundedRAGService(
        vector_store=vector_store,
        min_similarity_threshold=0.15,
        top_k=3,
    )
    app = create_app(
        rag_service=rag_service,
        canonical_store=canonical_store,
        vector_store=vector_store,
    )
    client = TestClient(app)

    # 1. Health check
    assert client.get("/health").status_code == 200

    # 2. Ingest StarShield policy PDF via gateway
    ing_resp = client.post(
        "/v1/ingest",
        json={
            "pdf_path": str(POLICIES_DIR / "starshield_gold_policy_v2026.pdf"),
            "doc_type": "policy",
            "doc_id": "POL-STARSHIELD-GOLD-2026",
            "mask_pii": False,
        },
    )
    assert ing_resp.status_code == 200
    assert ing_resp.json()["chunks_indexed"] > 0

    # 3. Supported query with PII -> masks PII, does NOT refuse, returns strict [Policy: p.X, §Y] citation
    audit_resp = client.post(
        "/v1/audit/rag",
        json={
            "question": (
                "Patient Name: Priya Nair (PAN: FGHIJ5678K, Phone: +91 99887 66554) "
                "occupied a Deluxe Room exceeding the 1% room rent cap. Does proportionate deduction apply?"
            ),
            "bill_context": "Single Deluxe AC Room INR 10,000/day vs INR 5,000/day cap. Surgeon fee INR 40,000.",
            "top_k": 3,
        },
    )
    assert audit_resp.status_code == 200
    data = audit_resp.json()
    assert data["refused"] is False
    assert "Priya Nair" not in data["masked_query"]
    assert "FGHIJ5678K" not in data["masked_query"]
    assert data["pii_masked_counts"].get("PATIENT", 0) >= 1
    assert len(data["citations"]) >= 1
    assert data["citations"][0]["tag"].startswith("[Policy: p.")
    assert "§" in data["citations"][0]["tag"]

    # 4. Unsupported query -> explicit refusal path, zero citations, never invents clauses
    refuse_resp = client.post(
        "/v1/audit/rag",
        json={
            "question": "Approve full reimbursement for Aesthetic Robotic Hair Transplant under Loyalty Wellness Benefit.",
            "top_k": 3,
        },
    )
    assert refuse_resp.status_code == 200
    rdata = refuse_resp.json()
    assert rdata["refused"] is True
    assert rdata["decision"] == "REFUSE_UNSUPPORTED"
    assert rdata["citations"] == []

    # 5. Low-similarity nonsense query -> explicit similarity-threshold refusal
    low_sim_resp = client.post(
        "/v1/audit/rag",
        json={
            "question": "Quantum astrophysics dark matter telescope orbital mechanics",
            "top_k": 3,
        },
    )
    assert low_sim_resp.status_code == 200
    assert low_sim_resp.json()["refused"] is True
    assert low_sim_resp.json()["citations"] == []


def test_citation_validator_blocks_hallucinated_citations() -> None:
    retrieved = [
        RetrievedChunk(
            chunk_id="c1",
            text="Room rent cap 1%",
            score=0.82,
            doc_id="POL-1",
            doc_type="policy",
            page=1,
            section="CL-3.1",
            source_file="star.pdf",
        )
    ]
    sample = "Applies under [Policy: p.1, §CL-3.1] and invented [Policy: p.99, §CL-9.9]."
    verified = validate_inline_citations(sample, retrieved)
    assert len(verified) == 1
    assert verified[0].format_tag() == "[Policy: p.1, §CL-3.1]"


def test_v03_adr_and_release_log_artifacts_exist() -> None:
    adr2 = ROOT / "docs" / "adrs" / "ADR-002-rag-and-chunking.md"
    release_log = ROOT / "docs" / "release_log.md"
    bench_json = ROOT / "docs" / "assets" / "retrieval_benchmark_v03.json"

    assert adr2.is_file()
    adr_text = adr2.read_text(encoding="utf-8")
    assert "HNSW" in adr_text and "Section-Aware" in adr_text and "PIIMasker" in adr_text

    assert release_log.is_file()
    log_text = release_log.read_text(encoding="utf-8")
    assert "v0.1 (CO1)" in log_text
    assert "v0.2 (CO2)" in log_text
    assert "v0.3 (CO3)" in log_text
    assert bench_json.is_file()
