"""Runs the final MRPC test, using settings that were fixed on validation.

Follow results/mrpc_test_protocol.md, which was written before this script. It explains the rules,
how the test set was used before, and what the results can't show. In short, MRPC only says whether
a pair is a paraphrase. It can't validate the app's three labels or show that a student plagiarised.

Practice, from the backend folder. This only loads train and validation, and saves nothing:
    python -m app.engine.evaluation.final_mrpc_test

The practice run uses the same analysis code as the final test. It must match the saved validation
results exactly. If it doesn't, don't change the settings to make it match.

The final test needs --final-test and separate approval. It can't run until both test fingerprints are
set. It validates the test data before saving a run record, then analyses that same in-memory table.
It never overwrites or downloads anything. Nothing here chooses a weight or threshold.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import platform
import re
import sys
import unicodedata
from collections import defaultdict
from datetime import datetime, timezone
from importlib.metadata import version
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd

from app.core.config import get_settings

from ..config import DATA_DIR, EMBEDDING_MODEL, EMBEDDING_REVISION, RESULTS_DIR
from ..data.loaders import MRPC_COLUMNS, MRPC_DIR, check_split_leakage, load_mrpc
from ..embedder import Embedder, EmbeddingError, get_embedder
from ..lexical import LexicalScorer
from .compare_methods import PROVISIONAL_EXACT, app_labels, app_rule_results, combine, score_validation
from .compare_seeds import DATASET_REVISION, DATASET_SHA256, PACKAGES, PREDICTIONS_NAME, data_sha256, original_metrics
from .metrics import classification_metrics, majority_baseline, metrics_at

# ---------- Fixed by the protocol ----------

# (TF-IDF weight, threshold). A weight of 1 means only TF-IDF, and 0 means only MiniLM.
SETTINGS = {
    "tfidf_f1": (1.0, 0.41),
    "tfidf_f0_5": (1.0, 0.64),
    "minilm_f1": (0.0, 0.57),
    "minilm_f0_5": (0.0, 0.74),
    "hybrid_f1": (0.7, 0.52),
    "hybrid_f0_5": (0.7, 0.68),
}
EXACT_THRESHOLD = 0.80  # a provisional design choice that hasn't been validated
PARAPHRASE_THRESHOLD = 0.74  # MiniLM's F0.5 threshold, also provisional
RUNS = (*SETTINGS, "app_rule")
MAIN_RUNS = ("tfidf_f0_5", "minilm_f0_5", "hybrid_f0_5", "app_rule", "majority")
# Each difference is the first method minus the second.
COMPARISONS = (
    ("hybrid_f0_5", "tfidf_f0_5"),
    ("hybrid_f0_5", "minilm_f0_5"),
    ("minilm_f0_5", "tfidf_f0_5"),
    ("app_rule", "minilm_f0_5"),
)
BOOTSTRAP_SAMPLES = 10_000
BOOTSTRAP_SEED = 42

TEST_PAIRS = 1725
# Raw bytes of the prepared CSV. The final test can't run until both fingerprints are set.
TEST_SHA256: str | None = "e7af84dbcd962b2299bb68fd24ddf41ef8faf1b1213bae195394090a678a3dac"
# Canonical fingerprint of the loaded test table; set during integrity-only preparation.
TEST_DATA_SHA256: str | None = "e7af84dbcd962b2299bb68fd24ddf41ef8faf1b1213bae195394090a678a3dac"
VALIDATION_JSON_SHA256 = "441ff96470b6abe173af5912588342fae68bdc4a7ec9a1ec24d0b99f753a8839"
VALIDATION_CSV_SHA256 = "61031d5283f08e420d02c327074918fe441406119a96fdbe7830f91d151d76c1"
BASELINE_SHA256 = "7793f1a921affb58ba1887e4cbd05768d9fb1475af9cd15f18bdce9000dd7b29"

# ---------- Files ----------

TEST_DIR = DATA_DIR / "mrpc_final"  # kept away from train and validation
VALIDATION_NAME = "mrpc_validation.json"
BASELINE_NAME = "tfidf_baseline.json"
PROTOCOL_NAME = "mrpc_test_protocol.md"
RECORD_NAME = "mrpc_test_started.json"
RESULTS_NAME = "mrpc_test.json"
TEST_PREDICTIONS_NAME = "mrpc_test_predictions.csv"
ENGINE_DIR = Path(__file__).resolve().parents[1]
CODE_FILES = (
    "evaluation/final_mrpc_test.py", "evaluation/compare_methods.py", "evaluation/compare_seeds.py",
    "evaluation/metrics.py", "data/loaders.py", "config.py", "contracts.py", "similarity.py", "lexical.py",
    "embedder.py",
)


class CheckFailed(Exception):
    """A check in the protocol failed, so the evaluation stopped."""


def file_sha256(path: Path) -> str:
    """A fingerprint of a text file. Windows and Linux line endings give the same result."""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def raw_file_sha256(path: Path) -> str:
    """Fingerprint exact file bytes without normalizing line endings."""
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_saved_json(path: Path, expected_sha256: str) -> dict:
    """Read a saved results file. Raises CheckFailed if its content has changed."""
    content = json.loads(path.read_text(encoding="utf-8"))
    found = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if found != expected_sha256:
        raise CheckFailed(f"{path.name} has changed, so it can't be used.")
    return content


# ---------- Duplicates and overlap ----------

def loose(text: str) -> str:
    """Ignore capital letters, punctuation and spacing. If nothing is left, use the exact text."""
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())) or text.strip()


MATCHES = {"exact": str.strip, "loose": loose}


def _pairs(frame: pd.DataFrame, match) -> list[tuple[str, ...]]:
    """Each pair's sentences in alphabetical order, so swapped pairs count as the same."""
    return [tuple(sorted((match(a), match(b)))) for a, b in zip(frame["sentence1"], frame["sentence2"], strict=True)]


