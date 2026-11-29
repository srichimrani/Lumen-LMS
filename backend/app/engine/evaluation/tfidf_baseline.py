from __future__ import annotations

import json
import sys

import numpy as np
from sklearn.metrics import accuracy_score, f1_score, roc_auc_score

from ..config import RESULTS_DIR
from ..data.loaders import check_split_leakage, load_mrpc_splits
from ..lexical import LexicalScorer


def metrics_at(scores: np.ndarray, labels: np.ndarray, threshold: float) -> dict[str, float]:
    predictions = (scores >= threshold).astype(int)
    return {
        "threshold": float(threshold),
        "accuracy": float(accuracy_score(labels, predictions)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "roc_auc": float(roc_auc_score(labels, scores)),
    }


def best_threshold(scores: np.ndarray, labels: np.ndarray) -> float:
    best_value = -1.0
    best = 0.5
    for threshold in np.round(np.linspace(0.0, 1.0, 101), 2):
        value = f1_score(labels, (scores >= threshold).astype(int), zero_division=0)
        if value >= best_value:
            best_value = value
            best = float(threshold)
    return best


def majority_baseline(train_labels: np.ndarray, labels: np.ndarray) -> dict[str, float]:
    majority = int(round(float(np.mean(train_labels))))
    predictions = np.full(len(labels), majority)
    return {
        "majority_label": majority,
        "accuracy": float(accuracy_score(labels, predictions)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        "roc_auc": 0.5,
    }


def run() -> dict:
    splits = load_mrpc_splits()
    train, validation, test = splits["train"], splits["validation"], splits["test"]
    scorer = LexicalScorer().fit(list(train["sentence1"]) + list(train["sentence2"]))
    scores = {
        name: scorer.score_pairs(list(frame["sentence1"]), list(frame["sentence2"]))
        for name, frame in splits.items()
    }
    labels = {name: frame["label"].to_numpy() for name, frame in splits.items()}
    threshold = best_threshold(scores["validation"], labels["validation"])
    result = {
        "sizes": {name: int(len(frame)) for name, frame in splits.items()},
        "leakage": check_split_leakage(splits),
        "majority_baseline_test": majority_baseline(labels["train"], labels["test"]),
        "tfidf_validation": metrics_at(scores["validation"], labels["validation"], threshold),
        "tfidf_test": metrics_at(scores["test"], labels["test"], threshold),
    }
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    (RESULTS_DIR / "tfidf_baseline.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def print_table(result: dict) -> None:
    rows = [
        ("Majority baseline (test)", result["majority_baseline_test"]),
        ("TF-IDF char n-gram (validation)", result["tfidf_validation"]),
        ("TF-IDF char n-gram (test)", result["tfidf_test"]),
    ]
    print("| Model | Threshold | Accuracy | F1 | ROC-AUC |")
    print("|---|---|---|---|---|")
    for name, row in rows:
        threshold = f"{row['threshold']:.2f}" if "threshold" in row else "-"
        print(f"| {name} | {threshold} | {row['accuracy']:.3f} | {row['f1']:.3f} | {row['roc_auc']:.3f} |")
    print()
    print("Leakage check:", json.dumps(result["leakage"]))


if __name__ == "__main__":
    print_table(run())
    sys.exit(0)
