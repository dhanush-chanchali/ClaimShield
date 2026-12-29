"""End-to-End Integration & Platform Governance Tests for ClaimShield Release v1.0 (CO6).

Verifies:
1. All 3 FastAPI microservices (`gateway`, `rag_service`, `model_service`) + OpenAPI schemas
2. Gateway governance: auth stub, rate limits (429), cost cap graceful degradation,
   global kill switch (503), SSE streaming audit, and HITL Review Queue
3. Langfuse distributed tracing & safe offline JSONL fallback + cost dashboard
4. MCP Server JSON-RPC 2.0 tools (`lookup_irdai_non_payable_item`, `compute_proportionate_deduction`,
   `detect_duplicate_bill_charges`, `calculate_bill_totals`) & appeal/IRDAI resources
5. React+Vite+TS+Tailwind UI, hardened non-root Dockerfiles, docker-compose.yml,
   AWS Terraform modules (VPC/IAM/ECR/EC2), and Security CI (Trivy + Checkov + tfsec).
"""

from __future__ import annotations

import json
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from mcp_server.server import ClaimShieldMCPServer
from services.gateway.app import create_app
from services.gateway.governance import GovernanceState
from services.model_service.api import create_model_app
from services.observability import TraceManager
from services.rag_service.api import create_rag_app
from services.rag_service.store import (
    CanonicalDocumentStore,
    ChromaVectorStore,
    DeterministicHashEmbedder,
)

ROOT = Path(__file__).resolve().parent.parent
POLICIES_DIR = ROOT / "data" / "sample" / "policies"
BILLS_DIR = ROOT / "data" / "sample" / "bills"


def test_rag_microservice_upload_hybrid_retrieve_and_openapi(tmp_path: Path) -> None:
    vec_store = ChromaVectorStore(
        embedder=DeterministicHashEmbedder(dim=256),
        collection_name="test_rag_ms_v1",
        persist_dir=None,
    )
    doc_store = CanonicalDocumentStore(
        mongodb_uri=None, fallback_path=tmp_path / "rag_ms_docs.json"
    )
    tracer = TraceManager(fallback_path=tmp_path / "rag_traces.jsonl")
    rag_app = create_rag_app(
        vector_store=vec_store,
        canonical_store=doc_store,
        tracer=tracer,
        seed_sample_policies=False,
    )
    client = TestClient(rag_app)

    assert client.get("/health").status_code == 200
    assert client.get("/openapi.json").status_code == 200

    # Multipart PDF upload of synthetic policy
    pol_bytes = (POLICIES_DIR / "starshield_gold_policy_v2026.pdf").read_bytes()
    up_resp = client.post(
        "/v1/documents/upload",
        files={"file": ("starshield_gold_policy_v2026.pdf", pol_bytes, "application/pdf")},
        data={"doc_type": "policy", "mask_pii": "false"},
        headers={"X-ClaimShield-Trace-Id": "tr-shared-demo-01"},
    )
    assert up_resp.status_code == 200
    assert up_resp.json()["chunks_indexed"] > 0
    assert up_resp.json()["trace_id"] == "tr-shared-demo-01"

    # Hybrid BM25 + Chroma HNSW retrieval
    ret_resp = client.post(
        "/v1/retrieve",
        json={"query": "room rent cap 1% sum insured proportionate deduction", "top_k": 3},
        headers={"X-ClaimShield-Trace-Id": "tr-shared-demo-01"},
    )
    assert ret_resp.status_code == 200
    chunks = ret_resp.json()["chunks"]
    assert len(chunks) == 3
    assert any(c["section"] == "CL-3.1" for c in chunks)

    # PII mask endpoint
    pii_resp = client.post(
        "/v1/pii/mask",
        json={"text": "Patient Name: Priya Nair, PAN: FGHIJ5678K, Phone: +91 99887 66554"},
    )
    assert pii_resp.status_code == 200
    assert "Priya Nair" not in pii_resp.json()["masked_text"]
    assert pii_resp.json()["total_masked"] >= 3


def test_model_microservice_routing_tools_appeals_and_openapi(tmp_path: Path) -> None:
    tracer = TraceManager(fallback_path=tmp_path / "model_traces.jsonl")
    model_app = create_model_app(tracer=tracer)
    client = TestClient(model_app)

    assert client.get("/health").status_code == 200
    assert client.get("/openapi.json").status_code == 200

    # Learned router + Privacy Mode
    r_resp = client.post(
        "/v1/route",
        json={
            "query": "Draft a formal Telugu appeal letter disputing INR 30,000 citing CL-3.1",
            "bill_context": "Deluxe Room excess INR 10,000 + surgeon deduction INR 20,000",
            "privacy_mode": True,
        },
    )
    assert r_resp.status_code == 200
    assert r_resp.json()["target_tier"] == "local_small_ft"
    assert r_resp.json()["privacy_override"] is True

    # Allow-listed math tool execution
    t_resp = client.post(
        "/v1/tools/execute",
        json={
            "tool_name": "calc_proportionate_deduction",
            "arguments": {"room_charge": 10000, "room_cap": 5000, "eligible_fees": 52000, "days": 2},
        },
    )
    assert t_resp.status_code == 200
    assert t_resp.json()["result"]["total_deduction_inr"] == 36000

    # Non-allow-listed tool must return 403 Forbidden
    bad_t = client.post(
        "/v1/tools/execute",
        json={"tool_name": "os.system", "arguments": {"cmd": "id"}},
    )
    assert bad_t.status_code == 403

    # Multilingual Appeal Generation (Telugu)
    ap_resp = client.post(
        "/v1/appeal/generate",
        json={
            "bill_id": "SYNTH-BILL-02",
            "policy_id": "POL-STARSHIELD",
            "language": "te",
            "disputed_amount_inr": 36000,
            "cited_clauses": ["CL-3.1"],
            "findings_summary": "Room rent proportionate deduction dispute.",
        },
    )
    assert ap_resp.status_code == 200
    assert ap_resp.json()["appeal"]["language"] == "te"