def _sentences(frame: pd.DataFrame, match) -> set[str]:
    return {sentence for pair in _pairs(frame, match) for sentence in pair}


def check_duplicates(frame: pd.DataFrame) -> dict:
    result = {}
    for name, match in MATCHES.items():
        labels = defaultdict(list)
        for pair, label in zip(_pairs(frame, match), frame["label"], strict=True):
            labels[pair].append(int(label))
        result[name] = {
            "repeated_pairs": sum(len(found) - 1 for found in labels.values()),
            "repeated_pairs_with_conflicting_labels": sum(len(set(found)) > 1 for found in labels.values()),
            "pairs_with_the_same_sentence_twice": sum(a == b for a, b in _pairs(frame, match)),
        }
    return result


def check_overlap(splits: dict[str, pd.DataFrame]) -> dict:
    return {
        f"{first}_{second}": {
            name: {
                "shared_pairs": len(set(_pairs(splits[first], match)) & set(_pairs(splits[second], match))),
                "shared_sentences": len(_sentences(splits[first], match) & _sentences(splits[second], match)),
            }
            for name, match in MATCHES.items()
        }
        for first, second in combinations(splits, 2)
    }


def shares_a_sentence(frame: pd.DataFrame, earlier: dict[str, pd.DataFrame]) -> np.ndarray:
    """True for each pair that shares a sentence (loose) with one of the earlier splits."""
    seen = set().union(*(_sentences(other, loose) for other in earlier.values()))
    return np.array([not seen.isdisjoint(pair) for pair in _pairs(frame, loose)], dtype=bool)


def sentence_groups(frame: pd.DataFrame) -> np.ndarray:
    """Give pairs that share a sentence (loose) the same group number, including through other pairs."""
    parents = list(range(len(frame)))

    def find(i: int) -> int:
        while parents[i] != i:
            i = parents[i]
        return i

    first_pair: dict[str, int] = {}
    for i, pair in enumerate(_pairs(frame, loose)):
        for sentence in pair:
            parents[find(i)] = find(first_pair.setdefault(sentence, i))
    return np.unique([find(i) for i in range(len(frame))], return_inverse=True)[1]


# ---------- Results ----------

def row_metrics(labels: np.ndarray, predictions: np.ndarray) -> dict:
    result = classification_metrics(labels, predictions)
    not_paraphrases = int((labels == 0).sum())
    result["false_positive_rate"] = result["false_positives"] / not_paraphrases if not_paraphrases else None
    return result


def all_results(labels: np.ndarray, predictions: dict[str, np.ndarray], scores: dict[str, np.ndarray]) -> dict | None:
    """Every method's metrics and ROC-AUC, or None if there are no pairs."""
    if not len(labels):
        return None
    both_classes = len(np.unique(labels)) == 2
    return {
        "metrics": {run: row_metrics(labels, predicted) for run, predicted in predictions.items()},
        # ROC-AUC doesn't depend on the threshold, so any value works here.
        "roc_auc": {
            **{m: metrics_at(s, labels, 0.5)["roc_auc"] if both_classes else None for m, s in scores.items()},
            "majority": 0.5,
        },
    }


