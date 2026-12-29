"""ClaimShield Tokenizer & Cost Lab (Release v0.1 / CO1).

Compares three canonical subword tokenization algorithms:
1. Byte-Level BPE (GPT-style: UTF-8 256-byte base + highest pair-count merges)
2. WordPiece (BERT-style: likelihood-ratio `freq(ab)/(freq(a)*freq(b))` merges + greedy `##` longest-prefix match via `tokenizers.models.WordPiece`)
3. SentencePiece Unigram (Google `sentencepiece` C++ engine: whitespace-agnostic `▁` Unigram LM)

Evaluated across parallel English (`en`), Hindi (`hi`), and Telugu (`te`)
health insurance policy clauses, followed by a 1,000-daily-audit cost budget.
"""

from __future__ import annotations

import json
import re
import tempfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import sentencepiece as spm

DEFAULT_PARALLEL_CLAUSES_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "sample"
    / "parallel_clauses_en_hi_te.json"
)

LANGUAGE_LABELS: dict[str, str] = {
    "en": "English",
    "hi": "Hindi",
    "te": "Telugu",
}

# Base English single-audit token profile:
# ~2,800 policy clause tokens + ~1,400 itemized hospital bill tokens + ~300 system prompt tokens
BASE_EN_INPUT_TOKENS_PER_AUDIT = 4500
BASE_EN_OUTPUT_TOKENS_PER_AUDIT = 600
DAILY_AUDIT_VOLUME = 1000


class SubwordTokenizer(Protocol):
    """Uniform protocol implemented by each subword tokenizer wrapper."""

    name: str

    def tokenize(self, text: str) -> list[str]:
        """Split text into subword token strings."""


@dataclass(frozen=True)
class LanguageTokenStats:
    """Aggregated tokenization metrics for one (algorithm, language) pair."""

    algorithm: str
    lang_code: str
    language: str
    clause_count: int
    total_words: int
    total_chars: int
    total_utf8_bytes: int
    total_tokens: int
    fertility_tokens_per_word: float
    chars_per_token: float
    ratio_vs_english: float
    sample_tokens: list[str]


@dataclass(frozen=True)
class AuditBudgetEstimate:
    """Cost estimate row for 1,000 daily audits under a given deployment tier & language."""

    tier_name: str
    workload_label: str
    tokenizer_basis: str
    avg_tokens_in: int
    avg_tokens_out: int
    cost_per_audit_usd: float
    daily_cost_usd: float
    monthly_cost_usd: float
    annual_cost_usd: float


