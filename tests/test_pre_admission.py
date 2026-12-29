"""Pre-Admission Planner: policy reading, budget arithmetic, and the endpoint."""

from __future__ import annotations

import json
import random
import re
import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate

from services.gateway.app import create_app
from services.gateway.governance import GovernanceState
from services.gateway.pre_admission import PreAdmissionPlan, build_plan, calculate_budget
from services.observability import TraceManager
from services.rag_service.line_index import PolicyStore, build_index
from services.rag_service.store import (
    CanonicalDocumentStore,
    ChromaVectorStore,
    DeterministicHashEmbedder,
)

ROOT = Path(__file__).resolve().parent.parent
POLICIES = ROOT / "data" / "sample" / "policies"
DEMO = ROOT / "data" / "sample" / "trap_demo" / "trap_policy_5000_cap.pdf"
SILVER = POLICIES / "arogyacare_silver_policy_v2026.pdf"
GOLD = POLICIES / "starshield_gold_policy_v2026.pdf"
CATALOGUE = ROOT / "frontend" / "src" / "i18n" / "locales" / "planner.json"
TS_MATH = ROOT / "frontend" / "src" / "lib" / "plannerMath.ts"


@pytest.fixture(scope="module")
def governance() -> GovernanceState:
    return GovernanceState(rate_limit_rpm=10_000)


@pytest.fixture(scope="module")
def client(
    tmp_path_factory: pytest.TempPathFactory, governance: GovernanceState
) -> Iterator[TestClient]:
    tmp = tmp_path_factory.mktemp("planner")
    app = create_app(
        vector_store=ChromaVectorStore(
            embedder=DeterministicHashEmbedder(dim=256),
            collection_name="test_pre_admission",
            persist_dir=None,
        ),
        canonical_store=CanonicalDocumentStore(mongodb_uri=None, fallback_path=tmp / "docs.json"),
        governance=governance,
        tracer=TraceManager(fallback_path=tmp / "traces.jsonl"),
        policy_store=PolicyStore(directory=tmp / "policies"),
    )
    with TestClient(app) as test_client:
        yield test_client


def _codes(items: list[Any]) -> set[str]:
    return {item.code for item in items}


# --- Arithmetic ---------------------------------------------------------------


def _budget(**changes: Any) -> Any:
    inputs: dict[str, Any] = {
        "days": 3,
        "room_rate": 9000,
        "total_bill": 75_000,
        "room_cap": 5000,
        "sum_insured": 500_000,
        "payout_limit": 500_000,
        "has_proportionate_clause": True,
    }
    return calculate_budget(**{**inputs, **changes})


def test_room_over_cap_cuts_fees_as_well() -> None:
    b = _budget()
    assert (b.safe_room_total, b.excess_room_per_day, b.room_excess_total) == (15_000, 4000, 12_000)
    # Fees: 60% of (75,000 - 27,000) = 28,800, cut by 4,000 / 9,000.
    assert (b.associated_fees, b.associated_fee_deduction) == (28_800, 12_800)
    assert (b.estimated_insurer_payout, b.estimated_out_of_pocket) == (50_200, 24_800)
    assert b.deduction_percent == 44.4
    assert b.proportionate_deduction_applies
    assert b.margin_status == "OVER_LIMIT"


@pytest.mark.parametrize(
    ("rate", "status", "out_of_pocket"),
    [
        (4000, "WITHIN_LIMIT", 0),
        (4500, "NEAR_LIMIT", 0),
        (5000, "NEAR_LIMIT", 0),
        # 500 x 3 days, plus 60% of 58,500 cut by 500 / 5,500
        (5500, "OVER_LIMIT", 1500 + 3191),
    ],
)
def test_status_either_side_of_the_cap(rate: int, status: str, out_of_pocket: int) -> None:
    b = _budget(room_rate=rate)
    assert (b.margin_status, b.estimated_out_of_pocket) == (status, out_of_pocket)