def compare_with_bootstrap(
    labels: np.ndarray, predictions: dict[str, np.ndarray], groups: np.ndarray
) -> list[dict]:
    """Compare methods using 95% bootstrap ranges. Pairs in the same group are always drawn together."""
    group_count = int(groups.max()) + 1
    not_paraphrase = labels == 0

    def per_group(rows: np.ndarray) -> np.ndarray:
        return np.bincount(groups, weights=rows, minlength=group_count)

    runs = sorted({run for comparison in COMPARISONS for run in comparison})
    counts = {}
    for run in runs:
        flagged = predictions[run] == 1
        counts[run] = np.column_stack([
            per_group(flagged & ~not_paraphrase),  # TP
            per_group(flagged & not_paraphrase),  # FP
            per_group(~flagged & ~not_paraphrase),  # FN
            per_group(not_paraphrase),
        ])

    def measure(totals: np.ndarray) -> dict[str, np.ndarray]:
        tp, fp, fn, negatives = totals.T

        def divide(top: np.ndarray, bottom: np.ndarray) -> np.ndarray:
            return np.divide(top, bottom, out=np.zeros_like(top), where=bottom > 0)

        return {"f0_5": divide(1.25 * tp, 1.25 * tp + 0.25 * fn + fp), "false_positive_rate": divide(fp, negatives)}

    rng = np.random.default_rng(BOOTSTRAP_SEED)
    samples: dict[str, list[dict]] = {run: [] for run in runs}
    batch = 500  # uses less memory than drawing every sample together
    for start in range(0, BOOTSTRAP_SAMPLES, batch):
        size = min(batch, BOOTSTRAP_SAMPLES - start)
        # How many times each group was drawn. Every method uses the same samples.
        drawn = rng.multinomial(group_count, np.full(group_count, 1 / group_count), size=size)
        for run in runs:
            samples[run].append(measure(drawn @ counts[run]))

    actual = {run: measure(counts[run].sum(axis=0, keepdims=True)) for run in runs}
    results = []
    for first, second in COMPARISONS:
        row: dict = {"first": first, "second": second}
        for name in ("f0_5", "false_positive_rate"):
            differences = np.concatenate(
                [a[name] - b[name] for a, b in zip(samples[first], samples[second], strict=True)]
            )
            low, high = np.percentile(differences, [2.5, 97.5])
            row[name] = {
                "difference": float(actual[first][name][0] - actual[second][name][0]),
                "low": float(low),
                "high": float(high),
                "includes_0": bool(low <= 0 <= high),
            }
        results.append(row)
    return results


def analyse(
    train: pd.DataFrame, earlier: dict[str, pd.DataFrame], name: str, frame: pd.DataFrame, embedder: Embedder
) -> tuple[dict, pd.DataFrame]:
    """Evaluate one split with the fixed settings. Practice and the final test both use this code.

    `earlier` has the splits used before this one: train for practice, or train and validation for
    the final test. Returns the results, and a table of scores and predictions without sentences.
    """
    labels = frame["label"].to_numpy()
    # Despite its name, score_validation() works for any split. TF-IDF is only fitted on train.
    tfidf, minilm, app_lexical = score_validation(train, frame, embedder)

    predictions = {
        run: (combine(tfidf, minilm, weight) >= threshold).astype(int)
        for run, (weight, threshold) in SETTINGS.items()
    }
    app = app_labels(frame, minilm, np.full(len(labels), PARAPHRASE_THRESHOLD))
    predictions["app_rule"] = np.array([int(label != "Original") for label in app])
    majority = majority_baseline(train["label"].to_numpy(), labels)["majority_label"]
    predictions["majority"] = np.full(len(labels), majority)
    scores = {
        "tfidf": tfidf,
        "minilm": minilm,
        "hybrid": combine(tfidf, minilm, SETTINGS["hybrid_f0_5"][0]),
    }

    shared = shares_a_sentence(frame, earlier)
    kept = ~shared
    groups = sentence_groups(frame)
    result = {
        "split": name,
        "pairs": len(labels),
        "paraphrases": int((labels == 1).sum()),
        "not_paraphrases": int((labels == 0).sum()),
        "majority_label": int(majority),
        "all_pairs": all_results(labels, predictions, scores),
        "app_label_counts": app_rule_results(labels, app)["label_counts"],
        "duplicates": {split: check_duplicates(f) for split, f in {**earlier, name: frame}.items()},
        "overlap": check_overlap({**earlier, name: frame}),
        "without_shared_sentences": {
            "earlier_splits": list(earlier),
            "pairs_removed": int(shared.sum()),
            "pairs_left": int(kept.sum()),
            "paraphrases_left": int((labels[kept] == 1).sum()),
            "results": all_results(
                labels[kept],
                {run: predicted[kept] for run, predicted in predictions.items()},
                {method: values[kept] for method, values in scores.items()},
            ),
        },
        "bootstrap": {
            "samples": BOOTSTRAP_SAMPLES,
            "seed": BOOTSTRAP_SEED,
            "groups": int(groups.max()) + 1,
            "comparisons": compare_with_bootstrap(labels, predictions, groups),
        },
    }
    table = pd.DataFrame({
        "mrpc_idx": frame["idx"].to_numpy(),
        "label": labels,
        "tfidf_score": tfidf,
        "minilm_score": minilm,
        "app_lexical_score": app_lexical,
        **{run: predictions[run] for run in RUNS},
        "app_label": app,
        "shares_sentence_with_earlier_split": shared.astype(int),
    })
    return result, table


