"""Trainer for ClaimShield's Learned Query & Item Router (Release v0.5 / CO5).

Trains a calibrated TF-IDF (1-2gram, sublinear TF) + 8-feature structural complexity
Logistic Regression classifier on the `train` + `val` splits of
`training/data/bill_audit_instructions.jsonl` (strictly disjoint from `shared_test_set.jsonl`),
evaluates held-out routing accuracy on `shared_test_set.jsonl`, and exports clean JSON weights
to `training/artifacts/learned_router_v05.json`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report

from services.model_service.router import (
    DEFAULT_ROUTER_ARTIFACT,
    extract_structural_features,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
SFT_DATA_PATH = ROOT_DIR / "training" / "data" / "bill_audit_instructions.jsonl"
DEFAULT_ROUTER_METRICS = ROOT_DIR / "training" / "artifacts" / "router_metrics_v05.json"


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def train_learned_router(
    data_path: Path = SFT_DATA_PATH,
    artifact_out: Path = DEFAULT_ROUTER_ARTIFACT,
    metrics_out: Path = DEFAULT_ROUTER_METRICS,
) -> dict[str, Any]:
    """Fit router on `train`+`val` splits, evaluate on `test`, and persist JSON weights."""
    rows = _load_jsonl(data_path)
    train_rows = [r for r in rows if r["split"] in {"train", "val"}]
    test_rows = [r for r in rows if r["split"] == "test"]

    train_texts = [f"{r['question']} {r['bill_item']}" for r in train_rows]
    test_texts = [f"{r['question']} {r['bill_item']}" for r in test_rows]
    y_train = [str(r["route_tier"]) for r in train_rows]
    y_test = [str(r["route_tier"]) for r in test_rows]

    vectorizer = TfidfVectorizer(
        ngram_range=(1, 2),
        sublinear_tf=True,
        token_pattern=r"[a-z0-9]+(?:-[a-z0-9]+)?",
        max_features=800,
    )
    x_train_tfidf = vectorizer.fit_transform(train_texts).toarray()
    x_test_tfidf = vectorizer.transform(test_texts).toarray()

    x_train_struct = np.array(
        [extract_structural_features(r["question"], r["bill_item"]) for r in train_rows],
        dtype=np.float64,
    )
    x_test_struct = np.array(
        [extract_structural_features(r["question"], r["bill_item"]) for r in test_rows],
        dtype=np.float64,
    )

    x_train = np.hstack([x_train_tfidf, x_train_struct])
    x_test = np.hstack([x_test_tfidf, x_test_struct])

    clf = LogisticRegression(
        max_iter=1000,
        class_weight="balanced",
        random_state=42,
    )
    clf.fit(x_train, y_train)

    y_pred_train = clf.predict(x_train)
    y_pred_test = clf.predict(x_test)

    train_acc = round(100.0 * float(accuracy_score(y_train, y_pred_train)), 2)
    test_acc = round(100.0 * float(accuracy_score(y_test, y_pred_test)), 2)
    cls_report = classification_report(y_test, y_pred_test, output_dict=True, zero_division=0)

    artifact = {
        "version": "v0.5-CO5",
        "classes": [str(c) for c in clf.classes_],
        "vocab": {str(k): int(v) for k, v in vectorizer.vocabulary_.items()},
        "idf": [float(v) for v in vectorizer.idf_],
        "coef": [[float(x) for x in row] for row in clf.coef_],
        "intercept": [float(x) for x in clf.intercept_],
        "num_structural_features": int(x_train_struct.shape[1]),
    }
    artifact_out.parent.mkdir(parents=True, exist_ok=True)
    artifact_out.write_text(json.dumps(artifact, indent=2), encoding="utf-8")

    metrics = {
        "train_val_examples": len(train_rows),
        "heldout_test_examples": len(test_rows),
        "train_accuracy_pct": train_acc,
        "heldout_routing_accuracy_pct": test_acc,
        "per_tier_f1": {
            tier: round(float(cls_report[tier]["f1-score"]), 4)
            for tier in clf.classes_
            if tier in cls_report
        },
        "vocab_size": len(vectorizer.vocabulary_),
        "structural_features": int(x_train_struct.shape[1]),
        "artifact_path": str(artifact_out),
    }
    metrics_out.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


if __name__ == "__main__":
    summary = train_learned_router()
    print(json.dumps(summary, indent=2))
