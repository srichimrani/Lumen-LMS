"""Data shapes shared by Modules A, B and C. `Sentence` is defined by Module A."""
from __future__ import annotations

from typing import TypedDict

from .preprocess import Sentence

__all__ = ["Candidate", "Report", "ReportSentence", "Sentence", "SentenceMatches"]


class Candidate(TypedDict):
    sentence: str  # text of the matching sentence
    # Always strings: ChromaDB filters treat 5 and "5" as different values.
    source_student: str
    source_assignment: str
    cosine: float  # cosine similarity (1 - ChromaDB's cosine distance)


class SentenceMatches(TypedDict):
    """Module B's output and Module C's input: one submitted sentence and its matches, best first."""

    sentence: Sentence
    candidates: list[Candidate]


class ReportSentence(TypedDict):
    text: str
    # Module C owns the values of `label`, `source` and `score`.
    label: str
    source: str | None
    score: float


class Report(TypedDict):
    similar_pct: float
    new_pct: float
    by_source: list[dict]  # Module C defines each entry
    sentences: list[ReportSentence]