# ---------- Checks before the test ----------

def check_settings(saved: dict) -> None:
    """Raise CheckFailed unless the fixed settings match the saved results and the app's settings."""
    for run, fixed in SETTINGS.items():
        method, target = run.split("_", 1)
        chosen = saved["methods"][method][target]
        if (chosen["tfidf_weight"], chosen["threshold"]) != fixed:
            raise CheckFailed(f"The fixed settings for {run} don't match {VALIDATION_NAME}.")
    fixed_app = (EXACT_THRESHOLD, PARAPHRASE_THRESHOLD)
    rule = saved["app_rule"]
    if (rule["exact_threshold"], rule["paraphrase_threshold"]) != fixed_app or PROVISIONAL_EXACT != EXACT_THRESHOLD:
        raise CheckFailed("The fixed app thresholds don't match the saved results or compare_methods.py.")
    settings = get_settings()
    if (settings.similarity_exact_threshold, settings.similarity_paraphrase_threshold) != fixed_app:
        raise CheckFailed("The app's current thresholds aren't 0.80 and 0.74. Check the settings in .env.")
    if saved["model"] != {"name": EMBEDDING_MODEL, "revision": EMBEDDING_REVISION, "trained_by_us": False}:
        raise CheckFailed("The MiniLM version doesn't match the saved results.")


def load_checked(split: str, data_dir: Path) -> pd.DataFrame:
    """Load train or validation. Raises CheckFailed if its data has changed. Never downloads."""
    frame = load_mrpc(split, data_dir, auto_download=False)
    if data_sha256(frame) != DATASET_SHA256[split]:
        raise CheckFailed(f"The {split} data doesn't match its fingerprint.")
    return frame


def earlier_tfidf_results(train: pd.DataFrame, frame: pd.DataFrame) -> dict:
    """Calculate TF-IDF's results like tfidf_baseline.py did, so they can be compared exactly.

    That script didn't round the scores. Rounding can make two scores equal, which can slightly
    change ROC-AUC. This is only used for the comparison. All other results use rounded scores.
    """
    scorer = LexicalScorer().fit(list(train["sentence1"]) + list(train["sentence2"]))
    scores = scorer.score_pairs(list(frame["sentence1"]), list(frame["sentence2"]))
    return metrics_at(scores, frame["label"].to_numpy(), SETTINGS["tfidf_f1"][1])


