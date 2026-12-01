"""Compares TF-IDF, MiniLM and a Hybrid on MRPC, and chooses their thresholds.

It only loads the train and validation splits, and never loads the test split.

- TF-IDF learns its n-grams and IDF weights from the train sentences, without their labels.
- MiniLM is a pretrained model. We don't train or fine-tune it.
- Hybrid = w * TF-IDF + (1 - w) * MiniLM. The app doesn't use this score.
- "App rule" is Module C's real label rule, where Exact or Paraphrase counts as a paraphrase.

Thresholds and weights are chosen on validation, so results on those same pairs look better than
they should. Cross-validation is fairer: it predicts each pair using settings chosen without it.
But this script only uses one seed, which isn't enough to compare the methods. Use
compare_seeds.py for that, because it repeats cross-validation with 30 other seeds.

MRPC only says whether a pair is a paraphrase. It can't show whether Exact, Paraphrase and
Original are correct as three separate labels, so it can't be used to choose the Exact threshold.

Run from the backend folder: python -m app.engine.evaluation.compare_methods
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedKFold

from ..config import EMBEDDING_MODEL, EMBEDDING_REVISION, RESULTS_DIR
from ..contracts import Candidate, Sentence, SentenceMatches
from ..data.loaders import MRPC_DIR, check_split_leakage, load_mrpc
from ..embedder import Embedder, EmbeddingError, get_embedder
from ..lexical import LexicalScorer
from ..similarity import Thresholds, _clean_score, label_sentences
from .metrics import best_fbeta_threshold, classification_metrics, majority_baseline, metrics_at

SEED = 42
FOLDS = 5
ERRORS_PER_TYPE = 7
BETAS = {"f1": 1.0, "f0_5": 0.5}
# The TF-IDF weights to try. 1 means only TF-IDF, and 0 means only MiniLM.
METHODS = {"tfidf": [1.0], "minilm": [0.0], "hybrid": [w / 10 for w in range(1, 10)]}
# A provisional design choice. MRPC can't validate it, and nothing here changes it.
PROVISIONAL_EXACT = 0.80
OUTPUT_NAME = "mrpc_validation.json"


def _clean(scores: np.ndarray) -> np.ndarray:
    """Clean scores in the same way as the app, so both treat scores near a threshold the same."""
    return np.array([_clean_score(score) for score in scores])


def minilm_scores(first: list[str], second: list[str], embedder: Embedder) -> np.ndarray:
    # The vectors have a length of 1, so multiplying and adding their values gives the cosine.
    return _clean((embedder.encode(first) * embedder.encode(second)).sum(axis=1))


def score_validation(
    train: pd.DataFrame, validation: pd.DataFrame, embedder: Embedder
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the TF-IDF, MiniLM and app wording scores for each validation pair."""
    first, second = list(validation["sentence1"]), list(validation["sentence2"])
    tfidf_scorer = LexicalScorer().fit(list(train["sentence1"]) + list(train["sentence2"]))
    tfidf = _clean(tfidf_scorer.score_pairs(first, second))
    minilm = minilm_scores(first, second, embedder)
    # The app's wording score doesn't use IDF, so it's different from the TF-IDF score.
    app_lexical = _clean(LexicalScorer().score_pairs(first, second))
    return tfidf, minilm, app_lexical


def combine(tfidf: np.ndarray, minilm: np.ndarray, weight: float) -> np.ndarray:
    return np.round(weight * tfidf + (1 - weight) * minilm, 6)


def choose_settings(
    tfidf: np.ndarray, minilm: np.ndarray, labels: np.ndarray, weights: list[float], beta: float
) -> tuple[float, float]:
    """Choose the weight with the best ROC-AUC, then the threshold with the best F-beta.

    If weights tie, max() keeps the first one, which is the lowest.
    """
    # ROC-AUC doesn't depend on the threshold, so any value works here.
    weight = max(weights, key=lambda w: metrics_at(combine(tfidf, minilm, w), labels, 0.5)["roc_auc"])
    return weight, best_fbeta_threshold(combine(tfidf, minilm, weight), labels, beta)


