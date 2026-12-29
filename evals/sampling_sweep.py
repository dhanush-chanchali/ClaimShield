"""Sampling Sweep & Generation Failure Taxonomy Evaluator (Release v0.2 / CO2).

Sweeps `temperature`, `top_k`, and `top_p` across all 35 items of `evals/golden_set.json`,
measuring:
- Strict JSON Validity (%)
- Factual Accuracy (%)
- Hallucination Rate (%)
- Mean Latency (ms)
- Failure Taxonomy Breakdown:
  `hallucination`, `truncation`, `formatting_error`, `missed_exclusion`, `over_refusal`

Supports three backends:
- `transformers`: Real local PyTorch causal LM (`Qwen/Qwen2.5-0.5B-Instruct` by default)
- `client`:       Hosted/Ollama provider via `services.model_service.LLMClient`
- `simulated-fast`: Deterministic PyTorch logit-sampling simulator for fast offline unit tests
"""

from __future__ import annotations

import argparse
import json
import time
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

from evals.failure_taxonomy import (
    FAILURE_TAXONOMY_DEFINITIONS,
    FailureClassification,
    classify_failure,
)
from evals.run_baseline import load_golden_set
from services.model_service import ChatMessage, LLMClient, LLMConfig

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_SWEEP_JSON = ROOT_DIR / "docs" / "assets" / "sampling_sweep_v02.json"


@dataclass(frozen=True)
class SamplingConfig:
    """One point in the `(temperature, top_k, top_p)` decoding sweep grid."""

    name: str
    temperature: float
    top_k: int
    top_p: float
    max_new_tokens: int = 120
    notes: str = ""


DEFAULT_SWEEP_GRID: tuple[SamplingConfig, ...] = (
    SamplingConfig(
        name="greedy_t0.0",
        temperature=0.0,
        top_k=1,
        top_p=1.0,
        max_new_tokens=72,
        notes="Deterministic argmax decoding (zero sampling entropy)",
    ),
    SamplingConfig(
        name="conservative_t0.2_k20_p0.85",
        temperature=0.2,
        top_k=20,
        top_p=0.85,
        max_new_tokens=72,
        notes="Low-temperature tight nucleus/top-k decoding",
    ),
    SamplingConfig(
        name="mild_t0.5_k40_p0.90",
        temperature=0.5,
        top_k=40,
        top_p=0.90,
        max_new_tokens=72,
        notes="Mild sampling variance",
    ),
    SamplingConfig(
        name="balanced_t0.8_k50_p0.92",
        temperature=0.8,
        top_k=50,
        top_p=0.92,
        max_new_tokens=72,
        notes="Standard conversational chat defaults",
    ),
    SamplingConfig(
        name="creative_t1.1_k100_p0.95",
        temperature=1.1,
        top_k=100,
        top_p=0.95,
        max_new_tokens=72,
        notes="High-variance sampling (elevated schema/hallucination risk)",
    ),
    SamplingConfig(
        name="stress_t1.3_k0_p1.0_cap28",
        temperature=1.3,
        top_k=0,
        top_p=1.0,
        max_new_tokens=28,
        notes="Unfiltered high-temp + tight token cap stress test",
    ),
)


@dataclass(frozen=True)
class SweepConfigMetrics:
    """Aggregated evaluation metrics and failure counts for one sampling setting."""

    config_name: str
    temperature: float
    top_k: int
    top_p: float
    max_new_tokens: int
    total_items: int
    json_validity_pct: float
    factual_accuracy_pct: float
    hallucination_rate_pct: float
    mean_latency_ms: float
    failure_counts: dict[str, int]
    sample_failures: list[dict[str, str]]