def compare_practice(result: dict, table: pd.DataFrame, saved: dict, saved_table: pd.DataFrame) -> dict[str, bool]:
    """Compare practice with the saved validation results. Every value must be exactly the same."""
    metrics = result["all_pairs"]["metrics"]
    roc_auc = result["all_pairs"]["roc_auc"]

    def same_metrics(found: dict, expected: dict) -> bool:
        # The saved validation results don't include the false positive rate.
        return {key: value for key, value in found.items() if key != "false_positive_rate"} == expected

    checks = {f"metrics: {run}": same_metrics(metrics[run], original_metrics(saved, run, "same_pairs")) for run in RUNS}
    checks["metrics: majority"] = {
        **{key: value for key, value in metrics["majority"].items() if key != "false_positive_rate"},
        "roc_auc": roc_auc["majority"],
    } == saved["majority_baseline"]
    for method in ("tfidf", "minilm", "hybrid"):
        checks[f"ROC-AUC: {method}"] = roc_auc[method] == saved["methods"][method]["roc_auc"]
    checks["app label counts"] = result["app_label_counts"] == saved["app_rule"]["same_pairs"]["label_counts"]
    for column in ("mrpc_idx", "label", "tfidf_score", "minilm_score", "app_lexical_score"):
        checks[f"each pair: {column}"] = table[column].tolist() == saved_table[column].tolist()
    for run in RUNS:
        checks[f"each pair: {run}"] = table[run].tolist() == saved_table[f"{run}_same_pairs"].tolist()
    return checks


def practise(
    results_dir: Path, data_dir: Path, embedder: Embedder
) -> tuple[dict, dict[str, bool], pd.DataFrame, pd.DataFrame]:
    """Run the analysis on validation and compare it with the saved results. Saves nothing.

    Returns the results, the comparison, train and validation. It never loads the test data.
    """
    saved = read_saved_json(results_dir / VALIDATION_NAME, VALIDATION_JSON_SHA256)
    if file_sha256(results_dir / PREDICTIONS_NAME) != VALIDATION_CSV_SHA256:
        raise CheckFailed(f"{PREDICTIONS_NAME} has changed, so it can't be used.")
    baseline = read_saved_json(results_dir / BASELINE_NAME, BASELINE_SHA256)
    check_settings(saved)
    train, validation = load_checked("train", data_dir), load_checked("validation", data_dir)
    result, table = analyse(train, {"train": train}, "validation", validation, embedder)
    json.dumps(result, allow_nan=False)  # make sure the final results can be saved too
    # "round_trip" reads each saved score exactly.
    saved_table = pd.read_csv(results_dir / PREDICTIONS_NAME, float_precision="round_trip")
    checks = compare_practice(result, table, saved, saved_table)
    # The final test uses this same calculation to compare TF-IDF with its earlier test results.
    checks["earlier TF-IDF validation results"] = (
        earlier_tfidf_results(train, validation) == baseline["tfidf_validation"]
    )
    return result, checks, train, validation


# ---------- The final test ----------

def check_test_data(frame: pd.DataFrame) -> None:
    if list(frame.columns) != MRPC_COLUMNS:
        raise CheckFailed("The test data columns don't match the expected order.")
    if data_sha256(frame) != TEST_DATA_SHA256:
        raise CheckFailed("The loaded-table fingerprint doesn't match its approved value.")
    if len(frame) != TEST_PAIRS:
        raise CheckFailed(f"The test data has {len(frame)} pairs, not {TEST_PAIRS}.")
    text = frame[["sentence1", "sentence2"]]
    if frame.isna().any().any() or text.apply(lambda column: column.astype(str).str.strip().eq("")).any().any():
        raise CheckFailed("The test data has missing values.")
    if frame["idx"].duplicated().any():
        raise CheckFailed("The test data has repeated IDs.")
    if set(frame["label"]) != {0, 1}:
        raise CheckFailed("The test labels must be 0 and 1, and both must be present.")


def compare_baseline(saved: dict, splits: dict[str, pd.DataFrame], result: dict) -> dict:
    """Compare the test with the earlier saved TF-IDF results. Nothing is changed if they don't match."""
    row, roc_auc = result["all_pairs"]["metrics"]["majority"], result["all_pairs"]["roc_auc"]["majority"]
    found = {
        "sizes": {split: len(frame) for split, frame in splits.items()},
        "leakage": check_split_leakage(splits),
        "majority_baseline_test": {
            "majority_label": result["majority_label"],
            "accuracy": row["accuracy"],
            "f1": row["f1"],
            "roc_auc": roc_auc,
        },
        "tfidf_test": earlier_tfidf_results(splits["train"], splits["test"]),
    }
    checks = {
        name: {"matches": value == saved[name], "saved": saved[name], "found": value} for name, value in found.items()
    }
    return {"all_match": all(check["matches"] for check in checks.values()), "checks": checks}


