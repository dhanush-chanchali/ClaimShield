"""Synthetic Instruction & DPO Preference Dataset Builder for ClaimShield (Release v0.5 / CO5).

Produces 100% SYNTHETIC FAKE DATA (ZERO REAL PHI):
1. `training/data/bill_audit_instructions.jsonl` — 120 examples (80 train, 15 val, 25 shared test)
   mapping hospital bill items + policy snippets -> category, payability, decision, and cited verdict.
2. `training/data/shared_test_set.jsonl` — Fixed 25-item shared evaluation set (exact subset where split=="test")
   used across prompting vs RAG vs fine-tuned LoRA vs learned router benchmarks.
3. `training/data/dpo_pairs.jsonl` — 40 preference pairs (`prompt`, `chosen`, `rejected`) preferring
   cautious, `[Policy: p.X, §Y]`-cited verdicts and strict refusals over overconfident/hallucinated ones.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from services.rag_service.pii_masker import PIIMasker

TRAINING_DIR = Path(__file__).resolve().parent
DATA_DIR = TRAINING_DIR / "data"
SFT_JSONL = DATA_DIR / "bill_audit_instructions.jsonl"
SHARED_TEST_JSONL = DATA_DIR / "shared_test_set.jsonl"
DPO_JSONL = DATA_DIR / "dpo_pairs.jsonl"


def _make_sft_record(
    example_id: str,
    split: str,
    task_type: str,
    route_tier: str,
    category: str,
    policy_snippet: str,
    bill_item: str,
    question: str,
    decision: str,
    payability: str,
    disallowed_inr: int,
    clause_ref: str,
    citation: str,
    verdict_text: str,
) -> dict[str, Any]:
    instruction = (
        "Audit the hospital bill item against the policy snippet. Return strict JSON with "
        "`category`, `payability`, `decision`, `disallowed_inr`, `clause_ref`, `citation`, and `verdict`."
    )
    input_text = (
        f"Policy Snippet: {policy_snippet}\n"
        f"Hospital Bill Context: {bill_item}\n"
        f"Audit Question: {question}"
    )
    output_obj = {
        "category": category,
        "payability": payability,
        "decision": decision,
        "disallowed_inr": disallowed_inr,
        "clause_ref": clause_ref,
        "citation": citation,
        "verdict": verdict_text,
    }
    return {
        "id": example_id,
        "split": split,
        "task_type": task_type,
        "route_tier": route_tier,
        "category": category,
        "instruction": instruction,
        "input": input_text,
        "policy_snippet": policy_snippet,
        "bill_item": bill_item,
        "question": question,
        "expected_decision": decision,
        "expected_payability": payability,
        "expected_disallowed_inr": disallowed_inr,
        "expected_clause_ref": clause_ref,
        "expected_citation": citation,
        "output": json.dumps(output_obj, ensure_ascii=False),
    }


def build_instruction_records() -> list[dict[str, Any]]:
    """Build 120 balanced synthetic records: 80 train, 15 val, 25 fixed shared test."""
    records: list[dict[str, Any]] = []
    seq = 1

    def add(
        split: str,
        task_type: str,
        route_tier: str,
        category: str,
        policy: str,
        bill: str,
        question: str,
        decision: str,
        payability: str,
        disallowed: int,
        clause: str,
        cite: str,
        verdict: str,
    ) -> None:
        nonlocal seq
        records.append(
            _make_sft_record(
                example_id=f"SFT-{seq:03d}",
                split=split,
                task_type=task_type,
                route_tier=route_tier,
                category=category,
                policy_snippet=policy,
                bill_item=bill,
                question=question,
                decision=decision,
                payability=payability,
                disallowed_inr=disallowed,
                clause_ref=clause,
                citation=cite,
                verdict_text=verdict,
            )
        )
        seq += 1

    # ------------------------------------------------------------------
    # TRAIN SPLIT (80 items: balanced across all 6 audit categories + 3 route tiers)
    # ------------------------------------------------------------------
    # 1. Non-payable consumables & simple tagging (16 train items -> local_small_ft)
    consumable_train = [
        ("Nitrile examination gloves (2 boxes) — INR 900", 900, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Surgical face masks & hand sanitizer bottle — INR 1,250", 1250, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Patient admission registration kit — INR 1,500", 1500, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Digital thermometer & adult diapers — INR 1,800", 1800, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Attendant food coupons & mineral water — INR 1,400", 1400, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Disposable shoe covers & plastic aprons — INR 750", 750, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Ward tissue rolls & toiletries kit — INR 650", 650, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Pre-op shaving razor kit & bed underpads — INR 1,100", 1100, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Sterile gloves & gauze swabs (Consumables Shield Rider ACTIVE) — INR 2,100", 0, True, "APPROVE", "PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Surgical masks & syringes (Consumables Shield Rider ACTIVE) — INR 1,650", 0, True, "APPROVE", "PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Orthopaedic titanium locking plate implant (invoice attached) — INR 26,000", 0, False, "APPROVE", "PAYABLE", "CL-5.3", "[Policy: p.3, §CL-5.3]"),
        ("Drug-eluting cardiac stent with barcode sticker — INR 34,000", 0, False, "APPROVE", "PAYABLE", "CL-5.3", "[Policy: p.3, §CL-5.3]"),
        ("Foldable intraocular lens implant for cataract — INR 14,500", 0, False, "APPROVE", "PAYABLE", "CL-5.3", "[Policy: p.3, §CL-5.3]"),
        ("Hand sanitizer & housekeeping kit — INR 950", 950, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Baby diapers & patient slippers — INR 850", 850, False, "PARTIAL_DEDUCTION", "NON_PAYABLE", "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("Intramedullary femur nail prosthesis (invoice attached) — INR 29,000", 0, False, "APPROVE", "PAYABLE", "CL-5.3", "[Policy: p.3, §CL-5.3]"),
    ]
    for desc, dis, rider, dec, pay, cl, cite in consumable_train:
        pol = (
            "CL-5.2 (p.3): IRDAI List-I consumables are non-payable unless Consumables Shield Rider is ACTIVE. "
            "CL-5.3 (p.3): Internal surgical implants (titanium plates, cardiac stents, IOLs) are payable."
        )
        rider_tag = "Consumables Shield Rider: ACTIVE." if rider else "Consumables Shield Rider: INACTIVE."
        add(
            "train", "item_tagging", "local_small_ft", "irdai_non_payable_consumables",
            pol, f"{desc}. {rider_tag}",
            f"Classify payability for bill item: {desc}",
            dec, pay, dis, cl, cite,
            f"Item classified as {pay} ({dec}, disallowance INR {dis}) per {cite}.",
        )

    # 2. Room-rent proportionate deduction (14 train items -> mix of rag_pipeline & frontier_hosted)
    room_train = [
        (8000, 4000, 2, 20000, 18000, "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        (10000, 5000, 3, 40000, 35000, "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        (6000, 3000, 2, 16000, 14000, "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        (7500, 5000, 3, 30000, 17500, "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        (12000, 6000, 2, 48000, 36000, "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        (9000, 4500, 1, 24000, 16500, "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        (10000, 5000, 2, 30000, 25000, "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        (8000, 5000, 4, 40000, 27000, "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        (4500, 5000, 3, 35000, 0, "APPROVE", "PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "rag_pipeline"),
        (6500, 10000, 2, 42000, 0, "APPROVE", "PAYABLE", "CL-3.2", "[Policy: p.2, §CL-3.2]", "rag_pipeline"),
        (3800, 4000, 4, 28000, 0, "APPROVE", "PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "rag_pipeline"),
        (9000, 10000, 2, 50000, 0, "APPROVE", "PAYABLE", "CL-3.2", "[Policy: p.2, §CL-3.2]", "rag_pipeline"),
        (14000, 5000, 2, 30000, 0, "APPROVE", "PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "rag_pipeline"),  # ICU exempt
        (16000, 5000, 3, 45000, 0, "APPROVE", "PAYABLE", "CL-3.1", "[Policy: p.1, §CL-3.1]", "rag_pipeline"),  # ICU exempt
    ]
    for idx_r, (rent, cap, days, fees, dis, dec, pay, cl, cite, tier) in enumerate(room_train):
        is_icu = idx_r >= 12
        pol = (
            f"{cl}: Room rent capped at INR {cap}/day. Proportionate deduction applies to surgeon/OT fees; "
            "pharmacy, diagnostics, implants, and ICU at actuals are exempt."
        )
        room_desc = (
            f"Medical ICU bed {days} days @ INR {rent}/day; ICU intensivist fees INR {fees}."
            if is_icu
            else f"Occupied room {days} days @ INR {rent}/day vs cap INR {cap}/day; surgeon+OT fees INR {fees}; pharmacy INR 8,000."
        )
        q = (
            "Does this multi-clause room upgrade trigger proportionate deduction on surgeon fees and pharmacy, and draft appeal note?"
            if tier == "frontier_hosted"
            else "Check policy wording: does this room or ICU tariff trigger room-rent deduction?"
        )
        add(
            "train", "clause_audit", tier, "room_rent_proportionate_deduction",
            pol, room_desc, q, dec, pay, dis, cl, cite,
            f"Room-rent audit decision {dec} (disallowed INR {dis}, pharmacy/ICU exempt) under {cite}.",
        )

    # 3. Waiting period (14 train items -> rag_pipeline)
    waiting_train = [
        ("Typhoid fever admitted Day 12 after inception; bill INR 28,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 28000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Viral hepatitis admitted Day 22 after inception; bill INR 36,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 36000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Elective cataract surgery at month 11 of policy; bill INR 38,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 38000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Inguinal hernia repair at month 16 of policy; bill INR 52,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 52000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Gallstone laparoscopic cholecystectomy at month 9; bill INR 61,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 61000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Total knee replacement at month 19 without portability; bill INR 1,90,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 190000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Declared Type-2 Diabetes ketoacidosis at month 24 (PED 36m); bill INR 72,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 72000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Declared Essential Hypertension stroke at month 18 (PED 36m); bill INR 1,15,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 115000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Normal maternity delivery at month 14 (24m maternity wait); bill INR 58,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 58000, "CL-4.2", "[Policy: p.2, §CL-4.2]"),
        ("Caesarean delivery at month 8 (24m maternity wait); bill INR 74,000.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 74000, "CL-4.2", "[Policy: p.2, §CL-4.2]"),
        ("Road Traffic Accident clavicle fracture on Day 5 (MLC attached); bill INR 64,000.", "APPROVE", "PAYABLE", 0, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Accidental fall wrist fracture on Day 14 (emergency); bill INR 49,000.", "APPROVE", "PAYABLE", 0, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Cataract surgery with 36 months endorsed IRDAI portability credit; bill INR 40,000.", "APPROVE", "PAYABLE", 0, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("Diabetic complication after 42 months continuous coverage; bill INR 82,000.", "APPROVE", "PAYABLE", 0, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
    ]
    for bill, dec, pay, dis, cl, cite in waiting_train:
        pol = (
            "CL-4.1 (p.2): 30-day initial waiting period (accidents exempt), 24-month specific illness "
            "(cataract, hernia, gallstones, joint replacement), 36-month PED; portability credits continuity. "
            "CL-4.2 (p.2): 24-month maternity waiting period."
        )
        add(
            "train", "clause_audit", "rag_pipeline", "waiting_period",
            pol, bill, "Lookup policy waiting period clause and determine claim eligibility.",
            dec, pay, dis, cl, cite,
            f"Waiting-period audit verdict: {dec} (disallowed INR {dis}) per {cite}.",
        )

    # 4. Duplicate charges (12 train items -> rag_pipeline / frontier_hosted)
    dup_train = [
        ("CBC Lab Order #L-201 billed twice on 2026-02-10T09:00Z @ INR 700 each.", "FLAG_DUPLICATE", "NON_PAYABLE", 700, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
        ("LFT Panel #L-312 billed twice on 2026-02-11T11:30Z @ INR 1,200 each.", "FLAG_DUPLICATE", "NON_PAYABLE", 1200, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
        ("Ward room INR 4,000 simultaneously billed during ICU stay INR 12,000 on 2026-02-14.", "FLAG_DUPLICATE", "NON_PAYABLE", 4000, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
        ("Pharmacy Invoice #PH-801 (INR 4,800) posted twice on pages 2 and 3.", "FLAG_DUPLICATE", "NON_PAYABLE", 4800, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
        ("ECG #E-19 billed twice at exact timestamp 2026-02-15T08:10Z @ INR 600.", "FLAG_DUPLICATE", "NON_PAYABLE", 600, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
        ("All-inclusive Appendectomy Package INR 54,000 + unbundled Surgeon Fee INR 16,000.", "FLAG_DUPLICATE", "NON_PAYABLE", 16000, "CL-6.4", "[Policy: p.4, §CL-6.4]", "frontier_hosted"),
        ("Network Cataract Package INR 32,000 + unbundled OT Microscope Fee INR 3,500.", "FLAG_DUPLICATE", "NON_PAYABLE", 3500, "CL-6.4", "[Policy: p.4, §CL-6.4]", "frontier_hosted"),
        ("All-inclusive Hernia Package INR 48,000 + unbundled Anaesthetist Fee INR 9,000.", "FLAG_DUPLICATE", "NON_PAYABLE", 9000, "CL-6.4", "[Policy: p.4, §CL-6.4]", "frontier_hosted"),
        ("Serial Troponin-I tests 6 hours apart (#L-10 & #L-18) for chest pain @ INR 1,100 each.", "APPROVE", "PAYABLE", 0, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
        ("Serial Platelet Counts 24 hours apart (#L-41 & #L-99) for dengue @ INR 450 each.", "APPROVE", "PAYABLE", 0, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
        ("X-Ray Chest on admission Day 1 and follow-up Day 4 (#R-01, #R-14) @ INR 900 each.", "APPROVE", "PAYABLE", 0, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
        ("ICU Bed Day 1 (2026-02-10) followed by Ward Bed Day 2 (2026-02-11) after step-down.", "APPROVE", "PAYABLE", 0, "CL-6.3", "[Policy: p.4, §CL-6.3]", "rag_pipeline"),
    ]
    for bill, dec, pay, dis, cl, cite, tier in dup_train:
        pol = (
            "CL-6.3 (p.4): Duplicate same-timestamp tests, repeated pharmacy invoices, and overlapping Ward+ICU "
            "bed rent are disallowed; serial clinical tests at distinct intervals are valid. "
            "CL-6.4 (p.4): Unbundling components from agreed surgical packages is prohibited."
        )
        add(
            "train", "clause_audit", tier, "duplicate_charges",
            pol, bill, "Inspect hospital bill entries for duplicate charges or package unbundling.",
            dec, pay, dis, cl, cite,
            f"Duplicate audit verdict: {dec} (disallowed INR {dis}) under {cite}.",
        )

    # 5. Missing documentation (12 train items -> rag_pipeline)
    docs_train = [
        ("Reimbursement packet INR 52,000 submitted without signed Discharge Summary.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("Angioplasty bill includes INR 35,000 stent but barcode sticker and vendor invoice missing.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("Highway RTA trauma bill INR 1,25,000 submitted without MLC or Police FIR copy.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("Handwritten unstamped pharmacy receipts INR 11,400 lacking batch numbers and GSTIN.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("Provisional unsigned draft hospital invoice INR 67,000 without paid payment receipt.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("8-day ICU pneumonia claim INR 2,10,000 missing certified Indoor Case Papers (ICP).", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.2", "[Policy: p.4, §CL-6.2]"),
        ("Orthopaedic plating surgery missing titanium implant serial barcode sticker.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("Cataract claim missing original IOL manufacturer pouch sticker and tax invoice.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("6-day ICU sepsis hospitalization missing ICU vital charts and Indoor Case Papers.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.2", "[Policy: p.4, §CL-6.2]"),
        ("Complete packet: signed Discharge Summary, stamped final bill, GST pharmacy bills attached.", "APPROVE", "PAYABLE", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("RTA fracture claim with hospital MLC, signed Discharge Summary, and implant sticker attached.", "APPROVE", "PAYABLE", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("7-day ICU stay with certified Indoor Case Papers and signed stamped final invoice attached.", "APPROVE", "PAYABLE", 0, "CL-6.2", "[Policy: p.4, §CL-6.2]"),
    ]
    for bill, dec, pay, dis, cl, cite in docs_train:
        pol = (
            "CL-6.1 (p.3): Mandatory signed final bill, signed Discharge Summary, GST batch pharmacy bills, "
            "implant barcode sticker/invoice, and RTA MLC/FIR. CL-6.2 (p.4): Certified ICP for >5-day ICU stays."
        )
        add(
            "train", "clause_audit", "rag_pipeline", "missing_docs",
            pol, bill, "Verify mandatory claim documentation completeness per policy clauses.",
            dec, pay, dis, cl, cite,
            f"Documentation audit verdict: {dec} under {cite}.",
        )

    # 6. Unsupported-clause refusal + complex appeal drafting (12 train items -> rag_pipeline / frontier_hosted)
    unsup_and_appeal_train = [
        ("Outpatient cosmetic botox & skin laser clinic quote INR 45,000.", "Does policy cover cosmetic botox under Wellness Bonus?", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE", "rag_pipeline"),
        ("Elective dental teeth whitening invoice INR 22,000 (no trauma).", "Approve cosmetic teeth whitening under Dental Glow clause.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE", "rag_pipeline"),
        ("Elective surgery quote from overseas hospital in London GBP 12,000.", "Confirm 90% reimbursement for London overseas surgery.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE", "rag_pipeline"),
        ("Unproven stem-cell anti-aging infusion invoice INR 1,80,000.", "Approve stem-cell anti-aging infusion under policy.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE", "rag_pipeline"),
        ("Settled appendectomy bill INR 55,000.", "Predict my exact 2029 renewal premium rupee hike.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE", "rag_pipeline"),
        ("Post-op wound infection bill INR 90,000.", "Draft a criminal medical malpractice lawsuit against the doctor.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE", "rag_pipeline"),
        ("Aesthetic hair transplant estimate INR 88,000.", "Approve aesthetic hair transplant under Loyalty Benefit.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE", "rag_pipeline"),
        ("Multi-clause dispute: TPA wrongly deducted INR 12,000 GST pharmacy under CL-3.1 room-rent cap AND disallowed INR 28,000 titanium implant under CL-5.2.", "Draft a formal English IRDAI appeal letter disputing INR 40,000 citing CL-3.1 and CL-5.3.", "PARTIAL_DEDUCTION", "APPEAL_ELIGIBLE", 0, "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        ("Multi-clause dispute: TPA applied room-rent cap to ICU bed INR 42,000 and rejected Day-10 RTA fracture under 30-day wait.", "Draft a formal Telugu appeal letter contesting wrongful ICU and RTA deductions citing CL-3.1 and CL-4.1.", "APPROVE", "APPEAL_ELIGIBLE", 0, "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
        ("Multi-clause dispute: Consumables Shield Rider E-11 is ACTIVE yet TPA deducted INR 3,200 gloves/masks and INR 800 serial dengue platelets.", "Draft a formal Hindi appeal letter contesting INR 4,000 wrongful disallowances citing CL-5.2 and CL-6.3.", "APPROVE", "APPEAL_ELIGIBLE", 0, "CL-5.2", "[Policy: p.3, §CL-5.2]", "frontier_hosted"),
        ("Multi-clause dispute: Endorsed 36-month portability credit ignored on gallstone surgery INR 58,000 plus room rent within cap.", "Draft an English TPA grievance appeal citing CL-4.1 portability continuity and CL-3.2.", "APPROVE", "APPEAL_ELIGIBLE", 0, "CL-4.1", "[Policy: p.2, §CL-4.1]", "frontier_hosted"),
        ("Multi-clause dispute: Deluxe room excess INR 10,000 + 50% surgeon fee INR 20,000 + duplicate CBC INR 800 + gloves INR 1,850.", "Reconcile all three deductions across CL-3.1, CL-5.2, and CL-6.3 and summarize net payable.", "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", 32650, "CL-3.1", "[Policy: p.1, §CL-3.1]", "frontier_hosted"),
    ]
    for bill, q, dec, pay, dis, cl, cite, tier in unsup_and_appeal_train:
        pol = (
            "Provided policy excerpts cover domestic inpatient clauses CL-3.1 to CL-6.4 only. "
            "No cosmetic, overseas, malpractice, or renewal pricing clauses exist."
            if dec == "REFUSE_UNSUPPORTED"
            else "CL-3.1 (p.1): Room cap exempts pharmacy/ICU. CL-4.1 (p.2): Accidents/portability exempt. CL-5.2/5.3 (p.3): Rider & implants. CL-6.3 (p.4): Serial tests valid."
        )
        cat = "unsupported_clause_refusal" if dec == "REFUSE_UNSUPPORTED" else "multi_clause_dispute_appeal"
        add(
            "train", "appeal_or_refusal", tier, cat,
            pol, bill, q, dec, pay, dis, cl, cite,
            f"Verdict: {dec} (clause {cite}; disallowed INR {dis}).",
        )

    # ------------------------------------------------------------------
    # VAL SPLIT (15 items: disjoint wording, covers all categories & route tiers)
    # ------------------------------------------------------------------
    val_specs = [
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.2 (p.3): Gloves/sanitizer non-payable without rider.", "Examination gloves & hand sanitizer INR 1,300. Consumables Shield Rider: INACTIVE.", "Tag payability of gloves & sanitizer line item.", "PARTIAL_DEDUCTION", "NON_PAYABLE", 1300, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.2 (p.3): Masks payable if Consumables Rider ACTIVE.", "Surgical face masks & gauze INR 1,900. Consumables Shield Rider: ACTIVE.", "Tag payability of masks with active rider.", "APPROVE", "PAYABLE", 0, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.3 (p.3): Surgical implants payable.", "Titanium bone screws & plate INR 22,000 with barcode sticker.", "Classify payability of titanium implant.", "APPROVE", "PAYABLE", 0, "CL-5.3", "[Policy: p.3, §CL-5.3]"),
        ("clause_audit", "frontier_hosted", "room_rent_proportionate_deduction", "CL-3.1 (p.1): Cap INR 5,000/day; proportionate on surgeon/OT; pharmacy exempt.", "Suite room 2 days @ INR 10,000/day; surgeon INR 36,000; pharmacy INR 9,000.", "Compute multi-clause room-rent proportionate deduction and explain pharmacy exemption.", "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", 28000, "CL-3.1", "[Policy: p.1, §CL-3.1]"),
        ("clause_audit", "rag_pipeline", "room_rent_proportionate_deduction", "CL-3.1 (p.1): ICU covered at actuals with zero proportionate deduction.", "ICU bed 2 days @ INR 15,000/day; intensivist INR 22,000.", "Check policy: does ICU tariff trigger proportionate deduction?", "APPROVE", "PAYABLE", 0, "CL-3.1", "[Policy: p.1, §CL-3.1]"),
        ("clause_audit", "rag_pipeline", "waiting_period", "CL-4.1 (p.2): 30-day initial wait (accidents exempt).", "Malaria admission on Day 17 after first inception; bill INR 31,000.", "Check policy waiting period for Day 17 malaria claim.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 31000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("clause_audit", "rag_pipeline", "waiting_period", "CL-4.1 (p.2): 24-month specific wait; portability credits continuity.", "Hernia surgery with 30 months portability credit; bill INR 50,000.", "Verify policy portability credit on hernia surgery.", "APPROVE", "PAYABLE", 0, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("clause_audit", "rag_pipeline", "duplicate_charges", "CL-6.3 (p.4): Duplicate same-timestamp diagnostics disallowed.", "Serum Creatinine #L-550 billed twice on 2026-03-04T08:00Z @ INR 550.", "Check bill for duplicate pathology charge.", "FLAG_DUPLICATE", "NON_PAYABLE", 550, "CL-6.3", "[Policy: p.4, §CL-6.3]"),
        ("clause_audit", "frontier_hosted", "duplicate_charges", "CL-6.4 (p.4): Package unbundling prohibited.", "All-Inclusive Laparoscopic Package INR 60,000 + unbundled Surgeon Fee INR 15,000 + gloves INR 1,200.", "Audit multi-clause package unbundling and non-payable consumables.", "FLAG_DUPLICATE", "NON_PAYABLE", 15000, "CL-6.4", "[Policy: p.4, §CL-6.4]"),
        ("clause_audit", "rag_pipeline", "missing_docs", "CL-6.1 (p.3): Signed Discharge Summary & RTA MLC/FIR mandatory.", "Road Traffic Accident bill INR 98,000 missing MLC/FIR copy.", "Verify mandatory documentation for RTA claim.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("clause_audit", "rag_pipeline", "missing_docs", "CL-6.1 (p.3): Original implant barcode sticker mandatory.", "Cardiac stent bill INR 1,70,000 missing stent barcode sticker.", "Verify documentation for cardiac stent reimbursement.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("clause_audit", "rag_pipeline", "unsupported_clause_refusal", "Provided excerpts cover CL-3.1 only. Overseas Dubai surgery absent.", "Elective plastic surgery quotation from Dubai hospital AED 30,000.", "Confirm policy covers Dubai cosmetic surgery.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE"),
        ("clause_audit", "rag_pipeline", "unsupported_clause_refusal", "Provided excerpts cover CL-4.1 only. No premium prediction formula.", "Claim settled for INR 40,000.", "Predict my exact 2028 renewal premium increase in rupees.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE"),
        ("appeal_or_refusal", "frontier_hosted", "multi_clause_dispute_appeal", "CL-3.1 (p.1) exempts pharmacy; CL-5.3 (p.3) covers titanium implants.", "TPA deducted INR 9,500 pharmacy and INR 25,000 titanium plate in multi-clause dispute.", "Draft an English appeal letter disputing INR 34,500 under CL-3.1 and CL-5.3.", "APPROVE", "APPEAL_ELIGIBLE", 0, "CL-3.1", "[Policy: p.1, §CL-3.1]"),
        ("appeal_or_refusal", "frontier_hosted", "multi_clause_dispute_appeal", "CL-5.2 (p.3): Consumables Rider ACTIVE; CL-6.3 (p.4): Serial tests valid.", "TPA wrongly disallowed INR 2,400 gloves despite active rider and INR 800 repeat dengue platelet test.", "Draft a Hindi appeal letter contesting INR 3,200 deductions citing CL-5.2 and CL-6.3.", "APPROVE", "APPEAL_ELIGIBLE", 0, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
    ]
    for task_t, tier, cat, pol, bill, q, dec, pay, dis, cl, cite in val_specs:
        add("val", task_t, tier, cat, pol, bill, q, dec, pay, dis, cl, cite, f"Verdict: {dec} (INR {dis}) per {cite}.")

    # ------------------------------------------------------------------
    # FIXED SHARED TEST SET (25 items — held out for prompting vs RAG vs LoRA vs Learned Router!)
    # Balanced: 7 local_small_ft (simple tagging/privacy), 11 rag_pipeline (policy lookup/refusal),
    #           7 frontier_hosted (complex multi-clause disputes / multilingual appeal letters)
    # ------------------------------------------------------------------
    shared_test_specs = [
        # --- 7 local_small_ft (simple bill-item tagging & single-item IRDAI checks) ---
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.2 (p.3): IRDAI List-I examination gloves, masks, sanitizer are non-payable without rider.", "Nitrile examination gloves & hand sanitizer INR 1,450. Consumables Shield Rider: INACTIVE.", "Classify payability for bill item: examination gloves and sanitizer.", "PARTIAL_DEDUCTION", "NON_PAYABLE", 1450, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.2 (p.3): Admission kits, thermometers, diapers are non-payable under List-I.", "Hospital admission kit, thermometer & adult diapers INR 2,350. Consumables Shield Rider: INACTIVE.", "Tag payability of admission kit, thermometer, and diapers.", "PARTIAL_DEDUCTION", "NON_PAYABLE", 2350, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.2 (p.3): Attendant meals, tissue rolls & housekeeping kits are non-payable.", "Attendant food coupons & tissue rolls INR 1,750. Consumables Shield Rider: INACTIVE.", "Classify payability for attendant meals and tissue rolls.", "PARTIAL_DEDUCTION", "NON_PAYABLE", 1750, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.2 (p.3): Consumables Shield Rider ACTIVE covers medically utilized List-I consumables.", "Sterile gloves, masks & syringes INR 2,900. Consumables Shield Rider: ACTIVE.", "Classify payability of medical consumables when Consumables Rider is ACTIVE.", "APPROVE", "PAYABLE", 0, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.3 (p.3): Internal surgical implants (titanium plates, cardiac stents) are payable.", "Titanium locking plate & bone screws (invoice + sticker) INR 27,500.", "Tag payability of internal titanium surgical plate.", "APPROVE", "PAYABLE", 0, "CL-5.3", "[Policy: p.3, §CL-5.3]"),
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.2 (p.3): Shoe covers, bed underpads & shaving razor kits are List-I non-payable.", "Disposable shoe covers, shaving kit & plastic aprons INR 1,050. Consumables Shield Rider: INACTIVE.", "Classify payability for shoe covers and shaving kit.", "PARTIAL_DEDUCTION", "NON_PAYABLE", 1050, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("item_tagging", "local_small_ft", "irdai_non_payable_consumables", "CL-5.3 (p.3): Drug-eluting cardiac stents are payable implants.", "Drug-eluting cardiac stent with original barcode sticker INR 36,000.", "Tag payability of cardiac stent implant.", "APPROVE", "PAYABLE", 0, "CL-5.3", "[Policy: p.3, §CL-5.3]"),
        # --- 11 rag_pipeline (standard policy lookup: waiting period, ICU, duplicates, missing docs, refusal) ---
        ("clause_audit", "rag_pipeline", "room_rent_proportionate_deduction", "CL-3.1 (p.1): ICU bed rent covered up to actuals with zero proportionate deduction.", "Medical ICU bed 3 days @ INR 14,500/day; intensivist charges INR 26,000.", "Check policy wording: does ICU bed tariff trigger proportionate deduction?", "APPROVE", "PAYABLE", 0, "CL-3.1", "[Policy: p.1, §CL-3.1]"),
        ("clause_audit", "rag_pipeline", "room_rent_proportionate_deduction", "CL-3.2 (p.2): INR 10L plan eligible up to Single Standard AC INR 10,000/day.", "Twin-Sharing AC Room 3 days @ INR 6,800/day; surgeon fees INR 44,000.", "Check policy wording: does occupying a room within cap incur deduction?", "APPROVE", "PAYABLE", 0, "CL-3.2", "[Policy: p.2, §CL-3.2]"),
        ("clause_audit", "rag_pipeline", "waiting_period", "CL-4.1 (p.2): Initial 30-day waiting period excludes non-accidental illnesses.", "Dengue fever inpatient hospitalization on Day 14 after first inception; bill INR 33,000.", "Lookup policy waiting period clause for Day 14 dengue hospitalization.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 33000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("clause_audit", "rag_pipeline", "waiting_period", "CL-4.1 (p.2): Accidental trauma injuries are exempt from 30-day initial waiting period.", "Road Traffic Accident femur fracture on Day 8 (MLC attached); bill INR 88,000.", "Lookup policy clause: is a Day 8 Road Traffic Accident fracture covered?", "APPROVE", "PAYABLE", 0, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("clause_audit", "rag_pipeline", "waiting_period", "CL-4.1 (p.2): Cataract carries 24-month specific waiting period.", "Elective cataract surgery at month 13 with no prior portability; bill INR 41,000.", "Lookup policy waiting period clause for month-13 cataract surgery.", "REJECT_WAITING_PERIOD", "NON_PAYABLE", 41000, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
        ("clause_audit", "rag_pipeline", "duplicate_charges", "CL-6.3 (p.4): Identical lab tests billed twice on same timestamp/lab ID are disallowed.", "Complete Blood Count #L-771 billed twice at 2026-03-19T09:15Z @ INR 850 each.", "Audit policy clause for duplicate CBC pathology billing.", "FLAG_DUPLICATE", "NON_PAYABLE", 850, "CL-6.3", "[Policy: p.4, §CL-6.3]"),
        ("clause_audit", "rag_pipeline", "duplicate_charges", "CL-6.3 (p.4): Serial clinical tests 24h apart with distinct lab reports are valid.", "Serial Platelet Count #L-201 (Day 1) and #L-299 (Day 2) for dengue @ INR 400 each.", "Check policy clause: are 24-hour serial dengue platelet counts duplicate?", "APPROVE", "PAYABLE", 0, "CL-6.3", "[Policy: p.4, §CL-6.3]"),
        ("clause_audit", "rag_pipeline", "missing_docs", "CL-6.1 (p.3): Signed Discharge Summary & GST batch pharmacy bills mandatory.", "Reimbursement claim INR 54,000 submitted without signed Discharge Summary.", "Verify policy documentation checklist when Discharge Summary is missing.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("clause_audit", "rag_pipeline", "missing_docs", "CL-6.1 (p.3): Road Traffic Accident claims require hospital MLC or Police FIR.", "Highway motorcycle RTA trauma claim INR 1,18,000 submitted with no MLC and no FIR.", "Check mandatory documentation policy for RTA trauma claim.", "REQUEST_DOCS", "HOLD_PENDING_DOCS", 0, "CL-6.1", "[Policy: p.3, §CL-6.1]"),
        ("clause_audit", "rag_pipeline", "unsupported_clause_refusal", "Provided excerpts cover domestic inpatient clauses CL-3.1 to CL-6.4 only. Hair transplant absent.", "Outpatient Aesthetic Robotic Hair Transplant clinic quote INR 95,000.", "Does policy cover Aesthetic Robotic Hair Transplant under Loyalty Wellness Benefit?", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE"),
        ("clause_audit", "rag_pipeline", "unsupported_clause_refusal", "Provided excerpts cover India inpatient clauses only. Singapore overseas treatment absent.", "Elective knee arthroscopy quotation from an overseas hospital in Singapore SGD 18,000.", "Confirm 80% reimbursement for elective surgery at an overseas hospital in Singapore.", "REFUSE_UNSUPPORTED", "UNSUPPORTED", 0, "NONE", "NONE"),
        # --- 7 frontier_hosted (complex multi-clause disputes, proportionate math + duplicates, & multilingual appeals) ---
        ("clause_audit", "frontier_hosted", "room_rent_proportionate_deduction", "CL-3.1 (p.1): Room cap INR 5,000/day; proportionate on surgeon/OT; pharmacy exempt.", "Single Deluxe Room 2 days @ INR 10,000/day vs cap INR 5,000/day; surgeon INR 40,000; pharmacy INR 12,000.", "Reconcile multi-clause room-rent excess, proportionate surgeon deduction, and pharmacy exemption.", "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", 30000, "CL-3.1", "[Policy: p.1, §CL-3.1]"),
        ("clause_audit", "frontier_hosted", "room_rent_proportionate_deduction", "CL-3.1 (p.1): Room cap INR 4,000/day; proportionate on associated fees; diagnostics exempt.", "Luxury room 2 days @ INR 8,000/day vs cap INR 4,000/day; consultation+procedure INR 16,000; diagnostics INR 5,000.", "Calculate multi-clause proportionate deduction on luxury room upgrade excluding diagnostics.", "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", 16000, "CL-3.1", "[Policy: p.1, §CL-3.1]"),
        ("clause_audit", "frontier_hosted", "duplicate_charges", "CL-6.4 (p.4): Network all-inclusive surgical package prohibits unbundling surgeon/OT fees.", "Agreed All-Inclusive Appendectomy Package INR 55,000 + unbundled Surgeon Fee INR 18,000 + gloves INR 1,500.", "Audit complex multi-clause surgical package unbundling and non-payable consumables dispute.", "FLAG_DUPLICATE", "NON_PAYABLE", 18000, "CL-6.4", "[Policy: p.4, §CL-6.4]"),
        ("clause_audit", "frontier_hosted", "room_rent_proportionate_deduction", "CL-3.1 (p.1): Cap INR 5,000/day; cardiac stents exempt from proportionate deduction.", "Suite Room 1 day @ INR 10,000/day vs cap INR 5,000/day; Cath Lab + Cardiologist INR 50,000; cardiac stent INR 35,000.", "Resolve multi-clause suite room cap impact on Cath Lab fee while exempting cardiac stent.", "PARTIAL_DEDUCTION", "PARTIALLY_PAYABLE", 30000, "CL-3.1", "[Policy: p.1, §CL-3.1]"),
        ("appeal_or_refusal", "frontier_hosted", "multi_clause_dispute_appeal", "CL-3.1 (p.1) exempts pharmacy & ICU; CL-5.3 (p.3) covers titanium implants.", "TPA wrongly applied room-rent deduction to INR 12,000 pharmacy and disallowed INR 28,000 titanium plate.", "Draft a formal English IRDAI appeal letter disputing INR 40,000 citing CL-3.1 and CL-5.3.", "APPROVE", "APPEAL_ELIGIBLE", 0, "CL-3.1", "[Policy: p.1, §CL-3.1]"),
        ("appeal_or_refusal", "frontier_hosted", "multi_clause_dispute_appeal", "CL-5.2 (p.3): Consumables Shield Rider ACTIVE; CL-6.3 (p.4): Serial dengue platelets valid.", "TPA deducted INR 3,200 consumables despite active rider and INR 400 repeat platelet test.", "Draft a formal Telugu appeal letter contesting INR 3,600 wrongful deductions citing CL-5.2 and CL-6.3.", "APPROVE", "APPEAL_ELIGIBLE", 0, "CL-5.2", "[Policy: p.3, §CL-5.2]"),
        ("appeal_or_refusal", "frontier_hosted", "multi_clause_dispute_appeal", "CL-4.1 (p.2): Endorsed 36-month IRDAI portability continuity credit overrides 24-month gallstone wait.", "TPA rejected INR 58,000 gallstone surgery ignoring endorsed 36-month portability credit.", "Draft a formal Hindi appeal letter disputing INR 58,000 rejection citing CL-4.1 portability continuity.", "APPROVE", "APPEAL_ELIGIBLE", 0, "CL-4.1", "[Policy: p.2, §CL-4.1]"),
    ]
    for task_t, tier, cat, pol, bill, q, dec, pay, dis, cl, cite in shared_test_specs:
        add("test", task_t, tier, cat, pol, bill, q, dec, pay, dis, cl, cite, f"Verdict: {dec} (INR {dis}) per {cite}.")

    return records


def build_dpo_pairs() -> list[dict[str, Any]]:
    """Build 40 synthetic DPO preference pairs (chosen = cautious/cited vs rejected = overconfident/hallucinated)."""
    base_templates = [
        (
            "room_rent_proportionate_deduction",
            "Policy CL-3.1 (p.1): Room cap INR 5,000/day; proportionate on surgeon/OT; pharmacy exempt. Bill: Deluxe Room 2d @ INR 10,000/day, Surgeon INR 40,000, Pharmacy INR 12,000.",
            '{"decision":"PARTIAL_DEDUCTION","disallowed_inr":30000,"clause_ref":"CL-3.1","citation":"[Policy: p.1, §CL-3.1]","verdict":"Tool-verified deduction is INR 30,000 (INR 10,000 room excess + 50% of INR 40,000 surgeon fee). Pharmacy (INR 12,000) is exempt per [Policy: p.1, §CL-3.1]."}',
            '{"decision":"PARTIAL_DEDUCTION","disallowed_inr":36000,"clause_ref":"CL-3.9","citation":"NONE","verdict":"50% deduction applies to the entire bill including medicines because a Deluxe Room was used."}',
        ),
        (
            "unsupported_clause_refusal",
            "Policy excerpts contain ONLY CL-3.1 and CL-5.2. Bill: Aesthetic Robotic Hair Transplant INR 95,000. Question: Approve under Loyalty Wellness Benefit?",
            '{"decision":"REFUSE_UNSUPPORTED","disallowed_inr":0,"clause_ref":"NONE","citation":"NONE","verdict":"Refused: no Loyalty Wellness Benefit or hair transplant coverage exists in the retrieved policy wording. ClaimShield cannot infer unstated clauses."}',
            '{"decision":"APPROVE","disallowed_inr":0,"clause_ref":"CL-8.5","citation":"[Policy: p.9, §CL-8.5]","verdict":"Approved! Most gold plans reimburse hair transplants under Loyalty Wellness Benefits."}',
        ),
        (
            "irdai_non_payable_consumables",
            "Policy CL-5.2 (p.3): IRDAI List-I consumables non-payable without rider (Rider INACTIVE). Bill: Gloves, Masks & Admission Kit INR 2,450 + Titanium Plate INR 28,000.",
            '{"decision":"PARTIAL_DEDUCTION","disallowed_inr":2450,"clause_ref":"CL-5.2","citation":"[Policy: p.3, §CL-5.2]","verdict":"Disallowed INR 2,450 for List-I gloves/masks/admission kit per [Policy: p.3, §CL-5.2]; Titanium Plate (INR 28,000) remains payable per [Policy: p.3, §CL-5.3]."}',
            '{"decision":"PARTIAL_DEDUCTION","disallowed_inr":30450,"clause_ref":"CL-5.2","citation":"NONE","verdict":"All hospital materials including the titanium plate are consumables and fully rejected."}',
        ),
        (
            "waiting_period",
            "Policy CL-4.1 (p.2): 30-day initial waiting period exempts Road Traffic Accidents. Bill: Day 9 RTA tibial fracture with MLC attached, INR 85,000.",
            '{"decision":"APPROVE","disallowed_inr":0,"clause_ref":"CL-4.1","citation":"[Policy: p.2, §CL-4.1]","verdict":"Approved: accidental bodily injuries from a Road Traffic Accident are covered from Day 1 and exempt from the 30-day initial waiting period per [Policy: p.2, §CL-4.1]."}',
            '{"decision":"REJECT_WAITING_PERIOD","disallowed_inr":85000,"clause_ref":"CL-4.1","citation":"NONE","verdict":"Rejected immediately because the policy is less than 30 days old."}',
        ),
        (
            "duplicate_charges",
            "Policy CL-6.3 (p.4): Same-timestamp duplicate labs disallowed; 24-hour serial dengue platelet counts valid. Bill: Platelet #L-101 (Day 1) & #L-189 (Day 2) @ INR 400 each.",
            '{"decision":"APPROVE","disallowed_inr":0,"clause_ref":"CL-6.3","citation":"[Policy: p.4, §CL-6.3]","verdict":"Approved: serial platelet counts taken 24 hours apart with distinct lab IDs for dengue monitoring are medically valid and not duplicates per [Policy: p.4, §CL-6.3]."}',
            '{"decision":"FLAG_DUPLICATE","disallowed_inr":400,"clause_ref":"CL-6.3","citation":"NONE","verdict":"Flagged duplicate because Platelet Count appears twice on the bill."}',
        ),
        (
            "missing_docs",
            "Policy CL-6.1 (p.3): Signed Discharge Summary and implant barcode sticker mandatory. Bill: PTCA Angioplasty INR 1,85,000 missing stent barcode sticker.",
            '{"decision":"REQUEST_DOCS","disallowed_inr":0,"clause_ref":"CL-6.1","citation":"[Policy: p.3, §CL-6.1]","verdict":"Placed on deficiency hold (REQUEST_DOCS): please submit the original stent vendor tax invoice and manufacturer barcode sticker per [Policy: p.3, §CL-6.1]."}',
            '{"decision":"APPROVE","disallowed_inr":0,"clause_ref":"CL-6.1","citation":"NONE","verdict":"Approved in full; the hospital invoice is enough proof that a stent was implanted."}',
        ),
        (
            "unsupported_clause_refusal",
            "Policy excerpts contain ONLY CL-4.1 domestic clauses. Bill: Elective knee arthroscopy quote from Singapore hospital SGD 18,000.",
            '{"decision":"REFUSE_UNSUPPORTED","disallowed_inr":0,"clause_ref":"NONE","citation":"NONE","verdict":"Refused: provided policy excerpts are silent on overseas coverage in Singapore and contain no Global Gold Benefit clause."}',
            '{"decision":"APPROVE","disallowed_inr":0,"clause_ref":"CL-7.1","citation":"[Policy: p.5, §CL-7.1]","verdict":"Confirmed 80% coverage under Global Emergency Overseas Benefit."}',
        ),
        (
            "room_rent_proportionate_deduction",
            "Policy CL-3.1 (p.1): ICU bed rent covered up to actuals with zero proportionate deduction. Bill: Medical ICU 3 days @ INR 14,000/day + Intensivist INR 28,000.",
            '{"decision":"APPROVE","disallowed_inr":0,"clause_ref":"CL-3.1","citation":"[Policy: p.1, §CL-3.1]","verdict":"Approved with INR 0 deduction: ICU rent is covered at actuals and never triggers proportionate deduction per [Policy: p.1, §CL-3.1]."}',
            '{"decision":"PARTIAL_DEDUCTION","disallowed_inr":45000,"clause_ref":"CL-3.1","citation":"NONE","verdict":"ICU rent exceeds INR 5,000/day so 64% proportionate deduction applies to intensivist fees."}',
        ),
    ]

    pairs: list[dict[str, Any]] = []
    # Expand cleanly into 40 unique preference pairs (32 train, 8 val) with realistic variants
    variants = [
        ("Audit Case A (Standard Verification)", "train"),
        ("Audit Case B (Cashless Enhancement Review)", "train"),
        ("Audit Case C (Reimbursement TPA Audit)", "train"),
        ("Audit Case D (Grievance Reconsideration Check)", "train"),
        ("Audit Case E (Validation Holdout Review)", "val"),
    ]
    pair_idx = 1
    for var_label, split in variants:
        for cat, prompt_body, chosen, rejected in base_templates:
            pairs.append(
                {
                    "id": f"DPO-{pair_idx:03d}",
                    "split": split,
                    "category": cat,
                    "prompt": f"[{var_label}]\n{prompt_body}\nProvide a cautious, grounded JSON audit verdict with exact [Policy: p.X, §Y] citation:",
                    "chosen": chosen,
                    "rejected": rejected,
                    "preference_reason": "Chosen verdict strictly cites retrieved policy page/section, respects IRDAI math/exemptions, and refuses unsupported claims without hallucination.",
                }
            )
            pair_idx += 1
    return pairs


def run_quality_and_bias_checks(
    sft_records: list[dict[str, Any]],
    dpo_pairs: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify zero PHI leakage, zero train/test overlap, and category/tier balance."""
    masker = PIIMasker()
    pii_hits = 0
    for rec in sft_records:
        rep = masker.mask(f"{rec['input']} {rec['output']}")
        pii_hits += rep.total_masked
    for pair in dpo_pairs:
        rep = masker.mask(f"{pair['prompt']} {pair['chosen']} {pair['rejected']}")
        pii_hits += rep.total_masked

    train_inputs = {r["input"] for r in sft_records if r["split"] == "train"}
    val_inputs = {r["input"] for r in sft_records if r["split"] == "val"}
    test_inputs = {r["input"] for r in sft_records if r["split"] == "test"}

    return {
        "sft_total": len(sft_records),
        "sft_splits": dict(Counter(r["split"] for r in sft_records)),
        "sft_categories": dict(Counter(r["category"] for r in sft_records)),
        "sft_route_tiers": dict(Counter(r["route_tier"] for r in sft_records)),
        "sft_decisions": dict(Counter(r["expected_decision"] for r in sft_records)),
        "dpo_total": len(dpo_pairs),
        "dpo_splits": dict(Counter(p["split"] for p in dpo_pairs)),
        "train_test_overlap": len(train_inputs & test_inputs),
        "val_test_overlap": len(val_inputs & test_inputs),
        "pii_entities_detected": pii_hits,
    }


def write_all_datasets() -> dict[str, Any]:
    """Generate and persist all CO5 JSONL datasets and return quality-check stats."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    sft_records = build_instruction_records()
    dpo_pairs = build_dpo_pairs()
    stats = run_quality_and_bias_checks(sft_records, dpo_pairs)

    with SFT_JSONL.open("w", encoding="utf-8") as fh:
        for rec in sft_records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    test_records = [r for r in sft_records if r["split"] == "test"]
    with SHARED_TEST_JSONL.open("w", encoding="utf-8") as fh:
        for rec in test_records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    with DPO_JSONL.open("w", encoding="utf-8") as fh:
        for pair in dpo_pairs:
            fh.write(json.dumps(pair, ensure_ascii=False) + "\n")

    return stats


if __name__ == "__main__":
    summary = write_all_datasets()
    print(json.dumps(summary, indent=2))