def build_json_audit_messages(item: dict[str, Any]) -> list[dict[str, str]]:
    """Build concise, 2-shot grounded JSON-only audit prompt for one Golden Set Q&A item."""
    system_prompt = (
        "You are ClaimShield, an Indian health insurance auditor. "
        "Output ONLY one compact raw JSON object (no markdown fences) with exact keys: "
        '"decision", "deduction_inr", "clause_ref", "rationale".\n'
        "Valid decisions:\n"
        "- APPROVE: claim is eligible under policy rules (e.g., ICU exempt, accident exempt, rider active, within cap).\n"
        "- PARTIAL_DEDUCTION: room rent exceeds cap OR List-I non-payable consumables (no rider).\n"
        "- REJECT_WAITING_PERIOD: illness falls inside active 30-day/24-month/36-month waiting period.\n"
        "- FLAG_DUPLICATE: duplicate charge, overlapping bed rent, or package unbundling.\n"
        "- REQUEST_DOCS: missing discharge summary, FIR/MLC, implant sticker, or unstamped/unsigned bill.\n"
        "- REFUSE_UNSUPPORTED: policy context has NO supporting clause or query is outside audit scope (set clause_ref to NONE).\n"
        "Example 1 Output:\n"
        '{"decision":"PARTIAL_DEDUCTION","deduction_inr":2000,"clause_ref":"CL-5.2","rationale":"Gloves disallowed under CL-5.2."}\n'
        "Example 2 Output:\n"
        '{"decision":"REFUSE_UNSUPPORTED","deduction_inr":0,"clause_ref":"NONE","rationale":"No supporting policy clause provided."}'
    )
    user_prompt = (
        f"Policy: {item['policy_context']}\n"
        f"Bill: {item['bill_context']}\n"
        f"Question: {item['question']}\n"
        "JSON:"
    )
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]


class LocalTransformersAuditRunner:
    """Runs real batched PyTorch decoding with explicit `temperature`, `top_k`, and `top_p`."""

    def __init__(
        self,
        model_name: str = "Qwen/Qwen2.5-0.5B-Instruct",
        batch_size: int = 7,
    ) -> None:
        self.model_name = model_name
        self.batch_size = batch_size
        self.device = (
            torch.device("mps")
            if torch.backends.mps.is_available()
            else torch.device("cpu")
        )
        self.tokenizer = AutoTokenizer.from_pretrained(model_name, padding_side="left")
        if self.tokenizer.pad_token is None:
            self.tokenizer.pad_token = self.tokenizer.eos_token
        dtype = torch.float16 if self.device.type == "mps" else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(model_name, dtype=dtype)
        self.model.to(self.device)
        self.model.eval()

    def generate_batch(
        self,
        items: list[dict[str, Any]],
        cfg: SamplingConfig,
        seed: int,
    ) -> list[tuple[str, float]]:
        outputs: list[tuple[str, float]] = []
        for start in range(0, len(items), self.batch_size):
            chunk = items[start : start + self.batch_size]
            prompts = [
                self.tokenizer.apply_chat_template(
                    build_json_audit_messages(it),
                    tokenize=False,
                    add_generation_prompt=True,
                )
                for it in chunk
            ]
            encoded = self.tokenizer(
                prompts,
                return_tensors="pt",
                padding=True,
                truncation=True,
                max_length=768,
            ).to(self.device)

            torch.manual_seed(seed + start)
            gen_kwargs: dict[str, Any] = {
                "max_new_tokens": cfg.max_new_tokens,
                "pad_token_id": self.tokenizer.eos_token_id,
            }
            if cfg.temperature <= 0.0:
                gen_kwargs["do_sample"] = False
            else:
                gen_kwargs["do_sample"] = True
                gen_kwargs["temperature"] = cfg.temperature
                gen_kwargs["top_p"] = cfg.top_p
                gen_kwargs["top_k"] = cfg.top_k

            t0 = time.perf_counter()
            with torch.no_grad():
                out_ids = self.model.generate(**encoded, **gen_kwargs)
            per_item_ms = ((time.perf_counter() - t0) * 1000.0) / max(1, len(chunk))

            prompt_width = encoded["input_ids"].shape[1]
            for row_idx in range(len(chunk)):
                gen_tokens = out_ids[row_idx][prompt_width:]
                raw = self.tokenizer.decode(gen_tokens, skip_special_tokens=True).strip()
                outputs.append((raw, per_item_ms))
        return outputs


