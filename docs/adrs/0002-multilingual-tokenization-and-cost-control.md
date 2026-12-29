# ADR 0002: Multilingual Tokenization Analysis & Cost Governance (EN / HI / TE)

- **Status**: Accepted (Release v0.1 / CO1)
- **Date**: 2026-12-28
- **Course**: `25CS2207E`

## Context
Indian policyholders and regional TPAs frequently inspect policy summaries and discharge notes in **English**, **Hindi (Devanagari)**, and **Telugu**. Standard English-centric subword tokenizers fragment agglutinative Dravidian scripts (like Telugu) and abugida matras into many subword/byte tokens, inflating both **API latency** and **per-audit token cost**.

## Decision
1. Establish `evals/tokenizer_lab.py` in CO1 to benchmark **BPE**, **WordPiece**, and **SentencePiece (Unigram)** across parallel English, Hindi, and Telugu insurance clauses.
2. Track **Token Fertility** (`tokens / word`) and **Cross-Lingual Token Multiplier** (relative to English = `1.00x`) before committing to model selection and context-window budgets for 1,000 daily audits.

## Consequences
- Makes the "Indic tokenization tax" quantitatively visible before RAG chunking in CO2.
- Guides hybrid routing: use compact English canonical clause retrieval where possible, or prefer SentencePiece/Unigram-backed multilingual models and local Ollama inference for high-volume regional-language explanations.