def cross_validate(
    tfidf: np.ndarray,
    minilm: np.ndarray,
    labels: np.ndarray,
    weights: list[float],
    beta: float,
    seed: int = SEED,
) -> tuple[np.ndarray, np.ndarray, list[dict]]:
    """Predict each pair using settings chosen without it. The seed decides how the folds are made.

    Returns the predictions, the threshold used for each pair, and each fold's settings.
    """
    predictions = np.zeros(len(labels), dtype=int)
    thresholds = np.zeros(len(labels))
    settings = []
    folds = StratifiedKFold(FOLDS, shuffle=True, random_state=seed)
    for choose, predict in folds.split(tfidf, labels):
        weight, threshold = choose_settings(tfidf[choose], minilm[choose], labels[choose], weights, beta)
        predictions[predict] = combine(tfidf[predict], minilm[predict], weight) >= threshold
        thresholds[predict] = threshold
        settings.append({"tfidf_weight": weight, "threshold": threshold})
    return predictions, thresholds, settings


def app_labels(frame: pd.DataFrame, minilm: np.ndarray, thresholds: np.ndarray) -> list[str]:
    """Label each pair with Module C's real rule, as if the second sentence were the only match."""
    labels = []
    for i, (first, second) in enumerate(zip(frame["sentence1"], frame["sentence2"], strict=True)):
        match = SentenceMatches(
            sentence=Sentence(text=first, student="1", assignment_id="1", sent_idx=i),
            candidates=[
                Candidate(sentence=second, source_student="2", source_assignment="1", cosine=float(minilm[i]))
            ],
        )
        [result] = label_sentences([match], Thresholds(PROVISIONAL_EXACT, float(thresholds[i])))
        labels.append(result.label)
    return labels


def app_rule_results(labels: np.ndarray, app: list[str]) -> dict:
    """Binary results, plus how often each label was used. The counts don't measure accuracy."""
    counts = Counter(zip(app, labels.tolist(), strict=True))
    return {
        "metrics": classification_metrics(labels, [int(label != "Original") for label in app]),
        "label_counts": {
            label: {"mrpc_paraphrase": counts[label, 1], "mrpc_not_paraphrase": counts[label, 0]}
            for label in ("Exact", "Paraphrase", "Original")
        },
    }


def choose_errors(labels: np.ndarray, predictions: np.ndarray) -> list[int]:
    """Randomly choose up to 7 false positives and 7 false negatives, so none are picked by hand."""
    rng = np.random.default_rng(SEED)
    chosen: list[int] = []
    for actual in (0, 1):  # false positives, then false negatives
        wrong = np.flatnonzero((labels == actual) & (predictions != actual))
        chosen += sorted(rng.choice(wrong, min(ERRORS_PER_TYPE, len(wrong)), replace=False).tolist())
    return chosen


