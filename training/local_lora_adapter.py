"""Real PyTorch LoRA Fine-Tuned Audit Adapter for ClaimShield (Release v0.5 / CO5).

Injects genuine Low-Rank Adaptation (`LoRALinear`: frozen `W_0` + trainable `B @ A * (alpha/r)`)
into the top attention layers of `google-bert/bert-base-uncased`, trains strictly on the
`train` split of `training/data/bill_audit_instructions.jsonl` (80 examples, validated on 15 val),
and saves ONLY the compact LoRA + classification head weights (~0.1% of base parameters).
"""

from __future__ import annotations

import argparse
import json
import math
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import torch
from torch import Tensor, nn
from transformers import AutoModel, AutoTokenizer, BertConfig, BertModel

ROOT_DIR = Path(__file__).resolve().parent.parent
SFT_DATA_PATH = ROOT_DIR / "training" / "data" / "bill_audit_instructions.jsonl"
DEFAULT_LORA_WEIGHTS = ROOT_DIR / "training" / "artifacts" / "local_lora_bert_v05.pt"
DEFAULT_LORA_METRICS = ROOT_DIR / "training" / "artifacts" / "local_lora_metrics_v05.json"

DECISION_LABELS: tuple[str, ...] = (
    "APPROVE",
    "PARTIAL_DEDUCTION",
    "FLAG_DUPLICATE",
    "REQUEST_DOCS",
    "REJECT_WAITING_PERIOD",
    "REFUSE_UNSUPPORTED",
)
LABEL_TO_ID: dict[str, int] = {lbl: idx for idx, lbl in enumerate(DECISION_LABELS)}
ID_TO_LABEL: dict[int, str] = {idx: lbl for idx, lbl in enumerate(DECISION_LABELS)}


class LoRALinear(nn.Module):
    """Textbook Low-Rank Adaptation (Hu et al., 2021) wrapping a frozen `nn.Linear`."""

    def __init__(
        self,
        base_layer: nn.Linear,
        rank: int = 8,
        alpha: float = 16.0,
        dropout_p: float = 0.05,
    ) -> None:
        super().__init__()
        self.base_layer = base_layer
        for param in self.base_layer.parameters():
            param.requires_grad = False

        self.rank = rank
        self.scaling = alpha / rank
        self.lora_a = nn.Parameter(torch.empty(rank, base_layer.in_features))
        self.lora_b = nn.Parameter(torch.zeros(base_layer.out_features, rank))
        self.dropout = nn.Dropout(p=dropout_p)
        nn.init.kaiming_uniform_(self.lora_a, a=math.sqrt(5))

    def forward(self, x: Tensor) -> Tensor:
        base_out = self.base_layer(x)
        lora_delta = (self.dropout(x) @ self.lora_a.T) @ self.lora_b.T
        return base_out + self.scaling * lora_delta