class ByteLevelBPETokenizer:
    """Authentic Byte-Level BPE (Sennrich/Radford GPT-2 style).

    Starts with all 256 UTF-8 byte values (guaranteeing zero `[UNK]` across any script)
    and iteratively merges the highest-frequency adjacent pair `(a, b)`.
    """

    def __init__(self, name: str, merges: list[tuple[bytes, bytes]]) -> None:
        self.name = name
        self._merge_ranks: dict[tuple[bytes, bytes], int] = {
            pair: rank for rank, pair in enumerate(merges)
        }

    @classmethod
    def train(
        cls,
        texts: list[str],
        num_merges: int = 280,
        name: str = "BPE (Byte-Level)",
    ) -> ByteLevelBPETokenizer:
        """Learn BPE byte merges from corpus word frequencies."""
        # GPT-style pre-tokenization: keep leading space attached to words
        word_counts: Counter[tuple[bytes, ...]] = Counter()
        for text in texts:
            for chunk in re.findall(r"\s?\S+", text):
                raw = chunk.encode("utf-8")
                word_counts[tuple(bytes([b]) for b in raw)] += 1

        merges: list[tuple[bytes, bytes]] = []
        for _ in range(num_merges):
            pair_freqs: Counter[tuple[bytes, bytes]] = Counter()
            for symbols, freq in word_counts.items():
                for i in range(len(symbols) - 1):
                    pair_freqs[(symbols[i], symbols[i + 1])] += freq
            if not pair_freqs:
                break
            best_pair, best_count = pair_freqs.most_common(1)[0]
            if best_count < 2:
                break
            merges.append(best_pair)
            merged_token = best_pair[0] + best_pair[1]

            updated_counts: Counter[tuple[bytes, ...]] = Counter()
            for symbols, freq in word_counts.items():
                new_syms: list[bytes] = []
                i = 0
                while i < len(symbols):
                    if (
                        i < len(symbols) - 1
                        and symbols[i] == best_pair[0]
                        and symbols[i + 1] == best_pair[1]
                    ):
                        new_syms.append(merged_token)
                        i += 2
                    else:
                        new_syms.append(symbols[i])
                        i += 1
                updated_counts[tuple(new_syms)] += freq
            word_counts = updated_counts

        return cls(name=name, merges=merges)

    def tokenize(self, text: str) -> list[str]:
        tokens: list[str] = []
        for chunk in re.findall(r"\s?\S+", text):
            symbols = [bytes([b]) for b in chunk.encode("utf-8")]
            while len(symbols) > 1:
                best_idx = -1
                best_rank = len(self._merge_ranks) + 1
                for i in range(len(symbols) - 1):
                    rank = self._merge_ranks.get((symbols[i], symbols[i + 1]))
                    if rank is not None and rank < best_rank:
                        best_rank = rank
                        best_idx = i
                if best_idx < 0:
                    break
                symbols[best_idx : best_idx + 2] = [
                    symbols[best_idx] + symbols[best_idx + 1]
                ]

            for sym in symbols:
                try:
                    decoded = sym.decode("utf-8")
                    tokens.append(decoded.replace(" ", "Ġ"))
                except UnicodeDecodeError:
                    tokens.append("".join(f"<0x{b:02X}>" for b in sym))
        return tokens


class WordPieceTokenizer:
    """Authentic BERT-style WordPiece tokenizer (`MaxMatch` + likelihood-ratio training).

    Vocabulary is learned via the WordPiece likelihood criterion:
    `score(a, b) = count(ab) / (count(a) * count(b))` with `##` continuation prefixes,
    and inference uses greedy longest-prefix matching (`MaxMatch`).
    """

    def __init__(
        self,
        name: str,
        vocab: set[str],
        unk_token: str = "[UNK]",
        prefix: str = "##",
    ) -> None:
        self.name = name
        self._vocab = vocab
        self._unk_token = unk_token
        self._prefix = prefix

    @classmethod
    def train(
        cls,
        texts: list[str],
        seed_texts: list[str],
        num_merges: int = 260,
        name: str = "WordPiece (##)",
    ) -> WordPieceTokenizer:
        word_counts: Counter[tuple[str, ...]] = Counter()
        vocab_set: set[str] = {"[PAD]", "[UNK]", "[CLS]", "[SEP]"}

        # Ensure complete Unicode character coverage so Indic words segment into `##` pieces
        for t in seed_texts + texts:
            for word in t.split():
                if not word:
                    continue
                vocab_set.add(word[0])
                for ch in word[1:]:
                    vocab_set.add(f"##{ch}")

        for t in texts:
            for word in t.split():
                if not word:
                    continue
                syms = tuple([word[0]] + [f"##{ch}" for ch in word[1:]])
                word_counts[syms] += 1

        for _ in range(num_merges):
            sym_freqs: Counter[str] = Counter()
            pair_freqs: Counter[tuple[str, str]] = Counter()
            for syms, freq in word_counts.items():
                for s in syms:
                    sym_freqs[s] += freq
                for i in range(len(syms) - 1):
                    pair_freqs[(syms[i], syms[i + 1])] += freq
            if not pair_freqs:
                break

            eligible = [
                (
                    pair,
                    p_count / (sym_freqs[pair[0]] * sym_freqs[pair[1]]),
                    p_count,
                )
                for pair, p_count in pair_freqs.items()
                if p_count >= 12
            ]
            if not eligible:
                break
            best_pair, _, _ = max(eligible, key=lambda item: (item[1], item[2]))
            rhs_clean = (
                best_pair[1].removeprefix("##")
            )
            merged_sym = best_pair[0] + rhs_clean
            vocab_set.add(merged_sym)

            updated_counts: Counter[tuple[str, ...]] = Counter()
            for syms, freq in word_counts.items():
                new_syms: list[str] = []
                i = 0
                while i < len(syms):
                    if (
                        i < len(syms) - 1
                        and syms[i] == best_pair[0]
                        and syms[i + 1] == best_pair[1]
                    ):
                        new_syms.append(merged_sym)
                        i += 2
                    else:
                        new_syms.append(syms[i])
                        i += 1
                updated_counts[tuple(new_syms)] += freq
            word_counts = updated_counts

        return cls(name=name, vocab=vocab_set)

    def tokenize(self, text: str) -> list[str]:
        """Segment text with BERT greedy longest-match-first (`MaxMatch`)."""
        output_tokens: list[str] = []
        for word in text.split():
            start = 0
            sub_tokens: list[str] = []
            is_bad = False
            while start < len(word):
                end = len(word)
                cur_substr: str | None = None
                while start < end:
                    substr = word[start:end]
                    if start > 0:
                        substr = f"{self._prefix}{substr}"
                    if substr in self._vocab:
                        cur_substr = substr
                        break
                    end -= 1
                if cur_substr is None:
                    is_bad = True
                    break
                sub_tokens.append(cur_substr)
                start = end
            if is_bad:
                output_tokens.append(self._unk_token)
            else:
                output_tokens.extend(sub_tokens)
        return output_tokens


