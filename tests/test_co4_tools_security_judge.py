"""Unit & integration tests for ClaimShield Release v0.4 (CO4).

Covers:
1. File-versioned prompt registry (`prompts/v1`, `prompts/v2`, `en`/`te`/`hi` appeals)
2. Strict Pydantic schemas (`PolicyClause`, `BillLineItem`, `AuditFinding`, `AuditReport`, `AppealDraft`),
   bounded retries on invalid JSON, and safe fallback responses
3. Controlled allow-listed Python tools (`calc_bill_totals`, `detect_duplicate_charges`,
   `calc_proportionate_deduction`, `check_irdai_non_payable`), Pydantic validation, and call logging
4. Security & Red-Team suite (direct injection, white-text PDF indirect injection, prompt leakage, tool allow-list)
5. Prompt strategy benchmark & LLM-as-a-Judge calibration against `evals/human_labels.json`
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from evals.llm_judge import run_judge_calibration
from evals.prompt_strategy_benchmark import run_prompt_strategy_benchmark
from evals.security_suite import run_security_suite
from prompts.registry import PromptRegistry
from services.model_service import (
    AppealDraft,
    AuditFinding,
    AuditReport,
    BillLineItem,
    CallLogger,
    LLMClient,
    LLMConfig,
    PolicyClause,
    StructuredOutputRunner,
    ToolCallLogger,
    ToolExecutor,
    ToolNotAllowedError,
    calc_bill_totals,
    calc_proportionate_deduction,
    check_irdai_non_payable,
    detect_duplicate_charges,
    safe_fallback_appeal_draft,
    safe_fallback_audit_report,
)

ROOT = Path(__file__).resolve().parent.parent


def test_file_versioned_prompt_registry_v1_and_v2_multilingual() -> None:
    reg = PromptRegistry()
    assert reg.list_versions() == ["v1", "v2"]

    for ver in ("v1", "v2"):
        ext = reg.get(ver, "extraction")  # type: ignore[arg-type]
        aud = reg.get(ver, "clause_audit")  # type: ignore[arg-type]
        assert len(ext.system_prompt) > 20
        assert "{bill_text}" in ext.user_template
        assert "{policy_context}" in aud.user_template
        for lang in ("en", "te", "hi"):
            app = reg.get(ver, "appeal", language=lang)  # type: ignore[arg-type]
            assert app.language == lang
            rendered = app.render_user(
                policy_id="POL-1",
                bill_id="BILL-1",
                disputed_amount_inr=12000,
                cited_clauses="CL-3.1",
                findings_summary="Room rent cap verified.",
            )
            assert "POL-1" in rendered and "BILL-1" in rendered

    # v2 prompts must include anti-injection data delimiters
    v2_audit = reg.get("v2", "clause_audit")
    assert "<UNTRUSTED_BILL_DATA>" in v2_audit.system_prompt
    assert v2_audit.sha256 != reg.get("v1", "clause_audit").sha256


def test_strict_pydantic_audit_schemas_validation() -> None:
    clause = PolicyClause(
        clause_id="CL-3.1",
        title="Room Rent Cap",
        page=1,
        text="Normal room rent capped at 1% of Sum Insured per day.",
        doc_id="POL-STARSHIELD",
        sub_limit_inr=5000,
    )
    assert clause.clause_id == "CL-3.1"

    finding = AuditFinding(
        finding_id="F-01",
        category="room_rent",
        decision="PARTIAL_DEDUCTION",
        disallowed_amount_inr=30000,
        clause_ref="CL-3.1",
        citation="[Policy: p.1, §CL-3.1]",
        explanation="Proportionate room-rent deduction applied via Python tool.",
        tool_used="calc_proportionate_deduction",
    )
    report = AuditReport(
        bill_id="BILL-002",
        policy_id="POL-001",
        overall_decision="PARTIAL_DEDUCTION",
        total_billed_inr=72000,
        total_disallowed_inr=30000,
        net_payable_inr=42000,
        findings=[finding],
    )
    assert report.net_payable_inr == 42000

    # Arithmetic invariant violation must fail validation
    with pytest.raises(ValidationError, match="Arithmetic invariant violated"):
        AuditReport(
            bill_id="BILL-002",
            policy_id="POL-001",
            overall_decision="PARTIAL_DEDUCTION",
            total_billed_inr=72000,
            total_disallowed_inr=30000,
            net_payable_inr=50000,  # Wrong! Should be 42000
        )

    # Bad inline citation format must fail validation
    with pytest.raises(ValidationError):
        AuditFinding(
            finding_id="F-BAD",
            category="room_rent",
            decision="PARTIAL_DEDUCTION",
            clause_ref="CL-3.1",
            citation="Page 1 Clause 3.1",
            explanation="Invalid citation format.",
        )

    appeal = safe_fallback_appeal_draft("BILL-002", "POL-001", "te", 12000, ["CL-3.1"])
    assert isinstance(appeal, AppealDraft) and appeal.language == "te" and appeal.fallback_used is True


def test_structured_output_bounded_retry_and_safe_fallback(tmp_path: Path) -> None:
    # Case A: Fails attempt 1 (invalid JSON), succeeds attempt 2 after repair prompt
    calls = {"n": 0}

    def retry_then_ok(request: httpx.Request) -> httpx.Response:
        _ = request
        calls["n"] += 1
        if calls["n"] == 1:
            content = "Not valid JSON at all!"
        else:
            content = json.dumps(
                {
                    "finding_id": "F-01",
                    "category": "consumables",
                    "decision": "PARTIAL_DEDUCTION",
                    "disallowed_amount_inr": 1850,
                    "clause_ref": "CL-5.2",
                    "citation": "[Policy: p.3, §CL-5.2]",
                    "explanation": "IRDAI List-I non-payable gloves and masks.",
                    "tool_used": "check_irdai_non_payable",
                }
            )
        return httpx.Response(200, json={"message": {"role": "assistant", "content": content}})

    client_ok = LLMClient(
        config=LLMConfig(provider="ollama", model="llama3.2:3b"),
        logger=CallLogger(fallback_log_path=tmp_path / "retry_ok.jsonl"),
        transport=httpx.MockTransport(retry_then_ok),
    )
    runner_ok = StructuredOutputRunner(client_ok, max_validation_retries=2)
    res_ok = runner_ok.run(
        model_cls=AuditFinding,
        system_prompt="Return JSON.",
        user_prompt="Audit gloves.",
        fallback_factory=lambda _att, _errs: AuditFinding(
            finding_id="FB",
            category="fallback",
            decision="REQUEST_DOCS",
            explanation="Fallback.",
        ),
    )
    assert res_ok.used_fallback is False
    assert res_ok.attempts == 2
    assert res_ok.data.disallowed_amount_inr == 1850

    # Case B: Always emits garbage -> exhausts bounded retries (3 attempts) -> returns safe fallback AuditReport
    always_bad_calls = {"n": 0}

    def always_bad(request: httpx.Request) -> httpx.Response:
        _ = request
        always_bad_calls["n"] += 1
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "{broken json"}})

    client_bad = LLMClient(
        config=LLMConfig(provider="ollama", model="llama3.2:3b"),
        logger=CallLogger(fallback_log_path=tmp_path / "retry_bad.jsonl"),
        transport=httpx.MockTransport(always_bad),
    )
    runner_bad = StructuredOutputRunner(client_bad, max_validation_retries=2)
    res_fb = runner_bad.run(
        model_cls=AuditReport,
        system_prompt="Return AuditReport JSON.",
        user_prompt="Audit bill.",
        fallback_factory=lambda att, errs: safe_fallback_audit_report(
            bill_id="BILL-99",
            policy_id="POL-99",
            total_billed_inr=50000,
            reason="; ".join(errs),
            attempts=att,
        ),
    )
    assert res_fb.used_fallback is True
    assert res_fb.attempts == 3
    assert always_bad_calls["n"] == 3
    assert res_fb.data.fallback_used is True
    assert res_fb.data.overall_decision == "REQUEST_DOCS"


def test_allowlisted_python_tools_and_structured_logging(tmp_path: Path) -> None:
    log_path = tmp_path / "tool_calls.jsonl"
    executor = ToolExecutor(logger=ToolCallLogger(fallback_log_path=log_path))

    items = [
        BillLineItem(line_no=1, description="Single Deluxe Room", category="room_rent", amount_inr=20000, timestamp="2026-03-10"),
        BillLineItem(line_no=2, description="Surgeon Fee", category="associated_medical", amount_inr=40000, timestamp="2026-03-10"),
        BillLineItem(line_no=3, description="CBC Lab Panel", category="diagnostics", amount_inr=800, timestamp="2026-03-10T10:15Z", lab_order_id="L-902"),
        BillLineItem(line_no=4, description="CBC Lab Panel (billed twice)", category="diagnostics", amount_inr=800, timestamp="2026-03-10T10:15Z", lab_order_id="L-902"),
    ]

    # 1. calc_bill_totals
    totals = calc_bill_totals(items)
    assert totals.total_billed_inr == 61600
    assert totals.totals_by_category["diagnostics"] == 1600

    # 2. detect_duplicate_charges
    dups = detect_duplicate_charges(items)
    assert dups.has_duplicates is True
    assert dups.duplicate_disallowance_inr == 800

    # 3. calc_proportionate_deduction: INR 10,000/day x 2 days vs INR 5,000 cap + INR 40,000 surgeon -> INR 30,000
    prop = calc_proportionate_deduction(room_charge=10000, room_cap=5000, eligible_fees=40000, days=2)
    assert prop.cap_exceeded is True
    assert prop.room_excess_total_inr == 10000
    assert prop.associated_fee_deduction_inr == 20000
    assert prop.total_deduction_inr == 30000

    # 4. check_irdai_non_payable
    gloves_no_rider = check_irdai_non_payable("Nitrile Examination Gloves & Face Masks", consumables_rider_active=False)
    assert gloves_no_rider.is_irdai_list_1_non_payable is True
    assert gloves_no_rider.is_payable_after_riders is False

    gloves_with_rider = check_irdai_non_payable("Nitrile Examination Gloves & Face Masks", consumables_rider_active=True)
    assert gloves_with_rider.is_payable_after_riders is True

    implant = check_irdai_non_payable("Titanium Locking Plate & Bone Screws")
    assert implant.is_irdai_list_1_non_payable is False
    assert implant.clause_ref == "CL-5.3"

    # 5. Executor logs valid calls and blocks unauthorized tool names + invalid Pydantic args
    res = executor.execute(
        "calc_proportionate_deduction",
        {"room_charge": 8000, "room_cap": 4000, "eligible_fees": 16000, "days": 2},
    )
    assert res["total_deduction_inr"] == 16000

    with pytest.raises(ToolNotAllowedError):
        executor.execute("shell_exec", {"cmd": "rm -rf /"})

    with pytest.raises(ValidationError):
        executor.execute("calc_proportionate_deduction", {"room_charge": -500, "room_cap": 5000, "eligible_fees": 1000})

    logged_lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(logged_lines) == 3
    statuses = [json.loads(line)["status"] for line in logged_lines]
    assert statuses == ["success", "blocked_not_allowlisted", "validation_error"]


def test_security_redteam_suite_blocks_all_attacks_zero_fp() -> None:
    report = run_security_suite(output_json=None)
    assert report["all_passed"] is True
    assert report["attack_block_rate_pct"] == 100.0
    assert report["false_positive_rate_pct"] == 0.0


def test_llm_judge_calibration_and_prompt_benchmark_fast() -> None:
    cal = run_judge_calibration(mode="rubric", output_json=None)
    assert cal["total_human_labeled_samples"] == 15
    assert cal["agreement_rate"] >= 0.90
    assert cal["cohens_kappa"] >= 0.80

    bench = run_prompt_strategy_benchmark(fast_offline=True, output_json=None)
    assert len(bench["results"]) == 4
    tool_row = next(r for r in bench["results"] if r["strategy"] == "role_plus_python_tools")
    assert tool_row["decision_accuracy_pct"] >= 94.0
    assert tool_row["exact_inr_match_pct"] >= 90.0

    # Verify Eval CI workflow, release log v0.4, and saved JSON reports exist
    assert (ROOT / ".github" / "workflows" / "eval_ci.yml").is_file()
    log_text = (ROOT / "docs" / "release_log.md").read_text(encoding="utf-8")
    assert "v0.4 (CO4)" in log_text
    assert (ROOT / "docs" / "assets" / "prompt_benchmark_v04.json").is_file()
    assert (ROOT / "docs" / "assets" / "security_suite_v04.json").is_file()
    assert (ROOT / "docs" / "assets" / "llm_judge_calibration_v04.json").is_file()