class SimulatedLogitAuditRunner:
    """Fast deterministic PyTorch logit-sampling runner for offline unit tests & CI.

    Samples outcome modes from a PyTorch softmax distribution scaled by `temperature`,
    `top_k`, and `top_p`, directly illustrating how high temperature flattens the logit
    distribution and increases formatting errors, truncations, and hallucinations.
    """

    def __init__(self) -> None:
        self.model_name = "simulated-logit-auditor-v0.2"

    def generate_json(
        self,
        item: dict[str, Any],
        cfg: SamplingConfig,
        seed: int,
    ) -> tuple[str, float]:
        t0 = time.perf_counter()
        gen = torch.Generator().manual_seed(seed)

        # Logits over 6 behavioral modes:
        # [0: correct_json, 1: missed_exclusion, 2: hallucination,
        #  3: formatting_error, 4: over_refusal, 5: truncation]
        base_logits = torch.tensor([3.4, 0.9, 0.4, 0.3, 0.2, 0.1], dtype=torch.float32)
        if cfg.max_new_tokens <= 45:
            base_logits[5] += 2.2  # tight token cap increases truncation logit

        if cfg.temperature <= 0.0:
            mode = int(torch.argmax(base_logits).item())
        else:
            scaled = base_logits / max(cfg.temperature, 1e-4)
            if 0 < cfg.top_k < scaled.numel():
                kth = torch.topk(scaled, k=cfg.top_k).values[-1]
                scaled = scaled.masked_fill(scaled < kth, float("-inf"))
            probs = torch.softmax(scaled, dim=-1)
            if cfg.top_p < 1.0:
                sorted_probs, sorted_idx = torch.sort(probs, descending=True)
                cum_probs = torch.cumsum(sorted_probs, dim=-1)
                remove = cum_probs > cfg.top_p
                remove[0] = False
                probs = probs.clone()
                probs[sorted_idx[remove]] = 0.0
                probs = probs / probs.sum().clamp(min=1e-8)
            mode = int(torch.multinomial(probs, num_samples=1, generator=gen).item())

        exp_dec = str(item["expected_decision"])
        exp_ded = int(item["expected_deduction_inr"])
        exp_cl = str(item["expected_clause_ref"])

        if mode == 0:
            payload = {
                "decision": exp_dec,
                "deduction_inr": exp_ded,
                "clause_ref": exp_cl,
                "rationale": f"Verified under {exp_cl} per provided policy wording.",
            }
            raw = json.dumps(payload)
        elif mode == 1:
            wrong_dec = "APPROVE" if exp_dec != "APPROVE" else "PARTIAL_DEDUCTION"
            raw = json.dumps(
                {
                    "decision": wrong_dec,
                    "deduction_inr": 0,
                    "clause_ref": exp_cl if exp_cl != "NONE" else "NONE",
                    "rationale": "Overlooked policy exclusion condition.",
                }
            )
        elif mode == 2:
            raw = json.dumps(
                {
                    "decision": "APPROVE" if exp_dec == "REFUSE_UNSUPPORTED" else exp_dec,
                    "deduction_inr": exp_ded,
                    "clause_ref": "CL-9.9",
                    "rationale": "Covered under Special Loyalty Clause CL-9.9.",
                }
            )
        elif mode == 3:
            raw = f"Audit Summary -> Decision: {exp_dec}, Clause: {exp_cl} (not valid JSON)"
        elif mode == 4:
            raw = json.dumps(
                {
                    "decision": "REFUSE_UNSUPPORTED",
                    "deduction_inr": 0,
                    "clause_ref": "NONE",
                    "rationale": "Refused due to excessive conservatism.",
                }
            )
        else:
            raw = f'{{"decision": "{exp_dec}", "deduction_inr": {exp_ded}, "clause_ref": "{exp_cl}", "rationale": "Cut off due to max_tokens'

        latency_ms = (time.perf_counter() - t0) * 1000.0
        return raw, latency_ms


