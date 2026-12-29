# Dataset Card — ClaimShield Synthetic Audit Instructions & DPO Preference Pairs (`v0.5 / CO5`)

## Dataset Summary

This repository contains **100% synthetic, zero-PHI** fine-tuning, preference alignment, and routing datasets designed for **ClaimShield — AI Health Insurance Policy & Hospital Bill Auditor** (Course `25CS2207E`):

1. **`training/data/bill_audit_instructions.jsonl`** (`120` records): Supervised Fine-Tuning (SFT) instruction-input-output triples mapping Indian hospital bill items + synthetic policy snippets to strict JSON verdicts (`category`, `payability`, `decision`, `disallowed_inr`, `clause_ref`, `citation`, `verdict`).
2. **`training/data/shared_test_set.jsonl`** (`25` records): Fixed, frozen shared evaluation set (`split == "test"`) used identically across **Prompting vs. RAG vs. LoRA Fine-Tuned Model vs. Learned Router** benchmarks.
3. **`training/data/dpo_pairs.jsonl`** (`40` records): Direct Preference Optimization (DPO) preference pairs (`prompt`, `chosen`, `rejected`) contrasting cautious, `[Policy: p.X, §Y]`-cited, tool-consistent audit verdicts against overconfident, ungrounded, or hallucinated outputs.

---

## Sources & Synthetic Provenance

- **Generation Method**: Programmatically synthesized via [`training/build_datasets.py`](build_datasets.py) from ClaimShield's synthetic policy wording framework (`StarShield Gold` & `ArogyaCare Silver`) aligned with publicly documented **IRDAI Guidelines on Standardization in Health Insurance** (room-rent proportionate deduction exemptions, List-I non-payable consumables, 30-day/24-month/36-month waiting periods, portability credits, mandatory claim documentation).
- **Privacy Guarantee**: Contains **zero real patient Protected Health Information (PHI)**, zero real insurer claim records, and zero scraped hospital invoices. Automated scan via `services.rag_service.pii_masker.PIIMasker` confirmed **`0` PII entities detected** across all `160` SFT + DPO records.

---

## Exact Data Splits & Leakage Verification

| Dataset File | Train | Validation | Shared Test (Fixed) | Total | Train∩Test Overlap | Val∩Test Overlap |
|--------------|------:|-----------:|--------------------:|------:|-------------------:|-----------------:|
| `bill_audit_instructions.jsonl` | **80** | **15** | **25** | **120** | **0** | **0** |
| `shared_test_set.jsonl` | — | — | **25** | **25** | — | — |
| `dpo_pairs.jsonl` | **32** | **8** | — | **40** | — | — |

### Category & Decision Balance (`bill_audit_instructions.jsonl`, N = 120)

| Audit Category | Count | Share |
|----------------|------:|------:|
| `irdai_non_payable_consumables` | 26 | 21.7% |
| `room_rent_proportionate_deduction` | 21 | 17.5% |
| `waiting_period` | 19 | 15.8% |
| `duplicate_charges` | 17 | 14.2% |
| `missing_docs` | 16 | 13.3% |
| `unsupported_clause_refusal` | 11 | 9.2% |
| `multi_clause_dispute_appeal` | 10 | 8.3% |

| Expected Decision | Count | Share |
|-------------------|------:|------:|
| `APPROVE` | 42 | 35.0% |
| `PARTIAL_DEDUCTION` | 29 | 24.2% |
| `REJECT_WAITING_PERIOD` | 13 | 10.8% |
| `REQUEST_DOCS` | 13 | 10.8% |
| `FLAG_DUPLICATE` | 12 | 10.0% |
| `REFUSE_UNSUPPORTED` | 11 | 9.2% |

| Routing Tier Label | Count | Share |
|--------------------|------:|------:|
| `rag_pipeline` (standard policy lookup & refusal) | 67 | 55.8% |
| `frontier_hosted` (multi-clause disputes & EN/TE/HI appeals) | 27 | 22.5% |
| `local_small_ft` (simple bill tagging / privacy mode) | 26 | 21.7% |

---

## Bias Checks & Quality Audits

1. **Approval vs. Adverse-Action Balance**: Neither overly permissive nor overly adversarial — `35.0%` of cases are `APPROVE` (explicitly covering patient-favorable IRDAI protections like ICU actuals, Day-1 RTA accident exemption, active Consumables Rider, titanium surgical implants, serial dengue platelet counts, and portability continuity credits), while `65.0%` flag deductions, duplicates, missing docs, waiting periods, or unsupported refusals.
2. **Anti-Over-Refusal Check**: `unsupported_clause_refusal` makes up `9.2%` of SFT and `25.0%` of DPO pairs so models learn strict abstention on absent clauses without collapsing into false refusals on covered claims.
3. **Zero PII & Zero Split Leakage**: Verified automatically by `run_quality_and_bias_checks()` in [`training/build_datasets.py`](build_datasets.py) (`pii_entities_detected == 0`, `train_test_overlap == 0`, `val_test_overlap == 0`).

---

## Limitations & Out-of-Scope Uses

- **Synthetic Scope**: Clause numbering (`CL-3.1`..`CL-6.4`) and rupee amounts are synthetic academic constructs for `25CS2207E` and do not represent any live insurance underwriter's legally binding policy contract.
- **Scale**: `120` SFT and `40` DPO records are sized for parameter-efficient LoRA/QLoRA/DPO academic fine-tuning and routing experiments; production TPA deployment requires domain-vetted insurer wordings and thousands of anonymized audited claims.
- **Arithmetic Policy**: Fine-tuned models must **not** be trusted for mental rupee math in production — all arithmetic remains delegated to allow-listed Python tools (`services/model_service/tools.py`).
- **Out-of-Scope**: Not intended for clinical diagnosis, legal advice, or automated claim denial without human TPA review.
