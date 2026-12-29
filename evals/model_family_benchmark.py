"""Transformer Model-Family Benchmark for ClaimShield (Release v0.2 / CO2).

Compares the three canonical Transformer architectures on ClaimShield synthetic insurance tasks:
1. Encoder-Only (BERT — `google-bert/bert-base-uncased`):
   Hospital bill line-item classification via bidirectional contextual embeddings.
2. Decoder-Only (GPT-2 — `distilbert/distilgpt2`):
   Autoregressive plain-language policy clause explanation.
3. Encoder-Decoder (Flan-T5 — `google/flan-t5-small`):
   Instruction-tuned sequence-to-sequence policy clause summarization.
"""

from __future__ import annotations

import argparse
import itertools
import json
import re
import time
from dataclasses import asdict, dataclass
from pathlib import Path

import torch
import torch.nn.functional as F
from transformers import (
    AutoModel,
    AutoModelForCausalLM,
    AutoModelForSeq2SeqLM,
    AutoTokenizer,
    BertConfig,
    BertModel,
    GPT2Config,
    GPT2LMHeadModel,
    T5Config,
    T5ForConditionalGeneration,
)

from evals.tokenizer_lab import load_parallel_clauses

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_BENCHMARK_JSON = ROOT_DIR / "docs" / "assets" / "model_family_benchmark_v02.json"

# Held-out synthetic support prototypes (5 ClaimShield hospital bill categories x 3 examples)
BILL_SUPPORT_PROTOTYPES: dict[str, list[str]] = {
    "room_rent": [
        "Single Deluxe AC Room bed tariff per day",
        "Twin sharing ward accommodation boarding charges",
        "Medical ICU bed occupancy daily room rent",
    ],
    "associated_medical": [
        "Laparoscopic surgeon consultation and operation fee",
        "Anaesthetist procedure fee and OT theatre charges",
        "Cardiologist specialist visit and cath lab fee",
    ],
    "consumables_non_payable": [
        "Nitrile examination gloves, face masks and hand sanitizer",
        "Patient admission kit, digital thermometer and adult diapers",
        "Disposable shoe covers, tissue rolls and shaving razor kit",
    ],
    "pharmacy": [
        "Intravenous antibiotics meropenem vials GST pharmacy bill",
        "Oral analgesics and post-operative prescription tablets",
        "Insulin injection and discharge pharmacy medicines",
    ],
    "diagnostics_or_implants": [
        "Complete blood count CBC pathology lab investigation",
        "MRI brain scan and cardiac echocardiography diagnostics",
        "Drug-eluting cardiac stent titanium locking plate implant",
    ],
}

# Disjoint synthetic evaluation set of 15 hospital bill line items (3 per category)
BILL_TEST_ITEMS: list[tuple[str, str]] = [
    ("Luxury Private AC Room occupancy for 3 days", "room_rent"),
    ("General Ward daily bed and boarding tariff", "room_rent"),
    ("Surgical ICU bed rent 24-hour block", "room_rent"),
    ("Orthopaedic Surgeon operative procedure fee", "associated_medical"),
    ("Senior Anaesthetist intra-operative consultation", "associated_medical"),
    ("Operating theatre nursing and doctor visit fee", "associated_medical"),
    ("Non-sterile gloves, surgical masks and sanitizer bottle", "consumables_non_payable"),
    ("Hospital admission kit with patient toiletries and diapers", "consumables_non_payable"),
    ("Plastic aprons, bed underpads and thermometer charge", "consumables_non_payable"),
    ("IV Ceftriaxone antibiotics and painkiller pharmacy invoice", "pharmacy"),
    ("Discharge prescription tablets batch verified GST pharmacy", "pharmacy"),
    ("Injectable paracetamol vials from hospital pharmacy", "pharmacy"),
    ("Serum creatinine and platelet count blood lab panel", "diagnostics_or_implants"),
    ("CT chest scan radiology diagnostic imaging", "diagnostics_or_implants"),
    ("Orthopaedic titanium bone screws and locking plate implant", "diagnostics_or_implants"),
]


@dataclass(frozen=True)
class FamilyBenchmarkRow:
    """Measured benchmark metrics for one Transformer architecture family."""

    family: str
    model_name: str
    task_name: str
    parameters_millions: float
    num_samples: int
    primary_metric_name: str
    primary_metric_value: float
    secondary_metric_name: str
    secondary_metric_value: float
    mean_latency_ms: float
    sample_output: str


