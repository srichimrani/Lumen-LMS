"""Runs Clough answers through the real pipeline: DOCX, Module A, MiniLM, ChromaDB and Module C.

Clough labels whole answers (non, heavy, light or cut), not sentences. So this measures whether a
whole answer is flagged, and can't show whether a sentence's Exact or Paraphrase label is correct.

It only checks tasks A and B (development). Tasks C-E are kept for the final run. They still aren't
fully unseen, because the earlier cleaning experiment (clough_ablation.py) used labelled answers
from every task. Answers are compared with all five source texts, not with other students' answers.

Question files (question_task[a-e].txt) are optional. They're never checked as answers. Module A
uses them to remove the assignment question from each answer.

Run from the backend folder, with the thresholds to use:
python -m app.engine.evaluation.clough_end_to_end --exact <value> --paraphrase <value>
"""
from __future__ import annotations

import argparse
import gc
import json
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
from docx import Document

from ..aggregate import create_report
from ..config import EMBEDDING_MODEL, EMBEDDING_REVISION, RESULTS_DIR
from ..data.loaders import CLOUGH_CATEGORIES, CLOUGH_DIR, load_clough_pairs, load_clough_sources
from ..embedder import Embedder, EmbeddingError, get_embedder
from ..extractor import ExtractionError
from ..retrieval import index_submission, run_check
from ..similarity import Thresholds
from ..vectorstore import VectorStore, VectorStoreError
from .metrics import best_fbeta_threshold, classification_metrics, metrics_at

ALL_TASKS = ("a", "b", "c", "d", "e")
DEVELOPMENT_TASKS = ("a", "b")
OUTPUT_NAME = "clough_development.json"

# The loader's pattern for answer files also matches question files.
QUESTION_RE = re.compile(r"question_task[a-e]\.txt", re.I)
TASK_FILE_RE = re.compile(r"task[a-e]\.txt$", re.I)  # answers, source texts and questions

NOTES = [
    "These are development results for tasks A and B. They aren't test results.",
    "Clough labels whole answers, not sentences. The Exact and Paraphrase counts show which labels were used. "
    "They don't show whether the labels were correct.",
    "The document threshold was chosen and measured using the same answers, so its results look better than "
    "they should.",
    "The Exact and Paraphrase thresholds were set when the script was run. Clough can't show whether they're "
    "right for individual sentences.",
    "Clough isn't fully unseen: an earlier experiment used labelled answers from every task, including C-E.",
    "Answers were only compared with the source texts, not with other students' answers. These results don't "
    "show how often classmates would be wrongly flagged.",
]
ZERO_THRESHOLD_WARNING = (
    "The document threshold is 0%, so every answer is flagged, even answers with no similar sentences. Don't use it."
)


def save_docx(text: str, path: Path) -> Path:
    """Save each line as a Word paragraph, so Module A reads the same lines back."""
    document = Document()
    for line in text.splitlines():
        # Word files can't contain control characters.
        document.add_paragraph("".join(c if c.isprintable() else " " for c in line))
    document.save(str(path))
    return path


def check_files(directory: Path) -> None:
    """Raise ValueError if a source text is missing, or if a file name is used more than once.

    Otherwise, answers would be compared with too few source texts, duplicate answers would be
    counted twice, and duplicate sources or questions would be ignored without a warning.
    """
    names = Counter(path.name.lower() for path in Path(directory).rglob("*.txt"))
    missing = [f"orig_task{task}.txt" for task in ALL_TASKS if f"orig_task{task}.txt" not in names]
    if missing:
        raise ValueError(f"These source texts are missing: {', '.join(missing)}")
    duplicates = sorted(name for name, count in names.items() if count > 1 and TASK_FILE_RE.search(name))
    if duplicates:
        raise ValueError(f"These files appear more than once: {', '.join(duplicates)}")


def development_answers(directory: Path) -> pd.DataFrame:
    """Return the labelled task A and B answers. Raises ValueError if they can't be evaluated."""
    answers = load_clough_pairs(directory)
    check_files(directory)
    # Each answer's question has already been added as `question_text`.
    is_question = answers["file"].map(lambda name: QUESTION_RE.fullmatch(name) is not None).astype(bool)
    answers = answers[~is_question & answers["task"].isin(DEVELOPMENT_TASKS)].reset_index(drop=True)
    unlabelled = answers.loc[answers["category"].isna(), "file"].tolist()
    if unlabelled:
        raise ValueError(f"These answers have no category: {', '.join(unlabelled)}")
    missing = [
        f"{task}/{category}"
        for task in DEVELOPMENT_TASKS
        for category in CLOUGH_CATEGORIES
        if not ((answers["task"] == task) & (answers["category"] == category)).any()
    ]
    if missing:
        raise ValueError(f"These tasks and categories have no answers: {', '.join(missing)}")
    return answers


