"""Unit tests for ClaimShield's Multilingual Tokenizer & 1,000-Audit Cost Budget Lab."""

from __future__ import annotations

from evals.tokenizer_lab import (
    compare_tokenizers,
    estimate_daily_audit_budgets,
    format_budget_table,
    format_token_ratio_table,
    load_parallel_clauses,
)


def test_parallel_clauses_cover_english_hindi_telugu() -> None:
    clauses = load_parallel_clauses()
    assert len(clauses) >= 5
    for item in clauses:
        for lang in ("en", "hi", "te"):
            assert lang in item and len(item[lang].strip()) > 20


def test_bpe_wordpiece_sentencepiece_comparison_and_ratios() -> None:
    stats = compare_tokenizers()
    # 3 algorithms x 3 languages = 9 rows
    assert len(stats) == 9

    by_key = {(s.algorithm, s.lang_code): s for s in stats}
    algorithms = ["BPE (Byte-Level)", "WordPiece (##)", "SentencePiece (Unigram)"]
    for alg in algorithms:
        en_stat = by_key[(alg, "en")]
        hi_stat = by_key[(alg, "hi")]
        te_stat = by_key[(alg, "te")]

        assert en_stat.ratio_vs_english == 1.0
        assert en_stat.total_tokens > 0
        assert hi_stat.total_tokens > en_stat.total_tokens
        assert te_stat.total_tokens > en_stat.total_tokens
        # Indic UTF-8 byte footprint is larger than English ASCII
        assert hi_stat.total_utf8_bytes > en_stat.total_utf8_bytes
        assert te_stat.total_utf8_bytes > en_stat.total_utf8_bytes

    # SentencePiece Unigram should reduce Telugu token inflation compared to English-skewed BPE
    assert (
        by_key[("SentencePiece (Unigram)", "te")].ratio_vs_english
        < by_key[("BPE (Byte-Level)", "te")].ratio_vs_english
    )

    table_md = format_token_ratio_table(stats)
    assert "English" in table_md and "Hindi" in table_md and "Telugu" in table_md


def test_1000_daily_audits_budget_estimator() -> None:
    stats = compare_tokenizers()
    budgets = estimate_daily_audit_budgets(stats, daily_audits=1000)
    assert len(budgets) >= 5

    ollama_rows = [b for b in budgets if "Ollama" in b.tier_name]
    assert len(ollama_rows) == 1
    assert ollama_rows[0].daily_cost_usd == 0.0

    hosted_en = next(
        b for b in budgets if "English Only" in b.workload_label
    )
    hosted_te_bpe = next(
        b
        for b in budgets
        if "Telugu Regional Desk" in b.workload_label
        and "Gemini 2.5 Flash / GPT-4o-mini" in b.tier_name
    )
    assert hosted_en.daily_cost_usd > 0.0
    assert hosted_te_bpe.daily_cost_usd > hosted_en.daily_cost_usd

    budget_table = format_budget_table(budgets)
    assert "Daily (1,000)" in budget_table