def test_gateway_full_audit_streaming_governance_hitl_kill_switch_and_tracing(tmp_path: Path) -> None:
    vec_store = ChromaVectorStore(
        embedder=DeterministicHashEmbedder(dim=256),
        collection_name="test_gw_v1_full",
        persist_dir=None,
    )
    doc_store = CanonicalDocumentStore(
        mongodb_uri=None, fallback_path=tmp_path / "gw_v1_docs.json"
    )
    tracer = TraceManager(fallback_path=tmp_path / "gw_v1_traces.jsonl")
    gov = GovernanceState(
        api_key="test-secret-key",
        rate_limit_rpm=50,
        daily_cost_cap_usd=0.02,
        hitl_threshold_inr=50000,
    )
    gw_app = create_app(
        canonical_store=doc_store,
        vector_store=vec_store,
        governance=gov,
        tracer=tracer,
        seed_sample_policies=True,
    )
    client = TestClient(gw_app)
    headers = {"X-API-Key": "test-secret-key"}

    # 1. Auth enforcement: missing key -> 401
    assert client.post("/v1/audit/full", data={"sample_bill": "bill_02_room_rent_trap.pdf"}).status_code == 401

    # 2. Full audit on room-rent trap PDF (Hindi appeal + Standard Cloud)
    full_resp = client.post(
        "/v1/audit/full",
        data={
            "sample_policy": "starshield_gold_policy_v2026.pdf",
            "sample_bill": "bill_02_room_rent_trap.pdf",
            "language": "hi",
            "privacy_mode": "false",
        },
        headers=headers,
    )
    assert full_resp.status_code == 200
    body = full_resp.json()
    assert body["total_billed_inr"] == 90500
    assert body["total_disallowed_inr"] == 36000  # INR 10k room excess + 50% of (40k + 12k)
    assert body["net_payable_inr"] == 54500
    assert body["overall_decision"] == "PARTIAL_DEDUCTION"
    assert 0 <= body["claim_readiness_score"] <= 100
    assert any(it["status"] == "PARTIAL" for it in body["line_items"])
    assert any(it["status"] == "COVERED" for it in body["line_items"])
    assert len(body["citations"]) >= 1
    assert body["appeal_letter"]["language"] == "hi"
    assert body["hitl_review_id"] is not None

    # 3. Resolve HITL high-value claim in Admin panel
    hitl_id = body["hitl_review_id"]
    hitl_resp = client.post(
        f"/v1/admin/hitl/{hitl_id}/decision",
        json={"action": "APPROVE", "reviewer_note": "Verified against IRDAI CL-3.1 guidelines."},
    )
    assert hitl_resp.status_code == 200
    assert hitl_resp.json()["status"] == "APPROVED"

    # 4. SSE live streaming endpoint
    stream_resp = client.post(
        "/v1/audit/stream",
        data={
            "sample_policy": "starshield_gold_policy_v2026.pdf",
            "sample_bill": "bill_03_duplicate_charge.pdf",
            "language": "en",
            "privacy_mode": "true",
        },
        headers=headers,
    )
    assert stream_resp.status_code == 200
    assert "event: stage" in stream_resp.text
    assert "event: complete" in stream_resp.text

    # 5. Cost Cap Graceful Degradation: exhaust $0.02 budget -> degrades cleanly to local_small_ft ($0)
    gov.record_spend(0.05)
    deg_resp = client.post(
        "/v1/audit/full",
        data={
            "sample_policy": "starshield_gold_policy_v2026.pdf",
            "sample_bill": "bill_01_clean_approved.pdf",
            "language": "en",
            "privacy_mode": "false",
        },
        headers=headers,
    )
    assert deg_resp.status_code == 200
    assert deg_resp.json()["degraded_mode"] is True
    assert deg_resp.json()["estimated_cost_usd"] == 0.0

    # 6. Global Kill Switch -> blocks audits with 503 until resumed
    assert client.post("/v1/admin/kill-switch", json={"enabled": True, "reason": "Drill"}).status_code == 200
    blocked_resp = client.post(
        "/v1/audit/full",
        data={"sample_bill": "bill_01_clean_approved.pdf"},
        headers=headers,
    )
    assert blocked_resp.status_code == 503
    assert client.post("/v1/admin/kill-switch", json={"enabled": False}).status_code == 200

    # 7. Admin Governance & Langfuse fallback trace dashboard
    dash = client.get("/v1/admin/governance").json()
    assert dash["observability"]["total_requests"] >= 3
    assert len(dash["observability"]["recent_traces"]) >= 3
    assert (tmp_path / "gw_v1_traces.jsonl").is_file()

    # 8. Rate Limiting -> 429 when bucket full
    tight_gov = GovernanceState(rate_limit_rpm=1)
    rl_app = create_app(vector_store=vec_store, canonical_store=doc_store, governance=tight_gov, tracer=tracer)
    rl_client = TestClient(rl_app)
    assert rl_client.post("/v1/audit/rag", json={"question": "Does room rent cap apply?"}).status_code == 200
    assert rl_client.post("/v1/audit/rag", json={"question": "Does room rent cap apply?"}).status_code == 429