class LoRAAuditClassifier(nn.Module):
    """Pretrained BERT backbone with frozen base weights + trainable LoRA attention adapters."""

    def __init__(
        self,
        encoder: nn.Module,
        hidden_size: int,
        num_labels: int = len(DECISION_LABELS),
        rank: int = 8,
        alpha: float = 16.0,
        adapt_last_n_layers: int = 4,
    ) -> None:
        super().__init__()
        self.encoder = encoder
        # Freeze all base encoder weights first
        for param in self.encoder.parameters():
            param.requires_grad = False

        # Inject LoRA adapters into query & value projections of the top N encoder layers
        layers = self.encoder.encoder.layer
        start_idx = max(0, len(layers) - adapt_last_n_layers)
        for layer in layers[start_idx:]:
            layer.attention.self.query = LoRALinear(
                layer.attention.self.query, rank=rank, alpha=alpha
            )
            layer.attention.self.value = LoRALinear(
                layer.attention.self.value, rank=rank, alpha=alpha
            )

        self.classifier = nn.Sequential(
            nn.Dropout(0.1),
            nn.Linear(hidden_size, num_labels),
        )

    def forward(self, input_ids: Tensor, attention_mask: Tensor) -> Tensor:
        out = self.encoder(input_ids=input_ids, attention_mask=attention_mask)
        mask = attention_mask.unsqueeze(-1).float()
        pooled = (out.last_hidden_state * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
        return self.classifier(pooled)

    def count_parameters(self) -> tuple[int, int, float]:
        total = sum(p.numel() for p in self.parameters())
        trainable = sum(p.numel() for p in self.parameters() if p.requires_grad)
        pct = round(100.0 * trainable / max(1, total), 4)
        return total, trainable, pct

    def adapter_state_dict(self) -> dict[str, Tensor]:
        """Extract ONLY trainable LoRA + head tensors (compact ~0.4 MB checkpoint)."""
        return {
            name: tensor.detach().cpu()
            for name, tensor in self.named_parameters()
            if tensor.requires_grad
        }


@dataclass(frozen=True)
class LoRAPrediction:
    decision: str
    confidence: float
    latency_ms: float


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _format_classifier_input(row: dict[str, Any]) -> str:
    return (
        f"Question: {row['question']} | "
        f"Bill: {row['bill_item']} | "
        f"Policy: {row['policy_snippet']}"
    )


def train_local_lora_adapter(
    model_name: str = "google-bert/bert-base-uncased",
    data_path: Path = SFT_DATA_PATH,
    weights_out: Path = DEFAULT_LORA_WEIGHTS,
    metrics_out: Path = DEFAULT_LORA_METRICS,
    epochs: int = 12,
    lr: float = 3e-3,
    rank: int = 8,
    synthetic_fast: bool = False,
) -> dict[str, Any]:
    """Train LoRA adapters on `train` split, evaluate on `val`, and save compact adapter weights."""
    torch.manual_seed(42)
    rows = _load_jsonl(data_path)
    train_rows = [r for r in rows if r["split"] == "train"]
    val_rows = [r for r in rows if r["split"] == "val"]

    if synthetic_fast:
        cfg = BertConfig(
            vocab_size=512,
            hidden_size=64,
            num_hidden_layers=2,
            num_attention_heads=4,
            intermediate_size=128,
        )
        base_encoder: nn.Module = BertModel(cfg)
        hidden_size = 64
        resolved_name = "bert-synthetic-fast"

        def tokenize_texts(texts: list[str]) -> dict[str, Tensor]:
            max_len = 32
            ids_list, mask_list = [], []
            for t in texts:
                toks = [101] + [(abs(hash(w)) % 490) + 10 for w in t.lower().split()[: max_len - 2]] + [102]
                pad = max_len - len(toks)
                ids_list.append(toks + [0] * pad)
                mask_list.append([1] * len(toks) + [0] * pad)
            return {
                "input_ids": torch.tensor(ids_list, dtype=torch.long),
                "attention_mask": torch.tensor(mask_list, dtype=torch.long),
            }
    else:
        tokenizer = AutoTokenizer.from_pretrained(model_name)
        base_encoder = AutoModel.from_pretrained(model_name)
        hidden_size = int(base_encoder.config.hidden_size)
        resolved_name = model_name

        def tokenize_texts(texts: list[str]) -> dict[str, Tensor]:
            enc = tokenizer(
                texts,
                padding=True,
                truncation=True,
                max_length=160,
                return_tensors="pt",
            )
            return {
                "input_ids": enc["input_ids"],
                "attention_mask": enc["attention_mask"],
            }

    model = LoRAAuditClassifier(
        encoder=base_encoder,
        hidden_size=hidden_size,
        rank=rank,
        alpha=float(rank * 2),
        adapt_last_n_layers=2 if synthetic_fast else 4,
    )
    total_params, trainable_params, trainable_pct = model.count_parameters()

    train_enc = tokenize_texts([_format_classifier_input(r) for r in train_rows])
    train_y = torch.tensor([LABEL_TO_ID[r["expected_decision"]] for r in train_rows], dtype=torch.long)
    val_enc = tokenize_texts([_format_classifier_input(r) for r in val_rows])
    val_y = torch.tensor([LABEL_TO_ID[r["expected_decision"]] for r in val_rows], dtype=torch.long)

    optimizer = torch.optim.AdamW(
        [p for p in model.parameters() if p.requires_grad],
        lr=lr,
        weight_decay=0.01,
    )
    loss_fn = nn.CrossEntropyLoss()

    t0 = time.perf_counter()
    batch_size = 16
    final_train_loss = 0.0
    model.train()
    for _epoch in range(epochs):
        perm = torch.randperm(len(train_rows))
        epoch_loss = 0.0
        steps = 0
        for start in range(0, len(train_rows), batch_size):
            idx = perm[start : start + batch_size]
            optimizer.zero_grad()
            logits = model(
                input_ids=train_enc["input_ids"][idx],
                attention_mask=train_enc["attention_mask"][idx],
            )
            loss = loss_fn(logits, train_y[idx])
            loss.backward()
            optimizer.step()
            epoch_loss += float(loss.item())
            steps += 1
        final_train_loss = epoch_loss / max(1, steps)

    train_seconds = round(time.perf_counter() - t0, 2)

    model.eval()
    with torch.no_grad():
        val_logits = model(
            input_ids=val_enc["input_ids"],
            attention_mask=val_enc["attention_mask"],
        )
        val_preds = val_logits.argmax(dim=-1)
        val_acc = round(100.0 * float((val_preds == val_y).float().mean().item()), 2)

    weights_out.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "base_model": resolved_name,
            "rank": rank,
            "alpha": float(rank * 2),
            "adapt_last_n_layers": 2 if synthetic_fast else 4,
            "labels": list(DECISION_LABELS),
            "adapter_state_dict": model.adapter_state_dict(),
        },
        weights_out,
    )

    metrics = {
        "base_model": resolved_name,
        "lora_rank": rank,
        "total_params": total_params,
        "trainable_params": trainable_params,
        "trainable_pct": trainable_pct,
        "train_examples": len(train_rows),
        "val_examples": len(val_rows),
        "epochs": epochs,
        "final_train_loss": round(final_train_loss, 4),
        "val_accuracy_pct": val_acc,
        "train_seconds": train_seconds,
        "adapter_size_kb": round(weights_out.stat().st_size / 1024.0, 2),
    }
    metrics_out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