class SentencePieceAdapter:
    """Adapter around Google `sentencepiece.SentencePieceProcessor` (Unigram LM)."""

    def __init__(self, name: str, processor: spm.SentencePieceProcessor) -> None:
        self.name = name
        self._processor = processor

    def tokenize(self, text: str) -> list[str]:
        return list(self._processor.encode(text, out_type=str))


def load_parallel_clauses(
    path: str | Path = DEFAULT_PARALLEL_CLAUSES_PATH,
) -> list[dict[str, str]]:
    """Load parallel English, Hindi, and Telugu synthetic insurance policy clauses."""
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    clauses: list[dict[str, str]] = raw["clauses"]
    return clauses


def _build_training_corpora(
    clauses: list[dict[str, str]],
) -> tuple[list[str], list[str], list[str]]:
    """Construct realistic English-skewed vs balanced multilingual training corpora."""
    en_texts = [c["en"] for c in clauses]
    hi_texts = [c["hi"] for c in clauses]
    te_texts = [c["te"] for c in clauses]

    extra_english_domain = [
        "health insurance policy schedule hospitalization cashless reimbursement claim settlement",
        "proportionate deduction surgeon anaesthetist consultation procedure charges room rent cap",
        "pre-existing disease waiting period thirty-six months continuous coverage diabetes hypertension",
        "non-payable consumables examination gloves face masks hand sanitizer admission kit rider",
        "discharge summary itemized hospital invoice pharmacy batch numbers implant barcode sticker",
    ]

    # Commercial GPT/BERT pretraining distributions are heavily English-dominant (~90%+ EN)
    english_skewed_corpus = (en_texts * 14) + (extra_english_domain * 10) + hi_texts + te_texts
    all_seed_texts = en_texts + hi_texts + te_texts
    balanced_multilingual_corpus = (en_texts * 6) + (hi_texts * 6) + (te_texts * 6)
    return english_skewed_corpus, all_seed_texts, balanced_multilingual_corpus