def check_answers(
    directory: Path, thresholds: Thresholds, embedder: Embedder, store: VectorStore, work_dir: Path
) -> pd.DataFrame:
    """Check each development answer against all the source texts. Returns one row per answer."""
    answers = development_answers(directory)
    sources = load_clough_sources(directory)
    for task, text in sources.items():
        path = save_docx(text, work_dir / f"source_{task}.docx")
        if not index_submission(path, "source", task, None, None, f"source_{task}", "clough", embedder, store):
            raise ValueError(f"orig_task{task}.txt has no sentences left to compare with")

    rows = []
    for answer in answers.itertuples():
        name = Path(answer.file).stem
        path = save_docx(answer.text, work_dir / f"{name}.docx")
        matches = run_check(path, name, answer.task, answer.question_text, None, sources, embedder, store)
        report = create_report(matches, thresholds)
        labels = [sentence["label"] for sentence in report["sentences"]]
        rows.append(
            {
                "task": answer.task,
                "category": answer.category,
                "is_plagiarised": int(answer.is_plagiarised),
                "has_question": bool(answer.question_text),
                "similar_pct": report["similar_pct"],
                "sentences": len(labels),
                "exact": labels.count("Exact"),
                "paraphrase": labels.count("Paraphrase"),
            }
        )
    return pd.DataFrame(rows)


def summarise(rows: pd.DataFrame, thresholds: Thresholds) -> dict:
    labels = rows["is_plagiarised"].to_numpy()
    # Whole answers are flagged by their similar percentage, as a number from 0 to 1.
    scores = np.round(rows["similar_pct"].to_numpy() / 100, 6)
    document_threshold = best_fbeta_threshold(scores, labels, beta=0.5)
    by_category = {}
    for category in CLOUGH_CATEGORIES:
        group = rows[rows["category"] == category]
        sentences = int(group["sentences"].sum())
        exact, paraphrase = int(group["exact"].sum()), int(group["paraphrase"].sum())
        by_category[category] = {
            "answers": len(group),
            "mean_similar_pct": round(float(group["similar_pct"].mean()), 1),
            "sentences": sentences,
            # These counts show which labels were used, not whether they were correct.
            "exact": exact,
            "paraphrase": paraphrase,
            "flagged_share": (exact + paraphrase) / sentences if sentences else 0.0,
        }
    return {
        "notes": NOTES,
        "warnings": [ZERO_THRESHOLD_WARNING] if document_threshold == 0 else [],
        "tasks": list(DEVELOPMENT_TASKS),
        "sources_compared": list(ALL_TASKS),
        "tasks_with_a_question": sorted(set(rows.loc[rows["has_question"], "task"])),
        "model": {"name": EMBEDDING_MODEL, "revision": EMBEDDING_REVISION, "trained_by_us": False},
        "exact_threshold": thresholds.exact,
        "paraphrase_threshold": thresholds.paraphrase,
        "by_category": by_category,
        # Chosen and measured on the same answers, so these results look better than they should.
        "document_threshold_pct": round(document_threshold * 100, 1),
        "document_metrics": classification_metrics(labels, (scores >= document_threshold).astype(int)),
        "document_roc_auc": metrics_at(scores, labels, document_threshold)["roc_auc"],
    }


def run(output: Path, directory: Path, thresholds: Thresholds, embedder: Embedder, store: VectorStore) -> dict:
    """Run the development check and save it to a new file. Existing results are never overwritten."""
    if output.exists():  # check first, because the pipeline is slow
        raise FileExistsError(f"{output} already exists. Move or rename it before running this again.")
    with tempfile.TemporaryDirectory() as folder:
        rows = check_answers(directory, thresholds, embedder, store, Path(folder))
    result = summarise(rows, thresholds)
    text = json.dumps(result, indent=2, allow_nan=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as file:  # "x" fails if the file exists
        file.write(text + "\n")
    return result


def run_with_temporary_store(output: Path, directory: Path, thresholds: Thresholds, embedder: Embedder) -> dict:
    """Use a temporary vector database, so the app's real one is never used."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        store = VectorStore(Path(folder) / "chroma")
        try:
            return run(output, directory, thresholds, embedder, store)
        finally:
            # Windows can't delete open files, so make ChromaDB close them first.
            from chromadb.api.shared_system_client import SharedSystemClient

            del store
            SharedSystemClient.clear_system_cache()
            gc.collect()


def main() -> int:
    parser = argparse.ArgumentParser(description="Check Clough's development answers (tasks A and B).")
    parser.add_argument("--dir", type=Path, default=CLOUGH_DIR)
    parser.add_argument("--exact", type=float, required=True, help="Exact threshold, from 0 to 1")
    parser.add_argument("--paraphrase", type=float, required=True, help="Paraphrase threshold, from 0 to 1")
    args = parser.parse_args()
    output = RESULTS_DIR / OUTPUT_NAME
    try:
        thresholds = Thresholds(args.exact, args.paraphrase)
        result = run_with_temporary_store(output, args.dir, thresholds, get_embedder())
    except (EmbeddingError, ExtractionError, VectorStoreError, OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    for warning in result["warnings"]:
        print(f"Warning: {warning}", file=sys.stderr)
    print(f"\nSaved to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