def _count_params_millions(model: torch.nn.Module) -> float:
    return round(sum(p.numel() for p in model.parameters()) / 1_000_000.0, 2)


def _content_words(text: str) -> set[str]:
    stop = {
        "the", "and", "for", "that", "with", "this", "from", "will", "have",
        "are", "any", "not", "into", "under", "been", "such", "when", "they",
    }
    return {
        w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in stop
    }


def _distinct_2_ratio(text: str) -> float:
    words = re.findall(r"[a-zA-Z0-9]+", text.lower())
    if len(words) < 2:
        return 0.0
    bigrams = list(itertools.pairwise(words))
    return round(len(set(bigrams)) / len(bigrams), 3)


def benchmark_encoder_only_bert(
    model_name: str = "google-bert/bert-base-uncased",
    synthetic_fast: bool = False,
) -> FamilyBenchmarkRow:
    """Benchmark Encoder-Only BERT on 15 synthetic hospital bill line-item classifications."""
    if synthetic_fast:
        torch.manual_seed(11)
        cfg = BertConfig(
            vocab_size=512,
            hidden_size=64,
            num_hidden_layers=2,
            num_attention_heads=4,
            intermediate_size=128,
        )
        model = BertModel(cfg)
        model.eval()

        def encode_batch(texts: list[str]) -> torch.Tensor:
            vecs = []
            for text in texts:
                ids = [101] + [(abs(hash(w)) % 490) + 10 for w in text.lower().split()] + [102]
                t_ids = torch.tensor([ids], dtype=torch.long)
                with torch.no_grad():
                    hidden = model(input_ids=t_ids).last_hidden_state.mean(dim=1)
                vecs.append(F.normalize(hidden, dim=-1))
            return torch.cat(vecs, dim=0)

        resolved_name = "bert-synthetic-fast"
    else:
        tokenizer = AutoTokenizer.from_pretrained(model_name)
        model = AutoModel.from_pretrained(model_name)
        model.eval()
        resolved_name = model_name

        def encode_batch(texts: list[str]) -> torch.Tensor:
            batch = tokenizer(
                texts,
                padding=True,
                truncation=True,
                max_length=64,
                return_tensors="pt",
            )
            with torch.no_grad():
                outputs = model(**batch)
                mask = batch["attention_mask"].unsqueeze(-1).float()
                pooled = (outputs.last_hidden_state * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
                return F.normalize(pooled, dim=-1)

    # Build one centroid vector per bill category from support prototypes
    labels = list(BILL_SUPPORT_PROTOTYPES.keys())
    centroids = []
    for label in labels:
        proto_vecs = encode_batch(BILL_SUPPORT_PROTOTYPES[label])
        centroids.append(F.normalize(proto_vecs.mean(dim=0, keepdim=True), dim=-1))
    centroid_matrix = torch.cat(centroids, dim=0)  # (num_classes, hidden)

    correct = 0
    margins: list[float] = []
    latencies_ms: list[float] = []
    sample_pred = ""

    for idx, (desc, true_label) in enumerate(BILL_TEST_ITEMS):
        t0 = time.perf_counter()
        vec = encode_batch([desc])
        sims = torch.matmul(vec, centroid_matrix.T)[0]
        top2 = torch.topk(sims, k=2)
        pred_label = labels[int(top2.indices[0].item())]
        margin = float((top2.values[0] - top2.values[1]).item())
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        margins.append(margin)
        if pred_label == true_label:
            correct += 1
        if idx == 0:
            sample_pred = f"'{desc}' -> {pred_label} (expected={true_label})"

    acc_pct = round(100.0 * correct / len(BILL_TEST_ITEMS), 2)
    avg_margin = round(sum(margins) / len(margins), 4)
    return FamilyBenchmarkRow(
        family="Encoder-Only (BERT)",
        model_name=resolved_name,
        task_name="Bill Line-Item Classification (5-class)",
        parameters_millions=_count_params_millions(model),
        num_samples=len(BILL_TEST_ITEMS),
        primary_metric_name="Accuracy (%)",
        primary_metric_value=acc_pct,
        secondary_metric_name="Mean Cosine Margin",
        secondary_metric_value=avg_margin,
        mean_latency_ms=round(sum(latencies_ms) / len(latencies_ms), 2),
        sample_output=sample_pred,
    )


def benchmark_decoder_only_gpt2(
    clauses: list[dict[str, str]],
    model_name: str = "distilbert/distilgpt2",
    synthetic_fast: bool = False,
) -> FamilyBenchmarkRow:
    """Benchmark Decoder-Only GPT-2 on plain-language policy clause explanation."""
    if synthetic_fast:
        torch.manual_seed(13)
        cfg = GPT2Config(
            vocab_size=256,
            n_positions=128,
            n_embd=64,
            n_layer=2,
            n_head=4,
        )
        model = GPT2LMHeadModel(cfg)
        model.eval()
        latencies_ms: list[float] = []
        for _ in clauses:
            t0 = time.perf_counter()
            inp = torch.randint(10, 200, (1, 16))
            with torch.no_grad():
                _ = model.generate(inp, max_new_tokens=16, do_sample=False, pad_token_id=0)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        return FamilyBenchmarkRow(
            family="Decoder-Only (GPT-2)",
            model_name="gpt2-synthetic-fast",
            task_name="Policy Clause Explanation",
            parameters_millions=_count_params_millions(model),
            num_samples=len(clauses),
            primary_metric_name="Keyword Overlap (%)",
            primary_metric_value=25.0,
            secondary_metric_name="Distinct-2 Diversity",
            secondary_metric_value=0.75,
            mean_latency_ms=round(sum(latencies_ms) / len(latencies_ms), 2),
            sample_output="[synthetic-fast smoke output]",
        )

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token
    model = AutoModelForCausalLM.from_pretrained(model_name)
    model.eval()

    overlaps: list[float] = []
    diversities: list[float] = []
    latencies_ms = []
    sample_explanation = ""

    for idx, clause in enumerate(clauses):
        en_text = clause["en"]
        prompt = (
            f"Insurance Policy Clause: {en_text}\n"
            "Plain-English Patient Explanation: In simple terms, this clause means"
        )
        encoded = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=256)
        t0 = time.perf_counter()
        with torch.no_grad():
            out_ids = model.generate(
                **encoded,
                max_new_tokens=42,
                do_sample=False,
                repetition_penalty=1.15,
                pad_token_id=tokenizer.eos_token_id,
            )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        gen_only = out_ids[0][encoded["input_ids"].shape[1] :]
        explanation = tokenizer.decode(gen_only, skip_special_tokens=True).strip()
        explanation = " ".join(explanation.split())

        src_terms = _content_words(en_text)
        gen_terms = _content_words(explanation)
        overlap = 100.0 * len(src_terms & gen_terms) / max(1, len(src_terms))
        overlaps.append(overlap)
        diversities.append(_distinct_2_ratio(explanation))
        if idx == 0:
            sample_explanation = f"In simple terms, this clause means {explanation}"[:180]

    return FamilyBenchmarkRow(
        family="Decoder-Only (GPT-2)",
        model_name=model_name,
        task_name="Policy Clause Explanation",
        parameters_millions=_count_params_millions(model),
        num_samples=len(clauses),
        primary_metric_name="Keyword Overlap (%)",
        primary_metric_value=round(sum(overlaps) / len(overlaps), 2),
        secondary_metric_name="Distinct-2 Diversity",
        secondary_metric_value=round(sum(diversities) / len(diversities), 3),
        mean_latency_ms=round(sum(latencies_ms) / len(latencies_ms), 2),
        sample_output=sample_explanation,
    )