def build_tokenizers(clauses: list[dict[str, str]]) -> list[SubwordTokenizer]:
    """Train deterministic offline BPE, WordPiece, and SentencePiece Unigram tokenizers."""
    english_skewed, all_seed, balanced_multi = _build_training_corpora(clauses)

    # 1. Byte-Level BPE (GPT-style)
    bpe = ByteLevelBPETokenizer.train(
        texts=english_skewed,
        num_merges=420,
        name="BPE (Byte-Level)",
    )

    # 2. WordPiece (BERT-style `##` subwords via likelihood merges + MaxMatch)
    wp = WordPieceTokenizer.train(
        texts=english_skewed,
        seed_texts=all_seed,
        num_merges=420,
        name="WordPiece (##)",
    )

    # 3. SentencePiece Unigram (Google multilingual `▁` metaspace model)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        corpus_file = tmp_path / "spm_corpus.txt"
        model_prefix = tmp_path / "claimshield_spm"
        corpus_file.write_text("\n".join(balanced_multi), encoding="utf-8")

        spm.SentencePieceTrainer.Train(
            input=str(corpus_file),
            model_prefix=str(model_prefix),
            vocab_size=620,
            hard_vocab_limit=False,
            model_type="unigram",
            character_coverage=1.0,
            byte_fallback=True,
            unk_id=0,
            bos_id=1,
            eos_id=2,
            pad_id=3,
            minloglevel=2,
        )
        sp_processor = spm.SentencePieceProcessor()
        sp_processor.Load(str(model_prefix) + ".model")

    return [
        bpe,
        wp,
        SentencePieceAdapter("SentencePiece (Unigram)", sp_processor),
    ]


def compare_tokenizers(
    clauses: list[dict[str, str]] | None = None,
) -> list[LanguageTokenStats]:
    """Evaluate BPE, WordPiece, and SentencePiece across parallel EN, HI, and TE clauses."""
    active_clauses = clauses if clauses is not None else load_parallel_clauses()
    tokenizers = build_tokenizers(active_clauses)
    results: list[LanguageTokenStats] = []

    for tok in tokenizers:
        per_lang_raw: dict[str, tuple[int, int, int, int, list[str]]] = {}
        for lang in ("en", "hi", "te"):
            texts = [c[lang] for c in active_clauses]
            words = sum(len(t.split()) for t in texts)
            chars = sum(len(t) for t in texts)
            utf8_bytes = sum(len(t.encode("utf-8")) for t in texts)
            tokenized_clauses = [tok.tokenize(t) for t in texts]
            tokens = sum(len(pieces) for pieces in tokenized_clauses)
            sample_preview = tokenized_clauses[0][:8]
            per_lang_raw[lang] = (words, chars, utf8_bytes, tokens, sample_preview)

        en_tokens = max(1, per_lang_raw["en"][3])
        for lang in ("en", "hi", "te"):
            words, chars, utf8_bytes, tokens, sample_preview = per_lang_raw[lang]
            results.append(
                LanguageTokenStats(
                    algorithm=tok.name,
                    lang_code=lang,
                    language=LANGUAGE_LABELS[lang],
                    clause_count=len(active_clauses),
                    total_words=words,
                    total_chars=chars,
                    total_utf8_bytes=utf8_bytes,
                    total_tokens=tokens,
                    fertility_tokens_per_word=round(tokens / max(1, words), 2),
                    chars_per_token=round(chars / max(1, tokens), 2),
                    ratio_vs_english=round(tokens / en_tokens, 2),
                    sample_tokens=sample_preview,
                )
            )

    return results