def evaluate(train: pd.DataFrame, validation: pd.DataFrame, embedder: Embedder) -> dict:
    labels = validation["label"].to_numpy()
    tfidf, minilm, app_lexical = score_validation(train, validation, embedder)

    methods: dict[str, dict] = {}
    held_out = {}
    for name, weights in METHODS.items():
        methods[name] = {}
        for target, beta in BETAS.items():
            weight, threshold = choose_settings(tfidf, minilm, labels, weights, beta)
            scores = combine(tfidf, minilm, weight)
            predictions, thresholds, folds = cross_validate(tfidf, minilm, labels, weights, beta)
            held_out[name, target] = predictions, thresholds
            methods[name][target] = {
                "tfidf_weight": weight,
                "threshold": threshold,
                "same_pairs": classification_metrics(labels, (scores >= threshold).astype(int)),
                "cross_validation": classification_metrics(labels, predictions),
                "folds": folds,
            }
            # This uses all the validation pairs, so Hybrid's is slightly too high: its weight was
            # chosen using the same pairs.
            methods[name]["roc_auc"] = metrics_at(scores, labels, threshold)["roc_auc"]

    predictions, thresholds = held_out["minilm", "f0_5"]
    paraphrase = methods["minilm"]["f0_5"]["threshold"]
    train_labels = train["label"].to_numpy()
    majority = majority_baseline(train_labels, labels)
    return {
        "dataset": {
            "name": "MRPC (nyu-mll/glue)",
            "splits_used": ["train", "validation"],
            "train_pairs": len(train),
            "validation_pairs": len(validation),
            "validation_paraphrases": int(labels.sum()),
            "overlap": check_split_leakage({"train": train, "validation": validation}),
        },
        "model": {"name": EMBEDDING_MODEL, "revision": EMBEDDING_REVISION, "trained_by_us": False},
        "method": {"seed": SEED, "folds": FOLDS, "hybrid_tfidf_weights": METHODS["hybrid"]},
        "majority_baseline": {
            **classification_metrics(labels, np.full(len(labels), majority["majority_label"])),
            "roc_auc": majority["roc_auc"],
        },
        "methods": methods,
        "app_rule": {
            "exact_threshold": PROVISIONAL_EXACT,
            "exact_threshold_status": "provisional, not validated",
            "paraphrase_threshold": paraphrase,
            "same_pairs": app_rule_results(
                labels, app_labels(validation, minilm, np.full(len(labels), paraphrase))
            ),
            "cross_validation": app_rule_results(labels, app_labels(validation, minilm, thresholds)),
        },
        # Only for explaining how precision and recall change. Not used to choose a threshold.
        "minilm_tradeoff": [
            {"threshold": t, **classification_metrics(labels, (minilm >= t).astype(int))}
            for t in (0.5, 0.6, 0.7, 0.75, 0.8, 0.85, 0.9, 0.95)
        ],
        # How many pairs reach each wording score. Not used to choose the Exact threshold.
        "app_lexical_check": [
            {
                "lexical_score_at_least": t,
                "mrpc_paraphrase": int(((app_lexical >= t) & (labels == 1)).sum()),
                "mrpc_not_paraphrase": int(((app_lexical >= t) & (labels == 0)).sum()),
            }
            for t in (0.8, 0.85, 0.9, 0.95, 1.0)
        ],
        # Cross-validation errors for MiniLM with F0.5. `mrpc_idx` finds the pair in validation.csv.
        # The sentences aren't saved here because they're news text.
        "errors": [
            {
                "mrpc_idx": int(validation["idx"].iloc[i]),
                "actual": int(labels[i]),
                "predicted": int(predictions[i]),
                "error": "false positive" if predictions[i] else "false negative",
                "minilm_score": float(minilm[i]),
                "threshold": float(thresholds[i]),
                "app_lexical_score": float(app_lexical[i]),
            }
            for i in choose_errors(labels, predictions)
        ],
    }


def run(output: Path, data_dir: Path = MRPC_DIR, embedder: Embedder | None = None) -> dict:
    """Run the comparison and save it to a new file. Existing results are never overwritten."""
    if output.exists():  # check first, because the comparison is slow
        raise FileExistsError(f"{output} already exists. Move or rename it before running this again.")
    # Never download here, because the downloader also prepares the test split.
    train, validation = (load_mrpc(split, data_dir, auto_download=False) for split in ("train", "validation"))
    result = evaluate(train, validation, embedder or get_embedder())
    text = json.dumps(result, indent=2, allow_nan=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as file:  # "x" fails if the file exists
        file.write(text + "\n")
    return result


def _row(name: str, threshold: str, m: dict) -> str:
    c = m["confusion_matrix"]
    scores = " | ".join(f"{m[key]:.3f}" for key in ("precision", "recall", "f1", "f0_5", "accuracy"))
    return f"| {name} | {threshold} | {scores} | {c['tp']} | {c['fp']} | {c['fn']} | {c['tn']} |"


def print_tables(result: dict) -> None:
    for section in ("same_pairs", "cross_validation"):
        print(f"\n{section} (binary: paraphrase or not)")
        print("| Method | Threshold | Precision | Recall | F1 | F0.5 | Accuracy | TP | FP | FN | TN |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        print(_row("Majority baseline", "-", result["majority_baseline"]))
        for name, method in result["methods"].items():
            for target in BETAS:
                chosen = method[target]
                if section == "same_pairs":
                    threshold = f"{chosen['threshold']:.2f}"
                else:
                    used = [fold["threshold"] for fold in chosen["folds"]]
                    threshold = f"{min(used):.2f}-{max(used):.2f}"
                print(_row(f"{name}, chosen by {target}", threshold, chosen[section]))
        print(_row("app rule", "-", result["app_rule"][section]["metrics"]))
    print("\nROC-AUC:", {name: round(method["roc_auc"], 3) for name, method in result["methods"].items()})
    print("App rule label counts (cross_validation):", result["app_rule"]["cross_validation"]["label_counts"])


def main() -> int:
    output = RESULTS_DIR / OUTPUT_NAME
    try:
        result = run(output)
    except (EmbeddingError, FileExistsError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print_tables(result)
    print(f"\nSaved to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
