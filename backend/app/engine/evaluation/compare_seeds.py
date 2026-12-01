"""Repeats the MRPC cross-validation with 30 other seeds, to see how much the results depend on the seed.

compare_methods.py only uses seed 42. A review found that this seed gave TF-IDF an unusually good
F0.5 and MiniLM an unusually bad one. This script uses seeds 0-29 and reports all of them, so
nobody can choose the seed with the best result.

All the seeds use the same validation pairs. They show how much the results depend on how the
pairs are split, but they aren't 30 independent tests and don't prove that one method is better.

It only loads the train and validation splits, and never loads the test split. It doesn't choose
or change any of the app's thresholds. It needs the results of compare_methods.py, checks that it
can reproduce them, and never changes them. It saves two new files:
- mrpc_validation_seeds.json: the results for every seed and how to reproduce them
- mrpc_validation_predictions.csv: every validation pair's scores and predictions, but no sentences

Run from the backend folder: python -m app.engine.evaluation.compare_seeds
"""
from __future__ import annotations

import hashlib
import json
import platform
import sys
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

from ..config import EMBEDDING_MODEL, EMBEDDING_REVISION, RESULTS_DIR
from ..data.loaders import MRPC_DIR, load_mrpc
from ..embedder import Embedder, EmbeddingError, get_embedder
from .compare_methods import (
    BETAS,
    FOLDS,
    METHODS,
    PROVISIONAL_EXACT,
    SEED,
    app_labels,
    combine,
    cross_validate,
    score_validation,
)
from .compare_methods import OUTPUT_NAME as ORIGINAL_NAME
from .metrics import classification_metrics

SEEDS = tuple(range(30))
SEEDS_NAME = "mrpc_validation_seeds.json"
PREDICTIONS_NAME = "mrpc_validation_predictions.csv"
METRICS = ("precision", "recall", "f1", "f0_5", "accuracy", "false_positives", "false_negatives")
PACKAGES = ("numpy", "pandas", "scikit-learn", "sentence-transformers", "torch", "transformers")

# The dataset version used for the saved results, and fingerprints of its data (see data_sha256).
DATASET_REVISION = "bcdcba79d07bc864c1c254ccfcedcce55bcc9a8c"
DATASET_SHA256 = {
    "train": "50b7055ad68f32806a6b572c84e5800102f98ce846913e820b67107168203769",
    "validation": "a51d1281dfe1d15cb3fa1e6e4b3cc3ca4df4f07d8eab36d9f49c79588e5586b8",
}


def data_sha256(frame: pd.DataFrame) -> str:
    """A fingerprint of the data. Windows and Linux line endings give the same result."""
    return hashlib.sha256(frame.to_csv(index=False, lineterminator="\n").encode()).hexdigest()


def run_seed(
    validation: pd.DataFrame, labels: np.ndarray, tfidf: np.ndarray, minilm: np.ndarray, seed: int
) -> dict[str, dict]:
    """Cross-validate every method with one seed. Returns each one's fold settings and predictions."""
    runs = {}
    for name, weights in METHODS.items():
        for target, beta in BETAS.items():
            predictions, thresholds, folds = cross_validate(tfidf, minilm, labels, weights, beta, seed)
            runs[f"{name}_{target}"] = {"folds": folds, "predictions": predictions}
            if (name, target) == ("minilm", "f0_5"):  # the app uses these thresholds for Paraphrase
                app = app_labels(validation, minilm, thresholds)
                app_run = {"folds": folds, "predictions": np.array([int(label != "Original") for label in app])}
    return {**runs, "app_rule": app_run}


def same_pair_predictions(
    original: dict, validation: pd.DataFrame, tfidf: np.ndarray, minilm: np.ndarray
) -> dict[str, np.ndarray]:
    """Predict every pair using the original overall settings, which were chosen on the same pairs."""
    predictions = {}
    for name in METHODS:
        for target in BETAS:
            chosen = original["methods"][name][target]
            scores = combine(tfidf, minilm, chosen["tfidf_weight"])
            predictions[f"{name}_{target}"] = (scores >= chosen["threshold"]).astype(int)
    paraphrase = np.full(len(validation), original["app_rule"]["paraphrase_threshold"])
    app = app_labels(validation, minilm, paraphrase)
    predictions["app_rule"] = np.array([int(label != "Original") for label in app])
    return predictions


def original_metrics(original: dict, run: str, section: str) -> dict:
    if run == "app_rule":
        return original["app_rule"][section]["metrics"]
    name, target = run.split("_", 1)
    return original["methods"][name][target][section]