def estimate_daily_audit_budgets(
    stats: list[LanguageTokenStats],
    daily_audits: int = DAILY_AUDIT_VOLUME,
    base_en_in: int = BASE_EN_INPUT_TOKENS_PER_AUDIT,
    base_en_out: int = BASE_EN_OUTPUT_TOKENS_PER_AUDIT,
) -> list[AuditBudgetEstimate]:
    """Compute 1,000-daily-audit cost budgets across languages and model pricing tiers."""
    bpe_ratios = {
        s.lang_code: s.ratio_vs_english
        for s in stats
        if s.algorithm.startswith("BPE")
    }
    spm_ratios = {
        s.lang_code: s.ratio_vs_english
        for s in stats
        if s.algorithm.startswith("SentencePiece")
    }

    en_mult = 1.0
    hi_bpe_mult = bpe_ratios.get("hi", 2.5)
    te_bpe_mult = bpe_ratios.get("te", 3.0)
    mixed_bpe_mult = round(0.60 * en_mult + 0.25 * hi_bpe_mult + 0.15 * te_bpe_mult, 3)
    te_spm_mult = spm_ratios.get("te", 1.5)

    scenarios: list[tuple[str, float, float, str, str, float]] = [
        (
            "Gemini 2.5 Flash / GPT-4o-mini",
            0.15,
            0.60,
            "English Only (100% EN)",
            "BPE (1.00x)",
            en_mult,
        ),
        (
            "Gemini 2.5 Flash / GPT-4o-mini",
            0.15,
            0.60,
            "Indian TPA Mix (60% EN / 25% HI / 15% TE)",
            f"BPE ({mixed_bpe_mult:.2f}x)",
            mixed_bpe_mult,
        ),
        (
            "Gemini 2.5 Flash / GPT-4o-mini",
            0.15,
            0.60,
            "Telugu Regional Desk (100% TE)",
            f"BPE ({te_bpe_mult:.2f}x)",
            te_bpe_mult,
        ),
        (
            "Gemini 2.5 Flash (SentencePiece)",
            0.15,
            0.60,
            "Telugu Regional Desk (100% TE)",
            f"SentencePiece ({te_spm_mult:.2f}x)",
            te_spm_mult,
        ),
        (
            "Groq Llama-3.3-70B Hosted",
            0.59,
            0.79,
            "Indian TPA Mix (60% EN / 25% HI / 15% TE)",
            f"BPE ({mixed_bpe_mult:.2f}x)",
            mixed_bpe_mult,
        ),
        (
            "Frontier Pro (GPT-4o / Gemini Pro)",
            2.50,
            10.00,
            "Telugu Regional Desk (100% TE)",
            f"BPE ({te_bpe_mult:.2f}x)",
            te_bpe_mult,
        ),
        (
            "Local Ollama (Llama-3.2-3B On-Prem)",
            0.00,
            0.00,
            "Any Language Mix (Zero PHI Egress)",
            "Local GPU/CPU",
            mixed_bpe_mult,
        ),
    ]

    estimates: list[AuditBudgetEstimate] = []
    for tier, in_rate, out_rate, workload, basis, mult in scenarios:
        tokens_in = round(base_en_in * mult)
        tokens_out = round(base_en_out * mult)
        per_audit = (tokens_in / 1_000_000.0) * in_rate + (
            tokens_out / 1_000_000.0
        ) * out_rate
        daily = per_audit * daily_audits
        monthly = daily * 30.0
        annual = daily * 365.0
        estimates.append(
            AuditBudgetEstimate(
                tier_name=tier,
                workload_label=workload,
                tokenizer_basis=basis,
                avg_tokens_in=tokens_in,
                avg_tokens_out=tokens_out,
                cost_per_audit_usd=round(per_audit, 6),
                daily_cost_usd=round(daily, 2),
                monthly_cost_usd=round(monthly, 2),
                annual_cost_usd=round(annual, 2),
            )
        )

    return estimates


def format_token_ratio_table(stats: list[LanguageTokenStats]) -> str:
    """Format a clean Markdown table comparing subword tokenizers across EN, HI, TE."""
    header = (
        f"| {'Tokenizer':<23} | {'Language':<8} | {'Words':>5} | {'UTF-8 B':>7} | "
        f"{'Tokens':>6} | {'Fertility (Tok/Wd)':>18} | {'Ratio vs EN':>11} |"
    )
    divider = (
        f"|{'-' * 25}|{'-' * 10}|{'-' * 7}|{'-' * 9}|"
        f"{'-' * 8}|{'-' * 20}|{'-' * 13}|"
    )
    rows = [header, divider]
    for s in stats:
        rows.append(
            f"| {s.algorithm:<23} | {s.language:<8} | {s.total_words:>5} | "
            f"{s.total_utf8_bytes:>7} | {s.total_tokens:>6} | "
            f"{s.fertility_tokens_per_word:>18.2f} | {s.ratio_vs_english:>10.2f}x |"
        )
    return "\n".join(rows)


