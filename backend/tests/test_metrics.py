import json

import numpy as np
import pytest

from app.engine.evaluation.metrics import classification_metrics
from app.engine.evaluation.tfidf_baseline import (
    best_threshold,
    metrics_at,
    majority_baseline,
)


def test_best_threshold_tie_chooses_the_higher_threshold():
    scores = np.array([0.2, 0.8])
    labels = np.array([0, 1])

    assert best_threshold(scores, labels) == 0.8


def test_metrics_at_returns_expected_values():
    scores = np.array([0.9, 0.8, 0.3, 0.1])
    labels = np.array([1, 0, 1, 0])

    result = metrics_at(scores, labels, threshold=0.5)

    assert result["accuracy"] == 0.5
    assert result["f1"] == 0.5
    assert result["roc_auc"] == 0.75


def test_majority_baseline_predicts_training_majority():
    train_labels = np.array([1, 1, 1, 0])
    test_labels = np.array([1, 0, 0, 1])

    result = majority_baseline(train_labels, test_labels)

    assert result["accuracy"] == 0.5
    assert result["f1"] == 2 / 3


def test_metrics_at_accuracy_and_f1_cannot_be_swapped():
    scores = np.array([0.9, 0.7, 0.6, 0.4, 0.3])
    labels = np.array([1, 1, 0, 1, 0])

    result = metrics_at(scores, labels, threshold=0.5)

    # Predictions are 1, 1, 1, 0, 0, so TP=2, FP=1, FN=1 and TN=1. All three metrics are different.
    # This also checks that metrics_at still returns the same four fields.
    assert result == {
        "threshold": 0.5,
        "accuracy": pytest.approx(3 / 5),
        "f1": pytest.approx(4 / 6),
        "roc_auc": pytest.approx(5 / 6),
    }


def test_metrics_at_needs_both_classes():
    """ROC-AUC compares paraphrases with non-paraphrases, so it needs both."""
    with pytest.raises(ValueError, match="Only one class"):
        metrics_at(np.array([0.2, 0.8]), np.array([1, 1]), threshold=0.5)


# ---------- classification_metrics ----------
# These give TP=3, FN=2, FP=1 and TN=4. All four counts and all five metrics are different,
# so the tests fail if any of them are swapped.

LABELS = [1, 1, 1, 1, 1, 0, 0, 0, 0, 0]
PREDICTIONS = [1, 1, 1, 0, 0, 1, 0, 0, 0, 0]


def test_precision_and_recall():
    result = classification_metrics(LABELS, PREDICTIONS)

    assert result["precision"] == pytest.approx(3 / 4)  # TP / (TP + FP)
    assert result["recall"] == pytest.approx(3 / 5)  # TP / (TP + FN)


def test_accuracy_and_f1_cannot_be_swapped():
    result = classification_metrics(LABELS, PREDICTIONS)

    assert result["accuracy"] == pytest.approx(7 / 10)  # (TP + TN) / all
    assert result["f1"] == pytest.approx(6 / 9)  # 2TP / (2TP + FP + FN)


def test_f0_5():
    result = classification_metrics(LABELS, PREDICTIONS)

    # 1.25TP / (1.25TP + 0.25FN + FP) = 3.75 / 5.25
    assert result["f0_5"] == pytest.approx(5 / 7)


def test_f0_5_gives_more_weight_to_precision():
    labels = [1, 1, 0, 0]
    careful = classification_metrics(labels, [1, 0, 0, 0])  # precision 1.0, recall 0.5
    flags_all = classification_metrics(labels, [1, 1, 1, 1])  # precision 0.5, recall 1.0

    # F1 is the same for both, but F0.5 is higher for the one with no false positives.
    assert careful["f1"] == pytest.approx(2 / 3)
    assert flags_all["f1"] == pytest.approx(2 / 3)
    assert careful["f0_5"] == pytest.approx(5 / 6)
    assert flags_all["f0_5"] == pytest.approx(5 / 9)


def test_confusion_matrix():
    result = classification_metrics(LABELS, PREDICTIONS)

    assert result["confusion_matrix"] == {"tn": 4, "fp": 1, "fn": 2, "tp": 3}


def test_false_positive_and_false_negative_counts():
    result = classification_metrics(LABELS, PREDICTIONS)

    assert result["false_positives"] == 1  # wrongly flagged
    assert result["false_negatives"] == 2  # missed


def test_arrays_and_lists_give_the_same_json_safe_result():
    result = classification_metrics(LABELS, PREDICTIONS)

    assert classification_metrics(np.array(LABELS), np.array(PREDICTIONS)) == result
    # json.dumps fails if a value is a NumPy number, such as np.int64.
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    assert set(result) == {
        "accuracy", "precision", "recall", "f1", "f0_5", "confusion_matrix", "false_positives", "false_negatives",
    }


@pytest.mark.filterwarnings("error")  # a scikit-learn warning also fails this test
@pytest.mark.parametrize(
    ("label", "prediction", "cell", "accuracy", "others"),
    [
        (0, 0, "tn", 1.0, 0.0),  # nothing to find and nothing flagged
        (0, 1, "fp", 0.0, 0.0),  # everything wrongly flagged
        (1, 0, "fn", 0.0, 0.0),  # everything missed
        (1, 1, "tp", 1.0, 1.0),  # everything found
    ],
)
def test_labels_with_only_one_class(label, prediction, cell, accuracy, others):
    result = classification_metrics([label] * 3, [prediction] * 3)

    assert result["confusion_matrix"] == {"tn": 0, "fp": 0, "fn": 0, "tp": 0, cell: 3}
    assert result["accuracy"] == accuracy
    assert [result[name] for name in ("precision", "recall", "f1", "f0_5")] == [others] * 4


@pytest.mark.parametrize(
    "bad",
    [
        [],  # empty
        1,  # a single number, not a list
        [[0, 1], [1, 0]],  # two-dimensional
        [0, 2],  # not 0 or 1
        [0, -1],
        [0.2, 0.9],  # scores, not predictions
        [0, float("nan")],
        [0, None],
    ],
)
def test_invalid_values_are_rejected(bad):
    with pytest.raises(ValueError, match="^labels (must|can)"):
        classification_metrics(bad, [0, 1])
    with pytest.raises(ValueError, match="^predictions (must|can)"):
        classification_metrics([0, 1], bad)


def test_different_lengths_are_rejected():
    with pytest.raises(ValueError, match="same length"):
        classification_metrics([0, 1, 1], [0, 1])