def check_original(
    original: dict, labels: np.ndarray, same_pairs: dict[str, np.ndarray], seed_42: dict[str, dict]
) -> None:
    """Raise ValueError unless these predictions give exactly the original results."""
    if original["app_rule"]["exact_threshold"] != PROVISIONAL_EXACT:
        raise ValueError(f"{ORIGINAL_NAME} used a different Exact threshold.")
    for run in seed_42:
        for section, predictions in (
            ("same_pairs", same_pairs[run]),
            ("cross_validation", seed_42[run]["predictions"]),
        ):
            if classification_metrics(labels, predictions) != original_metrics(original, run, section):
                raise ValueError(f"The {section} results for {run} don't match {ORIGINAL_NAME}. Nothing was saved.")


def spread(values: list[float]) -> dict[str, float]:
    return {"min": float(min(values)), "median": float(np.median(values)), "max": float(max(values))}


def summarise(results: list[dict], not_paraphrases: int) -> dict:
    """Return each metric's lowest, middle and highest result across the seeds."""
    summary = {metric: spread([r["metrics"][metric] for r in results]) for metric in METRICS}
    # The share of non-paraphrases that were wrongly flagged
    summary["false_positive_rate"] = spread([r["metrics"]["false_positives"] / not_paraphrases for r in results])
    summary["fold_thresholds"] = spread([fold["threshold"] for r in results for fold in r["folds"]])
    return summary


def compare_f0_5(per_seed: dict[str, list[dict]]) -> dict:
    """Count how many seeds each method did better with, using F0.5."""

    def f0_5(run: str) -> np.ndarray:
        return np.array([r["metrics"]["f0_5"] for r in per_seed[run]])

    tfidf, minilm, hybrid = f0_5("tfidf_f0_5"), f0_5("minilm_f0_5"), f0_5("hybrid_f0_5")
    return {
        "minilm_beats_tfidf": int((minilm > tfidf).sum()),
        "tfidf_beats_minilm": int((tfidf > minilm).sum()),
        "hybrid_beats_both": int((hybrid > np.maximum(tfidf, minilm)).sum()),
        # Is it better to choose MiniLM's threshold by F0.5 instead of F1?
        "minilm_f0_5_threshold_beats_f1_threshold": int((minilm > f0_5("minilm_f1")).sum()),
        "minilm_f1_threshold_beats_f0_5_threshold": int((f0_5("minilm_f1") > minilm).sum()),
    }


def count_original_errors(original: dict, table: pd.DataFrame) -> list[dict]:
    """Count how many seeds also got each of the original MiniLM errors wrong."""
    wrong_seeds = table.set_index("mrpc_idx")["minilm_f0_5_wrong_seeds"]
    return [
        {"mrpc_idx": error["mrpc_idx"], "wrong_seeds": int(wrong_seeds[error["mrpc_idx"]])}
        for error in original["errors"]
    ]


def notes(pairs: int) -> list[str]:
    return [
        f"All the seeds use the same {pairs} validation pairs. They show how much the results depend on "
        "how the pairs are split. They aren't independent tests, and don't prove that one method is better.",
        f"Seed {SEED} was chosen before any results were seen. Seeds {SEEDS[0]}-{SEEDS[-1]} were added after a "
        "review of those results. Every seed is reported, so don't report only the best one.",
        "No MRPC test data was used, and these results didn't choose or change any of the app's thresholds.",
        "TF-IDF had already been run on MRPC's test data before this work, so it's not untouched for TF-IDF.",
        "Same-pair results look better than they should, because the same pairs were used to choose the "
        "settings. The Hybrid's ROC-AUC does too, because its weight was chosen using these pairs.",
        "Some sentences appear in more than one validation pair, so the folds aren't completely independent. "
        "Some also appear in train, but TF-IDF never uses the train labels.",
        "MRPC labels only say whether a pair is a paraphrase. They can't show whether the app's Exact, "
        "Paraphrase and Original labels are correct, and they can't validate the Exact threshold.",
        "MRPC is news text. Its false positive rate doesn't show how often students would be wrongly flagged.",
    ]