def notes() -> list[str]:
    return [
        "This is a binary test: paraphrase or not. MRPC has no Exact, Paraphrase and Original labels, so the app's "
        "label counts don't show whether its labels are correct. This test doesn't validate Exact or its threshold.",
        "MRPC is news text. These results don't show how well the app detects plagiarism, or how often students "
        "would be wrongly flagged.",
        "Each pair has only one possible match, so this tests the app's label rule and not the whole app.",
        "TF-IDF and the majority baseline had been run on this test set twice before. MiniLM, Hybrid and the app "
        "rule hadn't. Some TF-IDF test results had been seen during planning, so we don't claim that all our "
        "planning was blind.",
        "The settings were chosen on GLUE's validation split, except Exact 0.80, which is a provisional design "
        "choice. No setting was chosen using test labels.",
        "Some sentences appear in more than one split or pair. See the duplicate and overlap checks, and the "
        "results without shared sentences.",
        "TF-IDF's test results are compared with the earlier ones using unrounded scores, as before. All other "
        "results use rounded scores, so their ROC-AUC can be very slightly different.",
        "The bootstrap ranges don't include the uncertainty from choosing the settings, and aren't adjusted for "
        "making several comparisons. If a range includes 0, this test doesn't show a clear difference.",
    ]


def run_final_test(results_dir: Path, data_dir: Path, test_dir: Path, embedder: Embedder) -> dict:
    """Run the final test once, after every check in the protocol has passed.

    There are no default folders, so tests can't use the real ones by accident.
    """
    if TEST_SHA256 is None or TEST_DATA_SHA256 is None:
        raise CheckFailed("The test file and loaded-table fingerprints haven't both been prepared.")
    record_path = results_dir / RECORD_NAME
    results_path, predictions_path = results_dir / RESULTS_NAME, results_dir / TEST_PREDICTIONS_NAME
    for path in (record_path, results_path, predictions_path):
        if path.exists():
            raise CheckFailed(f"{path.name} already exists. The test may have been run before, so don't run it again.")
    protocol_path = results_dir / PROTOCOL_NAME
    if not protocol_path.is_file():
        raise CheckFailed(f"{PROTOCOL_NAME} is missing.")
    test_path = test_dir / "test.csv"
    if not test_path.is_file():  # this doesn't open the file
        raise CheckFailed("The test file is missing.")
    if raw_file_sha256(test_path) != TEST_SHA256:
        raise CheckFailed("The raw test CSV doesn't match its approved file fingerprint.")
    baseline = read_saved_json(results_dir / BASELINE_NAME, BASELINE_SHA256)

    _, practice, train, validation = practise(results_dir, data_dir, embedder)
    different = [name for name, matches in practice.items() if not matches]
    if different:
        raise CheckFailed(f"Practice doesn't match the saved validation results: {', '.join(different)}")

    test = load_mrpc("test", test_dir, auto_download=False)
    check_test_data(test)

    record = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "note": "The test data passed both fingerprints and integrity checks before this record. Count the test "
        "as started, even if there are no results. Don't run it again without approval, and report every run.",
        "protocol_sha256": file_sha256(protocol_path),
        "test_csv_sha256": TEST_SHA256,
        "test_data_sha256": TEST_DATA_SHA256,
        "code_sha256": {name: file_sha256(ENGINE_DIR / name) for name in CODE_FILES},
        "settings": {
            "weights_and_thresholds": {run: list(setting) for run, setting in SETTINGS.items()},
            "app_exact": EXACT_THRESHOLD,
            "app_paraphrase": PARAPHRASE_THRESHOLD,
        },
        "environment": {"python": platform.python_version(), **{name: version(name) for name in PACKAGES}},
    }
    with record_path.open("x", encoding="utf-8", newline="\n") as file:  # "x" fails if the file exists
        file.write(json.dumps(record, indent=2) + "\n")

    try:
        splits = {"train": train, "validation": validation}
        return _test_once(record, baseline, splits, test, embedder, results_path, predictions_path)
    except BaseException:  # also covers Ctrl+C
        print(f"The test stopped after {RECORD_NAME} was saved, so it counts as started.", file=sys.stderr)
        print("Don't run it again without approval.", file=sys.stderr)
        raise