def test_mcp_server_jsonrpc_tools_and_resources() -> None:
    server = ClaimShieldMCPServer()

    init = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init["result"]["serverInfo"]["name"] == "claimshield-mcp-server"

    tools = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = {t["name"] for t in tools["result"]["tools"]}
    assert {
        "lookup_irdai_non_payable_item",
        "compute_proportionate_deduction",
        "detect_duplicate_bill_charges",
        "calculate_bill_totals",
    }.issubset(tool_names)

    call_np = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "lookup_irdai_non_payable_item",
                "arguments": {"item_name": "Nitrile Examination Gloves", "consumables_rider_active": False},
            },
        }
    )
    assert call_np["result"]["structuredContent"]["is_irdai_list_1_non_payable"] is True

    call_prop = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "compute_proportionate_deduction",
                "arguments": {"room_charge": 10000, "room_cap": 5000, "eligible_fees": 40000, "days": 2},
            },
        }
    )
    assert call_prop["result"]["structuredContent"]["total_deduction_inr"] == 30000

    res_list = server.handle_request({"jsonrpc": "2.0", "id": 5, "method": "resources/list"})
    uris = {r["uri"] for r in res_list["result"]["resources"]}
    assert "claimshield://prompts/v2/appeal/te" in uris
    assert "claimshield://irdai/list1-non-payables" in uris

    read_te = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 6,
            "method": "resources/read",
            "params": {"uri": "claimshield://prompts/v2/appeal/te"},
        }
    )
    assert "తెలుగు" in read_te["result"]["contents"][0]["text"]


def test_frontend_docker_terraform_and_security_ci_hardening() -> None:
    # 1. React + Vite + TS + Tailwind frontend files
    pkg = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    assert "react" in pkg["dependencies"] and "tailwindcss" in pkg["devDependencies"]
    for rel in (
        "frontend/vite.config.ts",
        "frontend/tsconfig.json",
        "frontend/tailwind.config.js",
        "frontend/src/App.tsx",
        "frontend/src/components/AuditWorkspace.tsx",
        "frontend/src/components/GovernancePanel.tsx",
        "frontend/src/components/ReadinessGauge.tsx",
    ):
        assert (ROOT / rel).is_file(), f"Missing frontend file: {rel}"

    # 2. Hardened non-root Dockerfiles & valid docker-compose.yml
    for df_name in ("Dockerfile.gateway", "Dockerfile.rag", "Dockerfile.model", "Dockerfile.frontend"):
        text = (ROOT / "infra" / "docker" / df_name).read_text(encoding="utf-8")
        assert "USER " in text, f"{df_name} must switch to non-root USER"
        assert "HEALTHCHECK" in text, f"{df_name} must define HEALTHCHECK"
        assert ":latest" not in text, f"{df_name} must pin image versions"

    compose = yaml.safe_load((ROOT / "infra" / "docker" / "docker-compose.yml").read_text(encoding="utf-8"))
    assert {"gateway", "rag_service", "model_service", "frontend", "mongodb", "ollama"}.issubset(
        compose["services"].keys()
    )

    # 3. AWS Terraform modules (VPC, IAM, ECR, EC2) — hardened & zero hardcoded secrets
    tf_files = list((ROOT / "infra" / "terraform").rglob("*.tf"))
    assert len(tf_files) >= 7
    tf_combined = "\n".join(f.read_text(encoding="utf-8") for f in tf_files)
    assert 'http_tokens                 = "required"' in tf_combined  # IMDSv2
    assert 'image_tag_mutability = "IMMUTABLE"' in tf_combined
    assert "scan_on_push = true" in tf_combined
    assert "encrypted             = true" in tf_combined
    assert "AKIA" not in tf_combined  # No hardcoded AWS access keys

    # 4. Security CI (Trivy + Checkov + tfsec) & Release Log v1.0
    sec_ci = (ROOT / ".github" / "workflows" / "security_ci.yml").read_text(encoding="utf-8")
    assert "trivy-action" in sec_ci and "checkov-action" in sec_ci and "tfsec-action" in sec_ci

    log_text = (ROOT / "docs" / "release_log.md").read_text(encoding="utf-8")
    assert "v1.0 (CO6)" in log_text