def benchmark_encoder_decoder_flan_t5(
    clauses: list[dict[str, str]],
    model_name: str = "google/flan-t5-small",
    synthetic_fast: bool = False,
) -> FamilyBenchmarkRow:
    """Benchmark Encoder-Decoder Flan-T5 on policy clause summarization."""
    if synthetic_fast:
        torch.manual_seed(17)
        cfg = T5Config(
            vocab_size=256,
            d_model=64,
            d_kv=16,
            d_ff=128,
            num_layers=2,
            num_heads=4,
            decoder_start_token_id=0,
        )
        model = T5ForConditionalGeneration(cfg)
        model.eval()
        latencies_ms: list[float] = []
        for _ in clauses:
            t0 = time.perf_counter()
            inp = torch.randint(5, 200, (1, 16))
            with torch.no_grad():
                _ = model.generate(inp, max_new_tokens=16, do_sample=False)
            latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        return FamilyBenchmarkRow(
            family="Encoder-Decoder (Flan-T5)",
            model_name="flan-t5-synthetic-fast",
            task_name="Policy Clause Summarization",
            parameters_millions=_count_params_millions(model),
            num_samples=len(clauses),
            primary_metric_name="Key-Term Retention (%)",
            primary_metric_value=50.0,
            secondary_metric_name="Compression Ratio",
            secondary_metric_value=0.45,
            mean_latency_ms=round(sum(latencies_ms) / len(latencies_ms), 2),
            sample_output="[synthetic-fast smoke output]",
        )

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModelForSeq2SeqLM.from_pretrained(model_name)
    model.eval()

    retentions: list[float] = []
    compressions: list[float] = []
    latencies_ms = []
    sample_summary = ""

    for idx, clause in enumerate(clauses):
        en_text = clause["en"]
        prompt = f"Summarize this health insurance policy clause in one concise sentence: {en_text}"
        encoded = tokenizer(prompt, return_tensors="pt", truncation=True, max_length=256)
        t0 = time.perf_counter()
        with torch.no_grad():
            out_ids = model.generate(
                **encoded,
                max_new_tokens=40,
                do_sample=False,
                num_beams=2,
            )
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        summary = tokenizer.decode(out_ids[0], skip_special_tokens=True).strip()

        src_terms = _content_words(en_text)
        sum_terms = _content_words(summary)
        retention = 100.0 * len(src_terms & sum_terms) / max(1, len(src_terms))
        compression = len(summary.split()) / max(1, len(en_text.split()))
        retentions.append(retention)
        compressions.append(compression)
        if idx == 0:
            sample_summary = summary[:180]

    return FamilyBenchmarkRow(
        family="Encoder-Decoder (Flan-T5)",
        model_name=model_name,
        task_name="Policy Clause Summarization",
        parameters_millions=_count_params_millions(model),
        num_samples=len(clauses),
        primary_metric_name="Key-Term Retention (%)",
        primary_metric_value=round(sum(retentions) / len(retentions), 2),
        secondary_metric_name="Compression Ratio",
        secondary_metric_value=round(sum(compressions) / len(compressions), 3),
        mean_latency_ms=round(sum(latencies_ms) / len(latencies_ms), 2),
        sample_output=sample_summary,
    )


