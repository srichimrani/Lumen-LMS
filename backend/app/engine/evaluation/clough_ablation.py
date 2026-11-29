from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

from ..config import RESULTS_DIR
from ..data.loaders import CLOUGH_DIR, load_clough_pairs
from ..lexical import LexicalScorer
from ..preprocess import RAW_OPTIONS, CleaningOptions, preprocess_sentences

CONDITIONS = {
    "no cleaning": RAW_OPTIONS,
    "cleaning, MIN_WORDS=3": CleaningOptions(min_words=3),
    "cleaning, MIN_WORDS=5": CleaningOptions(min_words=5),
    "cleaning, MIN_WORDS=8": CleaningOptions(min_words=8),
}


def flagged_count(answer: list[str], source: list[str], threshold: float) -> int:
    if not answer or not source:
        return 0
    scores = LexicalScorer().score_matrix(answer, source).max(axis=1)
    return int((scores >= threshold).sum())


def run(directory: Path = CLOUGH_DIR, threshold: float = 0.8) -> pd.DataFrame:
    pairs = load_clough_pairs(directory)
    pairs = pairs.dropna(subset=["is_plagiarised"]).reset_index(drop=True)
    rows = []
    for name, options in CONDITIONS.items():
        stats = {0: {"flagged": 0, "total": 0, "docs": 0, "docs_flagged": 0},
                 1: {"flagged": 0, "total": 0, "docs": 0, "docs_flagged": 0}}
        for record in pairs.itertuples():
            answer = preprocess_sentences(record.text, record.question_text, options)
            source = preprocess_sentences(record.source_text, None, options)
            flagged = flagged_count(answer, source, threshold)
            bucket = stats[int(record.is_plagiarised)]
            bucket["flagged"] += flagged
            bucket["total"] += len(answer)
            bucket["docs"] += 1
            bucket["docs_flagged"] += int(flagged > 0)
        original = stats[0]
        copied = stats[1]
        rows.append(
            {
                "condition": name,
                "threshold": threshold,
                "non_plag_sentences": original["total"],
                "non_plag_false_positive_sentences": original["flagged"],
                "non_plag_false_positive_rate": original["flagged"] / original["total"] if original["total"] else 0.0,
                "non_plag_docs_with_false_positive": f"{original['docs_flagged']}/{original['docs']}",
                "plag_sentence_flag_rate": copied["flagged"] / copied["total"] if copied["total"] else 0.0,
            }
        )
    table = pd.DataFrame(rows)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    table.to_csv(RESULTS_DIR / "clough_cleaning_ablation.csv", index=False)
    return table


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, default=CLOUGH_DIR)
    parser.add_argument("--threshold", type=float, default=0.8)
    args = parser.parse_args()
    print(run(args.dir, args.threshold).to_string(index=False))
    sys.exit(0)
