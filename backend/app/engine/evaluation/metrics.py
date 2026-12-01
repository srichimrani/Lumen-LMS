from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    fbeta_score,
    precision_score,
    recall_score,
    roc_auc_score,
)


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


def _check_binary(name: str, values: np.ndarray | list[int]) -> np.ndarray:
    array = np.asarray(values)
    if array.ndim != 1 or len(array) == 0:
        raise ValueError(f"{name} must be a one-dimensional list or array with at least one value")
    # Without this check, the confusion matrix would leave out other values without an error.
    if not np.isin(array, [0, 1]).all():
        raise ValueError(f"{name} can only contain 0 and 1")
    return array.astype(int)


def classification_metrics(labels: np.ndarray | list[int], predictions: np.ndarray | list[int]) -> dict:
    """Compare yes/no predictions with the correct labels. 1 means paraphrase and 0 means not.

    Pass the labels first: swapping the inputs also swaps precision and recall.
    Use predictions, not scores. There's no ROC-AUC because it needs scores (see metrics_at).
    If precision, recall, F1 or F0.5 can't be calculated, it's 0. All values can be saved as JSON.
    Raises ValueError if the inputs are empty, have different lengths or contain other values.
    """
    labels = _check_binary("labels", labels)
    predictions = _check_binary("predictions", predictions)
    if len(labels) != len(predictions):
        raise ValueError("labels and predictions must have the same length")

    # labels=[0, 1] keeps all four counts, even if only one class is present.
    tn, fp, fn, tp = confusion_matrix(labels, predictions, labels=[0, 1]).ravel()
    return {
        "accuracy": float(accuracy_score(labels, predictions)),
        "precision": float(precision_score(labels, predictions, zero_division=0)),
        "recall": float(recall_score(labels, predictions, zero_division=0)),
        "f1": float(f1_score(labels, predictions, zero_division=0)),
        # F0.5 gives more weight to precision, because wrongly flagging a student is costly.
        "f0_5": float(fbeta_score(labels, predictions, beta=0.5, zero_division=0)),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
        "false_positives": int(fp),
        "false_negatives": int(fn),
    }


def best_fbeta_threshold(scores: np.ndarray, labels: np.ndarray, beta: float) -> float:
    """Like best_threshold, but for any F-beta score. beta=0.5 gives more weight to precision.

    It tries the same 101 thresholds, and a tie also goes to the higher one. Never use test data.
    """
    best_value = -1.0
    best = 0.0
    for threshold in np.round(np.linspace(0.0, 1.0, 101), 2):
        value = fbeta_score(labels, (scores >= threshold).astype(int), beta=beta, zero_division=0)
        if value >= best_value:
            best_value = value
            best = float(threshold)
    return best