def format_benchmark_table(rows: list[FamilyBenchmarkRow]) -> str:
    """Format model-family comparison results as a clean Markdown table."""
    header = (
        f"| {'Architecture Family':<25} | {'Model':<30} | {'Params':>7} | "
        f"{'ClaimShield Task':<38} | {'Primary Score':<26} | "
        f"{'Secondary Metric':<26} | {'Latency':>9} |"
    )
    divider = (
        f"|{'-' * 27}|{'-' * 32}|{'-' * 9}|"
        f"{'-' * 40}|{'-' * 28}|{'-' * 28}|{'-' * 11}|"
    )
    lines = [header, divider]
    for r in rows:
        p_str = f"{r.primary_metric_name}: {r.primary_metric_value}"
        s_str = f"{r.secondary_metric_name}: {r.secondary_metric_value}"
        lines.append(
            f"| {r.family:<25} | {r.model_name:<30} | {r.parameters_millions:>6.1f}M | "
            f"{r.task_name:<38} | {p_str:<26} | {s_str:<26} | {r.mean_latency_ms:>6.1f} ms |"
        )
    return "\n".join(lines)


def run_benchmark(
    synthetic_fast: bool = False,
    output_json: str | Path | None = DEFAULT_BENCHMARK_JSON,
) -> list[FamilyBenchmarkRow]:
    """Run all three Transformer model families and optionally persist JSON metrics."""
    clauses = load_parallel_clauses()
    rows = [
        benchmark_encoder_only_bert(synthetic_fast=synthetic_fast),
        benchmark_decoder_only_gpt2(clauses, synthetic_fast=synthetic_fast),
        benchmark_encoder_decoder_flan_t5(clauses, synthetic_fast=synthetic_fast),
    ]
    if output_json is not None:
        out_path = Path(output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps([asdict(r) for r in rows], indent=2),
            encoding="utf-8",
        )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Benchmark Encoder-Only (BERT), Decoder-Only (GPT-2), and Encoder-Decoder (Flan-T5)."
    )
    parser.add_argument("--synthetic-fast", action="store_true")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args(argv)

    rows = run_benchmark(
        synthetic_fast=args.synthetic_fast,
        output_json=None if args.no_save else DEFAULT_BENCHMARK_JSON,
    )
    print(
        "=========================================================================================="
    )
    print("ClaimShield v0.2 (CO2) — Transformer Model-Family Benchmark")
    print(
        "=========================================================================================="
    )
    print(format_benchmark_table(rows))
    print("\nSample Outputs:")
    for r in rows:
        print(f"  - [{r.family}]: {r.sample_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