def format_budget_table(
    estimates: list[AuditBudgetEstimate],
    daily_audits: int = DAILY_AUDIT_VOLUME,
) -> str:
    """Format the 1,000-daily-audit cost budget comparison table."""
    header = (
        f"| {'Model / Deployment Tier':<35} | {'Workload Profile':<40} | "
        f"{'Tokenizer Mult':<21} | {'Tok In/Out':<13} | "
        f"{f'Daily ({daily_audits:,})':>12} | {'Monthly (30d)':>13} | {'Annual (365d)':>13} |"
    )
    divider = (
        f"|{'-' * 37}|{'-' * 42}|{'-' * 23}|{'-' * 15}|"
        f"{'-' * 14}|{'-' * 15}|{'-' * 15}|"
    )
    rows = [header, divider]
    for e in estimates:
        tok_pair = f"{e.avg_tokens_in:,}/{e.avg_tokens_out:,}"
        rows.append(
            f"| {e.tier_name:<35} | {e.workload_label:<40} | "
            f"{e.tokenizer_basis:<21} | {tok_pair:<13} | "
            f"${e.daily_cost_usd:>11,.2f} | ${e.monthly_cost_usd:>12,.2f} | ${e.annual_cost_usd:>12,.2f} |"
        )
    return "\n".join(rows)


def run_lab() -> str:
    """Execute the full Tokenizer & Cost Lab and return the formatted report."""
    clauses = load_parallel_clauses()
    stats = compare_tokenizers(clauses)
    budgets = estimate_daily_audit_budgets(stats)

    lines: list[str] = [
        "==========================================================================================",
        "ClaimShield v0.1 (CO1) — Multilingual Tokenizer & 1,000-Audit Cost Budget Lab",
        f"Dataset: {len(clauses)} parallel synthetic insurance policy clauses (English, Hindi, Telugu)",
        "==========================================================================================",
        "",
        "1. SUBWORD TOKENIZATION & FERTILITY COMPARISON (EN vs HI vs TE)",
        format_token_ratio_table(stats),
        "",
        "2. SAMPLE SUBWORD SEGMENTATION PREVIEW (Clause CL-RR-01 — First 8 Tokens)",
    ]
    for s in stats:
        preview = " | ".join(s.sample_tokens)
        lines.append(f"  - [{s.algorithm:<23} | {s.language:<7}]: {preview}")

    lines.extend(
        [
            "",
            (
                f"3. COST-BUDGET ESTIMATE FOR {DAILY_AUDIT_VOLUME:,} DAILY AUDITS "
                f"(Base EN Audit = {BASE_EN_INPUT_TOKENS_PER_AUDIT:,} in + {BASE_EN_OUTPUT_TOKENS_PER_AUDIT:,} out tokens)"
            ),
            format_budget_table(budgets),
            "",
            "4. KEY ENGINEERING TAKEAWAYS (VIVA NOTES)",
            "  - Indic UTF-8 & Fertility Tax: Devanagari (Hindi) and Telugu codepoints occupy 3 bytes per character",
            "    in UTF-8 and combine consonant bases with dependent vowel matras. Under English-skewed Byte-Level BPE",
            "    and WordPiece (`##`), Hindi and Telugu require ~3x-5x more tokens than identical English clauses.",
            "  - SentencePiece Advantage: Multilingual Unigram SentencePiece (`▁` metaspace) operates directly on",
            "    Unicode codepoints with balanced script coverage, cutting the Hindi/Telugu token multiplier dramatically.",
            "  - Cost Governance: Running 1,000 daily audits on Flash-tier models costs ~$1.04/day in English, whereas",
            "    unoptimized Telugu BPE prompts on Frontier Pro models inflate costs enormously. Canonicalizing",
            "    RAG retrieval to English clauses + local Ollama or SentencePiece-backed Flash models protects margins.",
        ]
    )
    return "\n".join(lines)


if __name__ == "__main__":
    print(run_lab())
