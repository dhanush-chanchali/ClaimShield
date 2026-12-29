"""Real Attention Weight Extraction & Visualization on Insurance Clauses (Release v0.2 / CO2).

Extracts real multi-head self-attention weights from pretrained BERT (`bert-base-uncased`)
on a synthetic Indian health insurance policy clause, aggregates WordPiece subwords cleanly
into whole words, identifies which words link most strongly to "room rent" and "waiting period",
and saves an annotated heatmap PNG (`docs/assets/attention_heatmap_v02.png`).
"""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

os.environ.setdefault(
    "MPLCONFIGDIR", str(Path(tempfile.gettempdir()) / "claimshield_mpl")
)

import matplotlib

matplotlib.use("Agg")  # Headless-safe rendering for CLI & CI environments
import matplotlib.pyplot as plt
import numpy as np
import torch
from transformers import AutoModel, AutoTokenizer, BertConfig, BertModel

from services.model_service.attention import MultiHeadAttention, create_causal_mask

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PLOT_PATH = ROOT_DIR / "docs" / "assets" / "attention_heatmap_v02.png"
DEFAULT_JSON_PATH = ROOT_DIR / "docs" / "assets" / "attention_inspect_v02.json"

DEFAULT_CLAUSE = (
    "If room rent exceeds one percent of sum insured, proportionate deduction applies "
    "to surgeon fees, while diabetes carries a thirty-six month waiting period."
)

PUNCTUATION_TOKENS: frozenset[str] = frozenset({",", ".", ";", ":", "-", "(", ")"})


@dataclass(frozen=True)
class AttentionAnalysisResult:
    """Extracted word-level attention matrix and top phrase linkages."""

    model_name: str
    clause: str
    layer_index: int
    words: list[str]
    word_attention_matrix: list[list[float]]
    top_links_room_rent: list[tuple[str, float]]
    top_links_waiting_period: list[tuple[str, float]]
    plot_path: str | None = None


def merge_wordpiece_attention(
    tokens: list[str],
    attn_matrix: np.ndarray,
) -> tuple[list[str], np.ndarray]:
    """Merge BERT WordPiece `##` subwords into readable whole words and strip special tokens.

    Standard BertViz/Clark-et-al. aggregation:
    - Incoming attention to a multi-subword target word is summed over its constituent subwords.
    - Outgoing attention from a multi-subword source word is averaged across its subwords.
    """
    word_groups: list[tuple[str, list[int]]] = []
    for idx, tok in enumerate(tokens):
        if tok in {"[CLS]", "[SEP]", "[PAD]"}:
            continue
        if tok.startswith("##") and word_groups:
            prev_word, prev_indices = word_groups[-1]
            word_groups[-1] = (prev_word + tok.removeprefix("##"), [*prev_indices, idx])
        else:
            word_groups.append((tok, [idx]))

    words = [w for w, _ in word_groups]
    n_words = len(words)
    merged = np.zeros((n_words, n_words), dtype=np.float32)

    for i, (_, src_indices) in enumerate(word_groups):
        for j, (_, tgt_indices) in enumerate(word_groups):
            sub_block = attn_matrix[np.ix_(src_indices, tgt_indices)]
            # Sum across target subwords, average across source subwords
            merged[i, j] = float(sub_block.sum(axis=1).mean())

    # Re-normalize each row across remaining content tokens so rows sum to 1.0
    row_sums = merged.sum(axis=1, keepdims=True)
    merged = np.divide(
        merged,
        np.where(row_sums > 0, row_sums, 1.0),
    )
    return words, merged


def extract_top_phrase_links(
    words: list[str],
    matrix: np.ndarray,
    anchor_words: tuple[str, ...],
    top_k: int = 6,
) -> list[tuple[str, float]]:
    """Compute bidirectional attention affinity between an anchor phrase and every other word."""
    anchor_indices = [
        idx for idx, w in enumerate(words) if w.lower() in anchor_words
    ]
    if not anchor_indices:
        return []

    scores: dict[str, float] = {}
    for idx, word in enumerate(words):
        if idx in anchor_indices or word in PUNCTUATION_TOKENS:
            continue
        # Symmetric link strength: mean(anchor -> word) + mean(word -> anchor)
        outgoing = float(matrix[anchor_indices, idx].mean())
        incoming = float(matrix[idx, anchor_indices].mean())
        affinity = 0.5 * (outgoing + incoming)
        key = word.lower()
        scores[key] = max(scores.get(key, 0.0), affinity)

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    return [(w, round(val, 4)) for w, val in ranked[:top_k]]


