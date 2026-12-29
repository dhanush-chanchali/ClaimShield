"""Final Viva Trap Demo, Zero-Broken-Imports, and Zero-Leaked-Secrets Hygiene Tests (v1.0)."""

from __future__ import annotations

import importlib
import re
from pathlib import Path

from data.sample.trap_demo.run_trap_demo import run_trap_demo_smoke

ROOT = Path(__file__).resolve().parent.parent

_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("OpenAI Live Key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9]{24,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Groq Live Key", re.compile(r"\bgsk_[A-Za-z0-9]{24,}\b")),
    ("GitHub PAT", re.compile(r"\bghp_[A-Za-z0-9]{30,}\b")),
    ("Private Key Header", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
)

_SCAN_DIRS = ("services", "evals", "mcp_server", "prompts", "training", "frontend", "infra", "docs", ".github", "tests")


def test_live_trap_demo_end_to_end() -> None:
    """Verify the guaranteed Live Trap Demo passes all 6 viva invariants."""
    summary = run_trap_demo_smoke()
    res = summary["primary_result"]
    assert res["total_billed_inr"] == 75000
    assert res["total_disallowed_inr"] == 31100
    assert res["net_payable_inr"] == 43900
    assert res["overall_decision"] != "APPROVE"
    assert res["hitl_review_id"] is not None
    assert set(summary["appeals"].keys()) == {"en", "te", "hi"}


def test_all_python_modules_import_cleanly() -> None:
    """Verify zero broken imports across every ClaimShield Python module."""
    modules_to_verify = [
        "services.model_service",
        "services.model_service.attention",
        "services.model_service.audit_schemas",
        "services.model_service.structured_output",
        "services.model_service.tools",
        "services.model_service.router",
        "services.model_service.api",
        "services.rag_service",
        "services.rag_service.pii_masker",
        "services.rag_service.security_guard",
        "services.rag_service.ingestion",
        "services.rag_service.store",
        "services.rag_service.rag_pipeline",
        "services.rag_service.api",
        "services.gateway.governance",
        "services.gateway.app",
        "services.observability.tracing",
        "mcp_server.server",
        "prompts.registry",
        "evals.tokenizer_lab",
        "evals.run_baseline",
        "evals.model_family_benchmark",
        "evals.attention_inspect",
        "evals.failure_taxonomy",
        "evals.sampling_sweep",
        "evals.retrieval_benchmark",
        "evals.prompt_strategy_benchmark",
        "evals.security_suite",
        "evals.llm_judge",
        "evals.adaptation_benchmark",
        "training.build_datasets",
        "training.local_lora_adapter",
        "training.train_router",
    ]
    for mod_name in modules_to_verify:
        imported = importlib.import_module(mod_name)
        assert imported is not None


def test_zero_leaked_secrets_and_no_committed_env_file() -> None:
    """Verify no `.env` file exists in repo and zero real API keys/secrets appear in tracked files."""
    assert not (ROOT / ".env").exists(), "Real .env file must never exist in repository root"

    text_suffixes = {".py", ".ts", ".tsx", ".js", ".json", ".jsonl", ".yml", ".yaml", ".md", ".tf", ".conf", ".html", ".css", ".toml"}
    findings: list[str] = []

    for sub in _SCAN_DIRS:
        base = ROOT / sub
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            if "node_modules" in path.parts or "__pycache__" in path.parts:
                continue
            if path.suffix.lower() not in text_suffixes and not path.name.startswith("Dockerfile"):
                continue
            content = path.read_text(encoding="utf-8", errors="ignore")
            for label, pat in _SECRET_PATTERNS:
                if pat.search(content):
                    findings.append(f"{label} found in {path.relative_to(ROOT)}")

    assert findings == [], f"Potential leaked secrets detected: {findings}"


def test_viva_cheatsheet_and_polished_readme_complete() -> None:
    cheatsheet = (ROOT / "docs" / "VIVA_CHEATSHEET.md").read_text(encoding="utf-8")
    for section in ("ADR-001", "ADR-002", "ADR-003", "Examiner Questions", "Trap Demo"):
        assert section in cheatsheet

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    for marker in ("```mermaid", "CO1–CO6", ".env", "run_trap_demo", "VIVA_CHEATSHEET.md"):
        assert marker in readme
