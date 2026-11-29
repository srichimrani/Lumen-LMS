from __future__ import annotations

import os
import re
from pathlib import Path

import pandas as pd

from ..config import DATA_DIR

MRPC_DIR = DATA_DIR / "mrpc"
CLOUGH_DIR = Path(os.getenv("CLOUGH_DIR", DATA_DIR / "clough"))
SPLITS = ("train", "validation", "test")
MRPC_COLUMNS = ["idx", "sentence1", "sentence2", "label"]
CLOUGH_CATEGORIES = ("non", "heavy", "light", "cut")

_ANSWER_RE = re.compile(r"task([a-e])\.txt$", re.I)
_SOURCE_RE = re.compile(r"^orig_task([a-e])\.txt$", re.I)
_FILE_RE = re.compile(r"\S+\.txt", re.I)
_CATEGORY_RE = re.compile(r"\b(non|heavy|light|cut)\b", re.I)


def download_mrpc(out_dir: Path = MRPC_DIR) -> Path:
    from datasets import load_dataset

    out_dir.mkdir(parents=True, exist_ok=True)
    dataset = load_dataset("nyu-mll/glue", "mrpc")
    for split in SPLITS:
        frame = dataset[split].to_pandas()[MRPC_COLUMNS]
        frame.to_csv(out_dir / f"{split}.csv", index=False)
    return out_dir


def load_mrpc(split: str, directory: Path = MRPC_DIR, auto_download: bool = True) -> pd.DataFrame:
    if split not in SPLITS:
        raise ValueError(f"split must be one of {SPLITS}")
    path = Path(directory) / f"{split}.csv"
    if not path.exists():
        if not auto_download:
            raise FileNotFoundError(f"{path} not found. Run download_mrpc() first.")
        download_mrpc(Path(directory))
    return pd.read_csv(path)


def load_mrpc_splits(directory: Path = MRPC_DIR, auto_download: bool = True) -> dict[str, pd.DataFrame]:
    return {split: load_mrpc(split, directory, auto_download) for split in SPLITS}


def check_split_leakage(splits: dict[str, pd.DataFrame]) -> dict[str, int]:
    def pairs(frame: pd.DataFrame) -> set[tuple[str, str]]:
        return set(zip(frame["sentence1"].str.strip(), frame["sentence2"].str.strip()))

    def sentences(frame: pd.DataFrame) -> set[str]:
        return set(frame["sentence1"].str.strip()) | set(frame["sentence2"].str.strip())

    report: dict[str, int] = {}
    names = list(splits)
    for i, first in enumerate(names):
        for second in names[i + 1 :]:
            report[f"{first}_{second}_pair_overlap"] = len(pairs(splits[first]) & pairs(splits[second]))
            report[f"{first}_{second}_sentence_overlap"] = len(sentences(splits[first]) & sentences(splits[second]))
    return report


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="ignore")


def _parse_file_information(directory: Path) -> dict[str, str]:
    categories: dict[str, str] = {}
    for info in directory.rglob("file_information*"):
        if not info.is_file():
            continue
        for line in _read_text(info).splitlines():
            file_match = _FILE_RE.search(line)
            category_match = _CATEGORY_RE.search(line)
            if file_match and category_match:
                categories[Path(file_match.group(0)).name.lower()] = category_match.group(1).lower()
    return categories


def load_clough_sources(directory: Path = CLOUGH_DIR) -> dict[str, str]:
    sources: dict[str, str] = {}
    for path in Path(directory).rglob("*.txt"):
        match = _SOURCE_RE.match(path.name)
        if match:
            sources[match.group(1).lower()] = _read_text(path)
    return sources


def load_clough_question(directory: Path, task: str) -> str | None:
    for path in Path(directory).rglob(f"question_task{task.lower()}.txt"):
        return _read_text(path)
    return None


def load_clough(directory: Path = CLOUGH_DIR) -> pd.DataFrame:
    directory = Path(directory)
    if not directory.exists():
        raise FileNotFoundError(f"Clough corpus folder not found: {directory}")
    categories = _parse_file_information(directory)
    rows = []
    for path in sorted(directory.rglob("*.txt")):
        if _SOURCE_RE.match(path.name):
            continue
        match = _ANSWER_RE.search(path.name)
        if not match:
            continue
        category = categories.get(path.name.lower())
        rows.append(
            {
                "file": path.name,
                "task": match.group(1).lower(),
                "category": category,
                "is_plagiarised": None if category is None else int(category != "non"),
                "text": _read_text(path),
            }
        )
    if not rows:
        raise FileNotFoundError(f"No Clough answer files (*_task[a-e].txt) found in {directory}")
    return pd.DataFrame(rows)


def load_clough_pairs(directory: Path = CLOUGH_DIR) -> pd.DataFrame:
    answers = load_clough(directory)
    sources = load_clough_sources(directory)
    answers["source_text"] = answers["task"].map(sources)
    answers = answers.dropna(subset=["source_text"]).reset_index(drop=True)
    answers["question_text"] = answers["task"].map(lambda t: load_clough_question(Path(directory), t))
    return answers


def save_clough_table(directory: Path = CLOUGH_DIR, out_path: Path | None = None) -> Path:
    frame = load_clough_pairs(directory)
    target = out_path or (Path(directory) / "clough_pairs.csv")
    frame.to_csv(target, index=False)
    return target
