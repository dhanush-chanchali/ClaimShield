"""Unit tests verifying ClaimShield v0.1 monorepo layout, .gitignore rules, and synthetic-only data."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_required_monorepo_directories_exist() -> None:
    required_dirs = [
        "services/gateway",
        "services/rag_service",
        "services/model_service",
        "frontend",
        "mcp_server",
        "prompts",
        "evals",
        "training",
        "data/sample",
        "infra/docker",
        "infra/terraform",
        "docs/adrs",
        ".github/workflows",
    ]
    for rel in required_dirs:
        target = ROOT / rel
        assert target.is_dir(), f"Missing required monorepo directory: {rel}"


def test_required_root_files_and_gitignore_entries() -> None:
    for filename in (".gitignore", ".env.example", "pyproject.toml", "README.md"):
        assert (ROOT / filename).is_file(), f"Missing required root file: {filename}"

    gitignore_text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for pattern in (
        ".env",
        ".venv/",
        "node_modules/",
        "__pycache__/",
        "data/chroma/",
        ".terraform/",
    ):
        assert pattern in gitignore_text, f".gitignore must ignore {pattern}"


def test_sample_data_is_strictly_synthetic_no_phi() -> None:
    sample_files = list((ROOT / "data" / "sample").glob("*.json"))
    assert len(sample_files) >= 2, "Expected synthetic sample JSON files in data/sample/"

    for sample_file in sample_files:
        payload = json.loads(sample_file.read_text(encoding="utf-8"))
        meta = payload.get("metadata", {})
        assert meta.get("synthetic") is True, f"{sample_file.name} must declare synthetic=True"
        assert (
            meta.get("contains_phi") is False
        ), f"{sample_file.name} must declare contains_phi=False"
