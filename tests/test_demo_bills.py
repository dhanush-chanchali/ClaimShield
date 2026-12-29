"""The Trap Demo button must audit a different, correctly calculated bill every time."""

from __future__ import annotations

from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.gateway.app import create_app
from services.gateway.demo_bills import (
    TREATMENTS,
    DemoBill,
    build_demo_bill,
    demo_bill_name,
    new_demo_seed,
    parse_demo_bill_name,
)
from services.gateway.governance import GovernanceState
from services.observability import TraceManager
from services.rag_service.store import (
    CanonicalDocumentStore,
    ChromaVectorStore,
    DeterministicHashEmbedder,
)

SEEDS = range(36)


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    tmp: Path = tmp_path_factory.mktemp("demo")
    app = create_app(
        vector_store=ChromaVectorStore(
            embedder=DeterministicHashEmbedder(dim=256),
            collection_name="test_demo_bills",
            persist_dir=None,
        ),
        canonical_store=CanonicalDocumentStore(mongodb_uri=None, fallback_path=tmp / "docs.json"),
        governance=GovernanceState(rate_limit_rpm=10_000),
        tracer=TraceManager(fallback_path=tmp / "traces.jsonl"),
    )
    with TestClient(app) as test_client:
        yield test_client


def _expected_disallowed(bill: DemoBill) -> int:
    """Work the deductions out from the bill's own data, independently of the audit tools."""
    over_cap = max(0, bill.room_rent - bill.room_cap)
    total = over_cap * bill.days
    for line in bill.lines:
        if line.category == "associated_medical":
            total += round(line.amount * (over_cap / bill.room_rent))
        elif line.category == "consumables" or line.description.endswith(
            ("(billed twice)", "(duplicate posting)")
        ):
            total += line.amount
    return total


def _audit(client: TestClient, bill_name: str, language: str = "en") -> dict:
    resp = client.post(
        "/v1/audit/full",
        data={
            "sample_policy": "starshield_gold_policy_v2026.pdf",
            "sample_bill": bill_name,
            "language": language,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.parametrize("seed", SEEDS)
def test_generated_bill_is_audited_correctly(client: TestClient, seed: int) -> None:
    bill = build_demo_bill(seed)
    report = _audit(client, demo_bill_name(seed))

    assert report["bill_id"] == bill.bill_id
    # Descriptions survive the PDF round trip whole, or the UI could not translate them.
    assert [i["description"] for i in report["line_items"]] == [x.description for x in bill.lines]
    assert report["total_billed_inr"] == bill.total
    assert report["total_disallowed_inr"] == _expected_disallowed(bill)

    missing = [d for d in report["missing_docs_checklist"] if d["required"] and not d["present"]]
    assert bool(missing) == ("documents" in bill.traps)
    tools_that_cut = {i["tool_used"] for i in report["line_items"] if i["disallowed_inr"]}
    assert ("calc_proportionate_deduction" in tools_that_cut) == ("room_rent" in bill.traps)
    assert ("detect_duplicate_charges" in tools_that_cut) == ("duplicate" in bill.traps)
    assert ("check_irdai_non_payable" in tools_that_cut) == ("consumables" in bill.traps)

    assert f"Blocked {len(bill.hidden_instructions)} hidden" in report["security_alerts"][0]
    assert sum(report["pii_masked_counts"].values()) >= 6


def test_seeds_cover_every_treatment_and_problem() -> None:
    bills = [build_demo_bill(seed) for seed in SEEDS]
    assert {b.treatment for b in bills} == set(TREATMENTS)
    problems = {"room_rent", "duplicate", "consumables", "documents"}
    assert set().union(*(b.traps for b in bills)) == problems
    assert {len(b.hidden_instructions) for b in bills} == {1, 2, 3}
    assert all(len(b.traps) >= 2 for b in bills)
    assert len({b.total for b in bills}) >= len(bills) - 2


def test_each_demo_click_gives_a_different_report(client: TestClient) -> None:
    names = [client.post("/v1/samples/demo").json()["bill"] for _ in range(8)]
    assert len(set(names)) == len(names)
    for before, after in pairwise(_audit(client, name) for name in names):
        assert before["overall_decision"] != after["overall_decision"]
        assert before["line_items"] != after["line_items"]


def test_same_bill_can_be_audited_again_in_another_language(client: TestClient) -> None:
    name = client.post("/v1/samples/demo").json()["bill"]
    english, telugu = _audit(client, name), _audit(client, name, "te")
    assert english["bill_id"] == telugu["bill_id"]
    assert english["total_disallowed_inr"] == telugu["total_disallowed_inr"]


def test_demo_bill_names() -> None:
    seed = new_demo_seed()
    assert parse_demo_bill_name(demo_bill_name(seed)) == seed
    for bad in ("demo_bill_.pdf", "demo_bill_../../x.pdf", "bill_01_clean_approved.pdf"):
        assert parse_demo_bill_name(bad) is None