def _test_once(
    record: dict,
    baseline: dict,
    splits: dict[str, pd.DataFrame],
    test: pd.DataFrame,
    embedder: Embedder,
    results_path: Path,
    predictions_path: Path,
) -> dict:
    """Analyse the already-validated test table and save the results."""
    result, table = analyse(splits["train"], splits, "test", test, embedder)
    output = {
        "notes": notes(),
        "run_record": record,
        "dataset": {
            "name": "MRPC (nyu-mll/glue)",
            "revision": DATASET_REVISION,
            "data_sha256": {**DATASET_SHA256, "test": TEST_DATA_SHA256},
            "test_csv_sha256": TEST_SHA256,
        },
        "model": {"name": EMBEDDING_MODEL, "revision": EMBEDDING_REVISION, "trained_by_us": False},
        "main_results": list(MAIN_RUNS),
        "practice_matched_exactly": True,  # otherwise the test wouldn't have started
        "earlier_tfidf_results": compare_baseline(baseline, {**splits, "test": test}, result),
        "results": result,
    }
    files = {
        results_path: json.dumps(output, indent=2, allow_nan=False) + "\n",
        predictions_path: table.to_csv(index=False, lineterminator="\n"),
    }
    for path, text in files.items():
        with path.open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)
    return output


# ---------- Command line ----------

def print_results(result: dict) -> None:
    print(f"\n{result['split']}: {result['pairs']} pairs (binary: paraphrase or not)")
    print("| Method | Precision | Recall | F1 | F0.5 | Accuracy | TP | FP | FN | TN | False positive rate |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for run, row in result["all_pairs"]["metrics"].items():
        c = row["confusion_matrix"]
        numbers = " | ".join(f"{row[key]:.3f}" for key in ("precision", "recall", "f1", "f0_5", "accuracy"))
        rate = "-" if row["false_positive_rate"] is None else f"{row['false_positive_rate']:.1%}"
        print(f"| {run} | {numbers} | {c['tp']} | {c['fp']} | {c['fn']} | {c['tn']} | {rate} |")
    print("ROC-AUC:", result["all_pairs"]["roc_auc"])
    print("App labels used (this doesn't show whether they're correct):", result["app_label_counts"])

    print("\nDuplicates and overlap:")
    for name, counts in {**result["duplicates"], **result["overlap"]}.items():
        print(f"  {name}: {counts}")
    without = result["without_shared_sentences"]
    print(f"Without shared sentences: {without['pairs_left']} pairs left, {without['pairs_removed']} removed")
    for run, row in (without["results"] or {"metrics": {}})["metrics"].items():
        print(f"  {run}: precision {row['precision']:.3f}, F0.5 {row['f0_5']:.3f}, "
              f"false positives {row['false_positives']}")

    bootstrap = result["bootstrap"]
    print(f"\nDifferences with 95% bootstrap ranges ({bootstrap['groups']} groups, {bootstrap['samples']} samples):")
    for row in bootstrap["comparisons"]:
        for name in ("f0_5", "false_positive_rate"):
            d = row[name]
            print(f"  {row['first']} - {row['second']}, {name}: {d['difference']:+.3f} "
                  f"({d['low']:+.3f} to {d['high']:+.3f}){', includes 0' if d['includes_0'] else ''}")


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Practise on MRPC validation, or run the final test once.")
    parser.add_argument("--final-test", action="store_true", help="run the real test once (needs approval)")
    final = parser.parse_args(arguments).final_test
    try:
        if final:
            output = run_final_test(RESULTS_DIR, MRPC_DIR, TEST_DIR, get_embedder())
            print_results(output["results"])
            if not output["earlier_tfidf_results"]["all_match"]:
                print("WARNING: these results don't match the earlier TF-IDF results. Report this.", file=sys.stderr)
            print(f"\nSaved {RESULTS_NAME} and {TEST_PREDICTIONS_NAME} in {RESULTS_DIR}")
            return 0

        result, checks, _, _ = practise(RESULTS_DIR, MRPC_DIR, get_embedder())
    except (CheckFailed, EmbeddingError, OSError, ValueError) as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1

    print("PRACTICE ONLY: the test data wasn't loaded and nothing was saved. The settings were chosen on these")
    print("same pairs, so this only checks the code. It doesn't give a new measure of accuracy.")
    print_results(result)
    print("\nComparison with the saved validation results:")
    for name, matches in checks.items():
        print(f"  {'same' if matches else 'DIFFERENT'}: {name}")
    print(f"{sum(checks.values())} of {len(checks)} match exactly")
    if not all(checks.values()):
        print("Stopped: find out why they're different. Don't change the settings to match.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