def evaluate(
    train: pd.DataFrame, validation: pd.DataFrame, original: dict, embedder: Embedder
) -> tuple[dict, pd.DataFrame]:
    """Return the results for every seed, and a table of each pair's scores and predictions."""
    labels = validation["label"].to_numpy()
    tfidf, minilm, app_lexical = score_validation(train, validation, embedder)

    same_pairs = same_pair_predictions(original, validation, tfidf, minilm)
    seed_42 = run_seed(validation, labels, tfidf, minilm, SEED)
    check_original(original, labels, same_pairs, seed_42)  # check first, because the other seeds are slow

    seed_runs = [run_seed(validation, labels, tfidf, minilm, seed) for seed in SEEDS]
    per_seed = {
        run: [
            {
                "seed": seed,
                "metrics": classification_metrics(labels, runs[run]["predictions"]),
                "folds": runs[run]["folds"],
                # One digit for each pair, in the same order as the CSV's rows. 1 means flagged.
                "predictions": "".join(map(str, runs[run]["predictions"])),
            }
            for seed, runs in zip(SEEDS, seed_runs, strict=True)
        ]
        for run in seed_42
    }
    wrong = {run: sum((runs[run]["predictions"] != labels).astype(int) for runs in seed_runs) for run in seed_42}

    columns = {
        "mrpc_idx": validation["idx"],
        "label": labels,
        "tfidf_score": tfidf,
        "minilm_score": minilm,
        "app_lexical_score": app_lexical,
    }
    for run in seed_42:
        columns[f"{run}_same_pairs"] = same_pairs[run]
        columns[f"{run}_seed_{SEED}"] = seed_42[run]["predictions"]
        columns[f"{run}_wrong_seeds"] = wrong[run]
    table = pd.DataFrame(columns)

    hashes = {"train": data_sha256(train), "validation": data_sha256(validation)}
    not_paraphrases = int((labels == 0).sum())
    result = {
        "notes": notes(len(labels)),
        "dataset": {
            "name": "MRPC (nyu-mll/glue)",
            "revision": DATASET_REVISION if hashes == DATASET_SHA256 else "unknown",
            "splits_used": ["train", "validation"],
            "train_pairs": len(train),
            "validation_pairs": len(labels),
            "validation_paraphrases": int(labels.sum()),
            "data_sha256": hashes,
        },
        "model": {"name": EMBEDDING_MODEL, "revision": EMBEDDING_REVISION, "trained_by_us": False},
        "environment": {"python": platform.python_version(), **{name: version(name) for name in PACKAGES}},
        "method": {
            "seeds": list(SEEDS),
            "original_seed": SEED,
            "folds": FOLDS,
            "hybrid_tfidf_weights": METHODS["hybrid"],
        },
        "provisional_thresholds": {
            "exact": PROVISIONAL_EXACT,
            "paraphrase": original["app_rule"]["paraphrase_threshold"],
            "changed_by_this_script": False,
        },
        "roc_auc_all_pairs": {name: original["methods"][name]["roc_auc"] for name in METHODS},
        "original_seed_results": {run: original_metrics(original, run, "cross_validation") for run in seed_42},
        "summary": {run: summarise(results, not_paraphrases) for run, results in per_seed.items()},
        "f0_5_comparison_seed_counts": compare_f0_5(per_seed),
        "original_errors": count_original_errors(original, table),
        "per_seed": per_seed,
    }
    return result, table


def run(results_dir: Path, data_dir: Path = MRPC_DIR, embedder: Embedder | None = None) -> dict:
    """Run every seed and save two new files. Existing results are never overwritten."""
    seeds_path, predictions_path = results_dir / SEEDS_NAME, results_dir / PREDICTIONS_NAME
    for path in (seeds_path, predictions_path):  # check first, because this is slow
        if path.exists():
            raise FileExistsError(f"{path} already exists. Move or rename it before running this again.")
    original_bytes = (results_dir / ORIGINAL_NAME).read_bytes()
    # Never download here, because the downloader also prepares the test split.
    train, validation = (load_mrpc(split, data_dir, auto_download=False) for split in ("train", "validation"))
    result, table = evaluate(train, validation, json.loads(original_bytes), embedder or get_embedder())
    result["original_results"] = {"file": ORIGINAL_NAME, "sha256": hashlib.sha256(original_bytes).hexdigest()}

    outputs = {
        seeds_path: json.dumps(result, indent=2, allow_nan=False) + "\n",
        predictions_path: table.to_csv(index=False, lineterminator="\n"),
    }
    for path, text in outputs.items():
        with path.open("x", encoding="utf-8", newline="\n") as file:  # "x" fails if the file exists
            file.write(text)
    return result


def print_summary(result: dict) -> None:
    print("Cross-validation results across the seeds: median (lowest-highest)")
    print("| Method | F0.5 | Precision | Recall | False positives | False negatives |")
    print("|---|---|---|---|---|---|")
    for name, summary in result["summary"].items():
        cells = [
            "{median:.3f} ({min:.3f}-{max:.3f})".format(**summary[metric]) for metric in ("f0_5", "precision", "recall")
        ]
        cells += ["{median:g} ({min:g}-{max:g})".format(**summary[m]) for m in ("false_positives", "false_negatives")]
        print(f"| {name} | {' | '.join(cells)} |")
    print("\nF0.5 comparison (number of seeds):", result["f0_5_comparison_seed_counts"])
    print("Original errors (number of seeds that also got them wrong):")
    print({error["mrpc_idx"]: error["wrong_seeds"] for error in result["original_errors"]})


def main() -> int:
    try:
        result = run(RESULTS_DIR)
    except (EmbeddingError, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print_summary(result)
    print(f"\nSaved {SEEDS_NAME} and {PREDICTIONS_NAME} in {RESULTS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