def test_bill_can_break_the_limit_with_a_safe_room() -> None:
    b = _budget(room_rate=4000, total_bill=650_000)
    assert (b.margin_status, b.margin_driver) == ("OVER_LIMIT", "BILL")
    assert (b.estimated_insurer_payout, b.over_payout_limit) == (500_000, 150_000)
    assert not b.proportionate_deduction_applies
    assert b.policy_year_margin == 0


def test_copay_and_missing_clause() -> None:
    assert _budget(room_rate=4000, copay_percent=10).estimated_out_of_pocket == 7500
    without_clause = _budget(has_proportionate_clause=False)
    assert without_clause.estimated_out_of_pocket == 12_000
    assert not without_clause.proportionate_deduction_applies


def test_unknown_limits_stay_unknown() -> None:
    b = _budget(room_cap=None, sum_insured=None, payout_limit=None)
    assert b.safe_room_total is None
    assert b.policy_year_margin is None
    assert b.margin_status is None


def _random_inputs(rng: random.Random) -> dict[str, Any]:
    sum_insured = rng.choice([None, 300_000, 500_000, 1_000_000])
    return {
        "days": rng.randint(1, 14),
        "room_rate": rng.choice([None, rng.randrange(2000, 20_001, 500), rng.randint(1, 30_000)]),
        "total_bill": rng.choice([None, rng.randint(1, 900_000), rng.randrange(5000, 900_000, 5)]),
        "room_cap": rng.choice([None, 3000, 4000, 5000, 10_000]),
        "sum_insured": sum_insured,
        "payout_limit": rng.choice([sum_insured, 35_000]),
        "has_proportionate_clause": rng.random() < 0.8,
        "copay_percent": rng.choice([0, 5, 10, 20, 12.5]),
        "associated_fee_percent": 60,
    }


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node to run the TypeScript copy")
def test_slider_maths_matches_python() -> None:
    """The browser repeats this arithmetic for live sliders, so the two must never disagree."""
    rng = random.Random(2107)
    cases = [_random_inputs(rng) for _ in range(5000)]
    script = (
        f"import {{ calculateBudget }} from {json.dumps(TS_MATH.as_uri())};"
        "let s = ''; for await (const c of process.stdin) s += c;"
        "console.log(JSON.stringify(JSON.parse(s).map(calculateBudget)));"
    )
    run = subprocess.run(
        ["node", "--experimental-strip-types", "--no-warnings", "--input-type=module", "-e", script],
        input=json.dumps(cases),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    if "bad option" in run.stderr:
        pytest.skip("this Node version cannot run TypeScript")
    assert run.returncode == 0, run.stderr
    for case, from_ts in zip(cases, json.loads(run.stdout), strict=True):
        assert from_ts == calculate_budget(**case).model_dump(), case


# --- Reading policies -----------------------------------------------------------


def test_demo_policy_limits_and_gaps() -> None:
    plan = build_plan(DEMO, planned_procedure="Appendectomy", hospital_room_rate=9000)
    assert plan.sum_insured_limit == 500_000
    assert plan.max_room_rent_per_day == 5000
    assert plan.has_proportionate_clause
    room = next(i for i in plan.covered_items if i.code == "room")
    assert (room.citation.page, room.citation.section) == (1, "CL-3.1")
    assert room.citation.tag == f"[Policy: p.1, L.{room.citation.line_start}-{room.citation.line_end}]"
    assert {"room_excess", "consumables_unless_rider", "registration"} <= _codes(plan.not_covered_items)

    # The demo policy says nothing about these, so the plan must not either.
    assert plan.icu_cap_per_day is None
    assert plan.policy_copay_percent is None
    assert plan.sub_limits_and_waiting == []
    assert {"icu_cap", "copay", "waiting_periods", "ambulance"} <= _codes(plan.not_stated)
    assert plan.refusal_note is not None and "Appendectomy" in plan.refusal_note


def test_silver_policy_icu_copay_and_procedure_limit() -> None:
    plan = build_plan(SILVER, planned_procedure="Cataract", estimated_total_bill=75_000)
    assert (plan.max_room_rent_per_day, plan.icu_cap_per_day) == (4000, 8000)
    assert plan.payout_limit == plan.estimated_insurer_payout == 35_000
    assert "waiting_procedure" in _codes(plan.not_covered_items)
    # The 10% co-pay is only for patients aged 61 and over, so it is reported but not applied.
    assert (plan.policy_copay_percent, plan.policy_copay_min_age, plan.copay_percent) == (10, 61, 0)
    assert build_plan(SILVER, copay_percent=10, estimated_total_bill=50_000).copay_amount == 5000


def test_rules_for_one_operation_do_not_spread_to_others() -> None:
    general = build_plan(SILVER, planned_procedure="General Surgery")
    assert general.payout_limit == 400_000
    assert not any(w.applies_to_procedure for w in general.sub_limits_and_waiting)
    knee = build_plan(SILVER, planned_procedure="Knee Replacement")
    assert knee.payout_limit == 400_000
    assert build_plan(SILVER, planned_procedure="Robotic knee replacement").payout_limit == 150_000
    # Accidents are exempt from the 30-day wait in the same sentence that sets it.
    fracture = build_plan(GOLD, planned_procedure="Fracture")
    assert not any(w.applies_to_procedure for w in fracture.sub_limits_and_waiting)


def test_policy_sold_with_several_sums_insured_asks_which() -> None:
    unknown = build_plan(GOLD, hospital_room_rate=9000)
    assert unknown.sum_insured_limit is None
    assert unknown.max_room_rent_per_day is None
    assert unknown.sum_insured_options == [300_000, 400_000, 500_000, 1_000_000]
    assert build_plan(GOLD, sum_insured=300_000).max_room_rent_per_day == 3000
    assert build_plan(GOLD, sum_insured=1_000_000).max_room_rent_per_day == 10_000


@pytest.mark.parametrize(
    ("procedure", "warning"),
    [
        ("Normal Delivery", "maternity_wait"),
        ("Knee Replacement", "specific_wait"),
        ("Dengue Fever", "initial_wait"),
    ],
)
def test_waiting_periods_reach_the_planned_procedure(procedure: str, warning: str) -> None:
    plan = build_plan(GOLD, planned_procedure=procedure)
    assert plan.refusal_note is None
    assert {w.code for w in plan.sub_limits_and_waiting if w.applies_to_procedure} == {warning}


@pytest.mark.parametrize("policy", [DEMO, SILVER, GOLD])
def test_every_citation_quotes_the_lines_it_names(policy: Path) -> None:
    index = build_index(policy)
    plan = build_plan(index, planned_procedure="Cataract")
    items = [
        *plan.covered_items,
        *plan.not_covered_items,
        *plan.sub_limits_and_waiting,
        *(c for c in plan.pre_admission_checklist if c.citation),
    ]
    assert items
    for item in items:
        cite = item.citation
        assert cite is not None
        assert cite.quote and cite.quote == index.quote(cite.page, cite.line_start, cite.line_end)


def test_unfamiliar_policy_layout(tmp_path: Path) -> None:
    """Numbered headings, lakhs, years and `Rs.`, as real policy wordings tend to use."""
    path = tmp_path / "my policy.pdf"
    body = getSampleStyleSheet()["Normal"]
    text = [
        "Sum Insured: Rs. 5 lakhs",
        "3.1 Room Rent",
        "Room rent is payable up to 2% of Sum Insured per day and ICU up to 4% of Sum Insured per day.",
        "3.2 Road Ambulance",
        "Ambulance charges are payable up to Rs. 2,000 per hospitalisation.",
        None,
        "4.1 Waiting Periods",
        "Pre-existing diseases are covered after a waiting period of 3 years.",
        "Hernia and cataract have a waiting period of 2 years.",
        "5.1 Co-payment",
        "A co-payment of 20% applies to every claim.",
    ]
    SimpleDocTemplate(str(path)).build(
        [PageBreak() if line is None else Paragraph(line, body) for line in text]
    )
    plan = build_plan(
        path,
        planned_procedure="Hernia repair",
        hospital_room_rate=12_000,
        estimated_total_bill=100_000,
    )
    assert plan.sum_insured_limit == 500_000
    assert (plan.max_room_rent_per_day, plan.icu_cap_per_day) == (10_000, 20_000)
    assert plan.copay_percent == 20
    ambulance = next(i for i in plan.covered_items if i.code == "ambulance")
    assert ambulance.limit_note == "Up to ₹2,000 per claim"
    waits = {w.code: w.params["months"] for w in plan.sub_limits_and_waiting if "months" in w.params}
    assert waits == {"ped_wait": 36, "specific_wait": 24}
    # No proportionate-deduction clause here, so only the extra room rent is lost.
    assert not plan.proportionate_deduction_applies
    assert plan.room_excess_total == 6000
    assert plan.estimated_insurer_payout == round((100_000 - 6000) * 0.8)


# --- Wording --------------------------------------------------------------------


def _flatten(node: Any, path: str = "") -> dict[str, str]:
    if isinstance(node, str):
        return {path: node}
    return {k: v for name, child in node.items() for k, v in _flatten(child, f"{path}/{name}").items()}


def test_all_languages_have_the_same_text_and_slots() -> None:
    catalogue = {lang: _flatten(t) for lang, t in json.loads(CATALOGUE.read_text("utf-8")).items()}
    english = catalogue["en"]
    for lang, script in (("te", r"[\u0c00-\u0c7f]"), ("hi", r"[\u0900-\u097f]")):
        assert catalogue[lang].keys() == english.keys()
        for key, text in catalogue[lang].items():
            assert set(re.findall(r"{\w+}", text)) == set(re.findall(r"{\w+}", english[key])), key
            assert re.search(script, text) or text == "ICU", key


# --- Endpoint -------------------------------------------------------------------

URL = "/api/pre-admission-plan"


def test_endpoint_with_demo_policy_in_each_language(client: TestClient) -> None:
    form = {"use_demo_policy": "true", "hospital_room_rate": 9000, "estimated_total_bill": 75_000}
    plans = {}
    for lang in ("en", "te", "hi"):
        resp = client.post(URL, data={**form, "lang": lang})
        assert resp.status_code == 200, resp.text
        plans[lang] = PreAdmissionPlan.model_validate(resp.json())
    assert plans["en"].expected_days == 3
    assert {p.estimated_out_of_pocket for p in plans.values()} == {24_800}
    assert plans["te"].covered_items[0].category == "గది, నర్సింగ్"
    assert plans["hi"].covered_items[0].category == "कमरा और नर्सिंग"


def test_endpoint_keeps_uploads_out_of_the_audit_index(client: TestClient) -> None:
    chunks = client.get("/health").json()["indexed_chunks"]
    resp = client.post(URL, files={"policy_file": ("mine.pdf", SILVER.read_bytes(), "application/pdf")})
    assert resp.status_code == 200, resp.text
    assert (resp.json()["policy_id"], resp.json()["max_room_rent_per_day"]) == ("MINE", 4000)
    again = client.post(URL, data={"doc_id": resp.json()["doc_id"]})
    assert again.json()["max_room_rent_per_day"] == 4000
    assert client.get("/health").json()["indexed_chunks"] == chunks


def test_endpoint_refuses_bad_input(client: TestClient) -> None:
    assert client.post(URL, data={}).status_code == 422
    assert client.post(URL, data={"use_demo_policy": "true", "expected_days": 0}).status_code == 422
    assert client.post(URL, data={"use_demo_policy": "true", "lang": "fr"}).status_code == 422
    assert client.post(URL, data={"sample_policy": "../../../README.md"}).status_code == 404
    broken = client.post(URL, files={"policy_file": ("x.pdf", b"not a pdf", "application/pdf")})
    assert broken.status_code == 422
    assert broken.json()["detail"] == "Could not read this policy PDF."


def test_endpoint_obeys_the_kill_switch(client: TestClient, governance: GovernanceState) -> None:
    governance.set_kill_switch(True, "test")
    try:
        assert client.post(URL, data={"use_demo_policy": "true"}).status_code == 503
    finally:
        governance.set_kill_switch(False)