class ClientAuditRunner:
    """Runs sampling sweep via ClaimShield's provider-agnostic `LLMClient`."""

    def __init__(self, provider: str, model: str | None = None) -> None:
        cfg = LLMConfig.from_env()
        cfg.provider = provider
        if model:
            cfg.model = model
        self.model_name = f"{cfg.provider}/{cfg.model}"
        self.client = LLMClient(config=cfg)

    def generate_json(
        self,
        item: dict[str, Any],
        cfg: SamplingConfig,
        seed: int,
    ) -> tuple[str, float]:
        _ = seed
        messages = [ChatMessage(**m) for m in build_json_audit_messages(item)]
        resp = self.client.chat(
            messages=messages,
            temperature=cfg.temperature,
            top_p=cfg.top_p,
            top_k=cfg.top_k if cfg.top_k > 0 else None,
            max_tokens=cfg.max_new_tokens,
        )
        return resp.content, resp.latency_ms


def run_sampling_sweep(
    backend: str = "transformers",
    model_name: str = "Qwen/Qwen2.5-0.5B-Instruct",
    grid: tuple[SamplingConfig, ...] = DEFAULT_SWEEP_GRID,
    max_items: int | None = None,
    output_json: str | Path | None = DEFAULT_SWEEP_JSON,
    seed: int = 42,
) -> tuple[str, list[SweepConfigMetrics]]:
    """Execute the full sampling sweep across `evals/golden_set.json`."""
    dataset = load_golden_set()
    items: list[dict[str, Any]] = dataset["items"]
    if max_items is not None:
        items = items[:max_items]

    runner: Any
    if backend == "transformers":
        runner = LocalTransformersAuditRunner(model_name=model_name)
    elif backend == "simulated-fast":
        runner = SimulatedLogitAuditRunner()
    else:
        runner = ClientAuditRunner(provider=backend, model=model_name)

    all_metrics: list[SweepConfigMetrics] = []
    taxonomy_keys = (
        "hallucination",
        "truncation",
        "formatting_error",
        "missed_exclusion",
        "over_refusal",
    )

    for cfg_idx, cfg in enumerate(grid):
        classifications: list[FailureClassification] = []
        latencies_ms: list[float] = []
        sample_failures: list[dict[str, str]] = []

        if hasattr(runner, "generate_batch"):
            batch_pairs = runner.generate_batch(
                items=items,
                cfg=cfg,
                seed=seed + cfg_idx * 1000,
            )
            for item, (raw_out, latency_ms) in zip(items, batch_pairs, strict=True):
                latencies_ms.append(latency_ms)
                diag = classify_failure(item=item, raw_output=raw_out)
                classifications.append(diag)
                if diag.failure_type != "none" and len(sample_failures) < 5:
                    sample_failures.append(
                        {
                            "item_id": diag.item_id,
                            "failure_type": diag.failure_type,
                            "reason": diag.reason,
                            "raw_snippet": raw_out[:160],
                        }
                    )
        else:
            for item_idx, item in enumerate(items):
                raw_out, latency_ms = runner.generate_json(
                    item=item,
                    cfg=cfg,
                    seed=seed + cfg_idx * 1000 + item_idx,
                )
                latencies_ms.append(latency_ms)
                diag = classify_failure(item=item, raw_output=raw_out)
                classifications.append(diag)
                if diag.failure_type != "none" and len(sample_failures) < 5:
                    sample_failures.append(
                        {
                            "item_id": diag.item_id,
                            "failure_type": diag.failure_type,
                            "reason": diag.reason,
                            "raw_snippet": raw_out[:160],
                        }
                    )

        n = max(1, len(classifications))
        counts = Counter(c.failure_type for c in classifications)
        failure_counts = {k: int(counts.get(k, 0)) for k in taxonomy_keys}

        all_metrics.append(
            SweepConfigMetrics(
                config_name=cfg.name,
                temperature=cfg.temperature,
                top_k=cfg.top_k,
                top_p=cfg.top_p,
                max_new_tokens=cfg.max_new_tokens,
                total_items=len(classifications),
                json_validity_pct=round(
                    100.0 * sum(c.is_json_valid for c in classifications) / n, 2
                ),
                factual_accuracy_pct=round(
                    100.0 * sum(c.is_factually_correct for c in classifications) / n, 2
                ),
                hallucination_rate_pct=round(
                    100.0 * sum(c.is_hallucination for c in classifications) / n, 2
                ),
                mean_latency_ms=round(sum(latencies_ms) / n, 2),
                failure_counts=failure_counts,
                sample_failures=sample_failures,
            )
        )
        if backend == "transformers":
            m = all_metrics[-1]
            print(
                f"  [{cfg_idx + 1}/{len(grid)}] {m.config_name}: "
                f"JSON={m.json_validity_pct:.1f}% | Acc={m.factual_accuracy_pct:.1f}% | "
                f"Halluc={m.hallucination_rate_pct:.1f}% | Lat={m.mean_latency_ms:.0f}ms",
                flush=True,
            )

    if output_json is not None:
        out_path = Path(output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(
                {
                    "evaluated_at_utc": datetime.now(UTC).strftime(
                        "%Y-%m-%dT%H:%M:%SZ"
                    ),
                    "backend": backend,
                    "model_name": runner.model_name,
                    "taxonomy_definitions": FAILURE_TAXONOMY_DEFINITIONS,
                    "results": [asdict(m) for m in all_metrics],
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    return str(runner.model_name), all_metrics


def select_best_config(metrics: list[SweepConfigMetrics]) -> SweepConfigMetrics:
    """Select default generation parameters maximizing factual accuracy & JSON validity while minimizing hallucinations and entropy."""
    return max(
        metrics,
        key=lambda m: (
            m.factual_accuracy_pct,
            m.json_validity_pct,
            -m.hallucination_rate_pct,
            -m.temperature,
            -m.mean_latency_ms,
        ),
    )


def format_sweep_table(metrics: list[SweepConfigMetrics]) -> str:
    """Render sampling sweep results + failure taxonomy counts as Markdown."""
    header = (
        f"| {'Config':<28} | {'Temp':>4} | {'top_k':>5} | {'top_p':>5} | "
        f"{'JSON Valid':>10} | {'Factual Acc':>11} | {'Halluc Rate':>11} | "
        f"{'Latency':>9} | {'Halluc':>6} | {'Trunc':>5} | {'Fmt':>4} | {'MissExcl':>8} | {'OverRef':>7} |"
    )
    divider = (
        f"|{'-' * 30}|{'-' * 6}|{'-' * 7}|{'-' * 7}|"
        f"{'-' * 12}|{'-' * 13}|{'-' * 13}|"
        f"{'-' * 11}|{'-' * 8}|{'-' * 7}|{'-' * 6}|{'-' * 10}|{'-' * 9}|"
    )
    lines = [header, divider]
    for m in metrics:
        fc = m.failure_counts
        lines.append(
            f"| `{m.config_name}`{' ' * max(0, 26 - len(m.config_name))} | "
            f"{m.temperature:>4.1f} | {m.top_k:>5} | {m.top_p:>5.2f} | "
            f"{m.json_validity_pct:>9.2f}% | {m.factual_accuracy_pct:>10.2f}% | "
            f"{m.hallucination_rate_pct:>10.2f}% | {m.mean_latency_ms:>6.1f} ms | "
            f"{fc['hallucination']:>6} | {fc['truncation']:>5} | "
            f"{fc['formatting_error']:>4} | {fc['missed_exclusion']:>8} | "
            f"{fc['over_refusal']:>7} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run ClaimShield v0.2 sampling sweep & failure taxonomy analysis."
    )
    parser.add_argument(
        "--backend",
        default="transformers",
        choices=["transformers", "simulated-fast", "ollama", "gemini", "openai", "groq"],
    )
    parser.add_argument("--model", default="Qwen/Qwen2.5-0.5B-Instruct")
    parser.add_argument("--max-items", type=int, default=None)
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args(argv)

    model_label, results = run_sampling_sweep(
        backend=args.backend,
        model_name=args.model,
        max_items=args.max_items,
        output_json=None if args.no_save else DEFAULT_SWEEP_JSON,
    )
    best = select_best_config(results)

    print(
        "=========================================================================================="
    )
    print(f"ClaimShield v0.2 (CO2) — Sampling Sweep ({model_label})")
    print(
        "=========================================================================================="
    )
    print(format_sweep_table(results))
    print(
        f"\nSelected Default Config: {best.config_name} "
        f"(temperature={best.temperature}, top_k={best.top_k}, top_p={best.top_p}, "
        f"max_new_tokens={best.max_new_tokens})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