def extract_bert_attention(
    clause: str = DEFAULT_CLAUSE,
    model_name: str = "google-bert/bert-base-uncased",
    layer_index: int = -4,
    synthetic_fast: bool = False,
) -> tuple[list[str], np.ndarray, int, str]:
    """Run forward pass and return word-level attention matrix averaged across heads."""
    if synthetic_fast:
        # Offline lightweight BERT architecture for fast unit tests
        words_raw = [w.strip(",.") for w in clause.split() if w.strip(",.")]
        vocab = {w.lower(): i + 5 for i, w in enumerate(dict.fromkeys(words_raw))}
        input_ids = torch.tensor(
            [[101] + [vocab[w.lower()] for w in words_raw] + [102]], dtype=torch.long
        )
        tokens = ["[CLS]"] + [w.lower() for w in words_raw] + ["[SEP]"]
        torch.manual_seed(42)
        cfg = BertConfig(
            vocab_size=max(200, len(vocab) + 10),
            hidden_size=64,
            num_hidden_layers=2,
            num_attention_heads=4,
            intermediate_size=128,
            attn_implementation="eager",
        )
        model = BertModel(cfg)
        model.eval()
        with torch.no_grad():
            outputs = model(input_ids=input_ids, output_attentions=True)
        resolved_layer = 1
        head_avg = outputs.attentions[resolved_layer][0].mean(dim=0).cpu().numpy()
        words, merged = merge_wordpiece_attention(tokens, head_avg)
        return words, merged, resolved_layer, "bert-synthetic-test"

    tokenizer = AutoTokenizer.from_pretrained(model_name)
    model = AutoModel.from_pretrained(
        model_name,
        attn_implementation="eager",
    )
    model.eval()

    encoded = tokenizer(clause, return_tensors="pt")
    tokens = tokenizer.convert_ids_to_tokens(encoded["input_ids"][0])

    with torch.no_grad():
        outputs = model(**encoded, output_attentions=True)

    num_layers = len(outputs.attentions)
    resolved_layer = layer_index if layer_index >= 0 else num_layers + layer_index
    # Shape: (num_heads, seq_len, seq_len) -> average across heads
    layer_attn = outputs.attentions[resolved_layer][0].mean(dim=0).cpu().numpy()
    words, merged = merge_wordpiece_attention(tokens, layer_attn)
    return words, merged, resolved_layer, model_name


def plot_attention_heatmap(
    result: AttentionAnalysisResult,
    output_path: str | Path = DEFAULT_PLOT_PATH,
) -> Path:
    """Save a publication-ready 2-panel attention heatmap + phrase linkage bar plot."""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    matrix = np.array(result.word_attention_matrix, dtype=np.float32)
    words = result.words

    fig, (ax_map, ax_bar) = plt.subplots(
        1,
        2,
        figsize=(15.5, 6.8),
        gridspec_kw={"width_ratios": [1.55, 1.0]},
    )

    im = ax_map.imshow(matrix, cmap="YlGnBu", aspect="auto", vmin=0.0)
    ax_map.set_xticks(range(len(words)))
    ax_map.set_yticks(range(len(words)))
    ax_map.set_xticklabels(words, rotation=55, ha="right", fontsize=8.5)
    ax_map.set_yticklabels(words, fontsize=8.5)
    ax_map.set_title(
        f"BERT Layer {result.layer_index + 1} Word-to-Word Attention\n({result.model_name})",
        fontsize=11,
        fontweight="bold",
        pad=10,
    )
    ax_map.set_xlabel("Key / Attended Token", fontsize=9.5)
    ax_map.set_ylabel("Query Token", fontsize=9.5)

    # Highlight "room"/"rent" and "waiting"/"period" rows on the heatmap
    highlight_colors = {
        "room": "#d62728",
        "rent": "#d62728",
        "waiting": "#1f77b4",
        "period": "#1f77b4",
    }
    for idx, w in enumerate(words):
        color = highlight_colors.get(w.lower())
        if color:
            ax_map.get_yticklabels()[idx].set_color(color)
            ax_map.get_yticklabels()[idx].set_fontweight("bold")
            ax_map.get_xticklabels()[idx].set_color(color)
            ax_map.get_xticklabels()[idx].set_fontweight("bold")

    cbar = fig.colorbar(im, ax=ax_map, fraction=0.042, pad=0.03)
    cbar.set_label("Normalized Attention Weight", fontsize=8.5)

    # Right panel: Top words linked to "room rent" vs "waiting period"
    rr_items = result.top_links_room_rent[:5]
    wp_items = result.top_links_waiting_period[:5]

    labels: list[str] = []
    values: list[float] = []
    colors: list[str] = []
    for word, score in reversed(wp_items):
        labels.append(f"[waiting period] → {word}")
        values.append(score)
        colors.append("#2b7bba")
    for word, score in reversed(rr_items):
        labels.append(f"[room rent] → {word}")
        values.append(score)
        colors.append("#d95f02")

    y_pos = np.arange(len(labels))
    bars = ax_bar.barh(y_pos, values, color=colors, edgecolor="#222222", linewidth=0.5)
    ax_bar.set_yticks(y_pos)
    ax_bar.set_yticklabels(labels, fontsize=9)
    ax_bar.set_xlabel("Mean Bidirectional Attention Affinity", fontsize=9.5)
    ax_bar.set_title(
        "Strongest Clause Links to\n'room rent' & 'waiting period'",
        fontsize=11,
        fontweight="bold",
        pad=10,
    )
    ax_bar.grid(axis="x", linestyle="--", alpha=0.4)
    for bar, val in zip(bars, values, strict=True):
        ax_bar.text(
            val + 0.002,
            bar.get_y() + bar.get_height() / 2,
            f"{val:.3f}",
            va="center",
            fontsize=8.5,
        )

    fig.tight_layout()
    fig.savefig(out, dpi=180)
    plt.close(fig)
    return out


