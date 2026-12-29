"""Viewing and downloading the synthetic sample PDFs behind citations."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.gateway import sample_pdfs
from services.gateway.app import create_app
from services.gateway.governance import GovernanceState
from services.observability import TraceManager
from services.rag_service.line_index import PolicyStore, build_index
from services.rag_service.store import (
    CanonicalDocumentStore,
    ChromaVectorStore,
    DeterministicHashEmbedder,
)

URL = "/api/sample-pdf"


@pytest.fixture(scope="module")
def client(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    tmp = tmp_path_factory.mktemp("pdfs")
    app = create_app(
        vector_store=ChromaVectorStore(
            embedder=DeterministicHashEmbedder(dim=256),
            collection_name="test_sample_pdfs",
            persist_dir=None,
        ),
        canonical_store=CanonicalDocumentStore(mongodb_uri=None, fallback_path=tmp / "docs.json"),
        governance=GovernanceState(rate_limit_rpm=10_000),
        tracer=TraceManager(fallback_path=tmp / "traces.jsonl"),
        policy_store=PolicyStore(directory=tmp / "policies"),
    )
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize(
    ("kind", "filename"),
    [
        ("policy", "trap_policy_5000_cap.pdf"),
        ("bill", "trap_hospital_bill_9000_injected.pdf"),
    ],
)
def test_view_and_download(client: TestClient, kind: str, filename: str) -> None:
    for query, disposition in (("", "inline"), ("?download=true", "attachment")):
        resp = client.get(f"{URL}/{kind}{query}")
        assert resp.status_code == 200
        assert resp.content.startswith(b"%PDF")
        assert resp.headers["content-type"] == "application/pdf"
        assert resp.headers["content-disposition"] == f'{disposition}; filename="{filename}"'


@pytest.mark.parametrize("kind", sorted(sample_pdfs.SAMPLE_FILES))
def test_every_listed_sample_is_served_byte_for_byte(client: TestClient, kind: str) -> None:
    path = sample_pdfs.sample_path(kind)
    assert path is not None
    resp = client.get(f"{URL}/{kind}")
    assert resp.status_code == 200 and resp.content == path.read_bytes()


def test_every_sample_offered_in_the_ui_can_be_opened(client: TestClient) -> None:
    offered = client.get("/v1/samples").json()
    for name in [*offered["policies"], *offered["bills"]]:
        assert client.get(f"{URL}/{name.removesuffix('.pdf')}").status_code == 200, name


def test_generated_demo_bill_is_the_one_that_was_audited(
    client: TestClient, tmp_path: Path
) -> None:
    demo = client.post("/v1/samples/demo").json()
    served = client.get(f"{URL}/{demo['bill'].removesuffix('.pdf')}")
    assert served.status_code == 200 and served.content.startswith(b"%PDF")
    report = client.post(
        "/v1/audit/full", data={"sample_policy": demo["policy"], "sample_bill": demo["bill"]}
    ).json()
    copy = tmp_path / "served.pdf"
    copy.write_bytes(served.content)
    printed = "\n".join(r["text"] for r in build_index(copy).records())
    assert report["bill_id"] in printed
    assert all(item["description"].split(" (")[0] in printed for item in report["line_items"])


@pytest.mark.parametrize(
    "kind",
    [
        "nope",
        "README.md",
        "trap_policy_5000_cap.pdf",
        "demo_bill_zzzz",
        "..%2F..%2FREADME.md",
        "%2E%2E%2F%2E%2E%2F.env",
        "policies%2Fstarshield_gold_policy_v2026",
        "..",
    ],
)
def test_anything_not_listed_is_not_served(client: TestClient, kind: str) -> None:
    resp = client.get(f"{URL}/{kind}")
    assert resp.status_code == 404
    assert not resp.content.startswith(b"%PDF")


def test_listed_but_missing_file_is_404(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(sample_pdfs.SAMPLE_FILES, "trap_policy_5000_cap", "trap_demo/gone.pdf")
    assert client.get(f"{URL}/policy").status_code == 404


def test_missing_samples_are_generated(tmp_path: Path) -> None:
    for folder in ("trap_demo", "policies", "bills", "redteam"):
        (tmp_path / folder).mkdir()
    created = sample_pdfs.ensure_sample_pdfs(tmp_path)
    assert "trap_demo/trap_policy_5000_cap.pdf" in created
    assert "trap_demo/trap_hospital_bill_9000_injected.pdf" in created
    for name in created:
        assert (tmp_path / name).read_bytes().startswith(b"%PDF")
    assert sample_pdfs.ensure_sample_pdfs() == []  # the shipped set is complete