class LocalLoRAAuditor:
    """Inference wrapper loading a trained `LoRAAuditClassifier` adapter."""

    def __init__(self, weights_path: Path = DEFAULT_LORA_WEIGHTS) -> None:
        ckpt = torch.load(weights_path, map_location="cpu", weights_only=True)
        self.base_model_name = str(ckpt["base_model"])
        self.tokenizer = AutoTokenizer.from_pretrained(self.base_model_name)
        base_encoder = AutoModel.from_pretrained(self.base_model_name)
        self.model = LoRAAuditClassifier(
            encoder=base_encoder,
            hidden_size=int(base_encoder.config.hidden_size),
            rank=int(ckpt["rank"]),
            alpha=float(ckpt["alpha"]),
            adapt_last_n_layers=int(ckpt["adapt_last_n_layers"]),
        )
        # Load only saved LoRA + classifier tensors into the model
        self.model.load_state_dict(ckpt["adapter_state_dict"], strict=False)
        self.model.eval()

    def predict(self, row: dict[str, Any]) -> LoRAPrediction:
        text = _format_classifier_input(row)
        t0 = time.perf_counter()
        enc = self.tokenizer(
            [text],
            padding=True,
            truncation=True,
            max_length=160,
            return_tensors="pt",
        )
        with torch.no_grad():
            logits = self.model(
                input_ids=enc["input_ids"],
                attention_mask=enc["attention_mask"],
            )
            probs = torch.softmax(logits, dim=-1)[0]
            pred_id = int(torch.argmax(probs).item())
            conf = float(probs[pred_id].item())
        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return LoRAPrediction(
            decision=ID_TO_LABEL[pred_id],
            confidence=round(conf, 4),
            latency_ms=lat_ms,
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Train local PyTorch LoRA BERT audit adapter.")
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--rank", type=int, default=8)
    parser.add_argument("--synthetic-fast", action="store_true")
    args = parser.parse_args(argv)

    metrics = train_local_lora_adapter(
        epochs=args.epochs,
        rank=args.rank,
        synthetic_fast=args.synthetic_fast,
    )
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