def verify_custom_pytorch_mha() -> dict[str, object]:
    """Run a quick sanity check on our custom PyTorch MultiHeadAttention module."""
    torch.manual_seed(7)
    mha = MultiHeadAttention(d_model=64, num_heads=4)
    x = torch.randn(1, 10, 64)
    causal_mask = create_causal_mask(10)
    out, weights = mha(x, mask=causal_mask)
    upper_tri_max = float(torch.triu(weights[0, 0], diagonal=1).abs().max().item())
    return {
        "output_shape": list(out.shape),
        "weights_shape": list(weights.shape),
        "max_future_leakage_under_causal_mask": upper_tri_max,
    }


def run_attention_inspection(
    clause: str = DEFAULT_CLAUSE,
    model_name: str = "google-bert/bert-base-uncased",
    layer_index: int = -4,
    plot_path: str | Path = DEFAULT_PLOT_PATH,
    json_path: str | Path | None = DEFAULT_JSON_PATH,
    synthetic_fast: bool = False,
) -> AttentionAnalysisResult:
    """Extract attention weights, compute top phrase links, plot heatmap, and save summary."""
    words, merged, resolved_layer, resolved_name = extract_bert_attention(
        clause=clause,
        model_name=model_name,
        layer_index=layer_index,
        synthetic_fast=synthetic_fast,
    )
    top_rr = extract_top_phrase_links(words, merged, ("room", "rent"), top_k=6)
    top_wp = extract_top_phrase_links(words, merged, ("waiting", "period"), top_k=6)

    result = AttentionAnalysisResult(
        model_name=resolved_name,
        clause=clause,
        layer_index=resolved_layer,
        words=words,
        word_attention_matrix=[[round(float(v), 5) for v in row] for row in merged],
        top_links_room_rent=top_rr,
        top_links_waiting_period=top_wp,
        plot_path=str(plot_path),
    )
    plot_attention_heatmap(result, output_path=plot_path)

    if json_path is not None:
        out_json = Path(json_path)
        out_json.parent.mkdir(parents=True, exist_ok=True)
        out_json.write_text(
            json.dumps(
                {
                    "model_name": result.model_name,
                    "layer_index": result.layer_index,
                    "clause": result.clause,
                    "words": result.words,
                    "top_links_room_rent": result.top_links_room_rent,
                    "top_links_waiting_period": result.top_links_waiting_period,
                    "plot_path": result.plot_path,
                    "custom_pytorch_mha_check": verify_custom_pytorch_mha(),
                },
                indent=2,
            ),
            encoding="utf-8",
        )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect and plot real BERT attention weights on an insurance clause."
    )
    parser.add_argument("--model", default="google-bert/bert-base-uncased")
    parser.add_argument("--layer", type=int, default=-4)
    parser.add_argument("--output-plot", default=str(DEFAULT_PLOT_PATH))
    parser.add_argument("--synthetic-fast", action="store_true")
    args = parser.parse_args(argv)

    res = run_attention_inspection(
        model_name=args.model,
        layer_index=args.layer,
        plot_path=args.output_plot,
        synthetic_fast=args.synthetic_fast,
    )
    print(f"Attention Inspection Complete ({res.model_name}, Layer {res.layer_index + 1})")
    print(f"Clause: {res.clause}")
    print(f"Top words linked to 'room rent':      {res.top_links_room_rent}")
    print(f"Top words linked to 'waiting period': {res.top_links_waiting_period}")
    print(f"Saved attention heatmap plot -> {res.plot_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
