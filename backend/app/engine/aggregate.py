"""Builds the similarity report for one submission."""
from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from .contracts import Report, ReportSentence, SentenceMatches
from .similarity import Thresholds, label_sentences


def _percent(count: int, total: int) -> float:
    return round(100 * count / total, 1) if total else 0.0


def create_report(matches: Sequence[SentenceMatches], thresholds: Thresholds) -> Report:
    """Label every sentence and calculate the percentages. Each sentence counts equally.

    `similar_pct` covers Exact and Paraphrase sentences, and `new_pct` is the rest, so they add up
    to 100. If there are no sentences, both are 0, because no text was checked.

    Each similar sentence counts towards one source: its strongest match. A sentence's `source` is
    "student_id:assignment_id" (IDs can't contain ":"). `by_source` has one entry for each student
    and assignment, with the most sentences first:
    {"student": "12", "assignment_id": "5", "sentences": 3, "percent": 30.0}
    Because of rounding, these percentages may not add up to exactly `similar_pct`.

    The report only contains values that can be saved as JSON.
    """
    labelled = label_sentences(matches, thresholds)
    total = len(labelled)
    sources = Counter((r.source["source_student"], r.source["source_assignment"]) for r in labelled if r.source)
    similar_pct = _percent(sum(sources.values()), total)
    return Report(
        similar_pct=similar_pct,
        new_pct=round(100 - similar_pct, 1) if total else 0.0,
        by_source=[
            {"student": student, "assignment_id": assignment, "sentences": count, "percent": _percent(count, total)}
            for (student, assignment), count in sources.most_common()
        ],
        sentences=[
            ReportSentence(
                text=m["sentence"]["text"],
                label=r.label,
                source=f"{r.source['source_student']}:{r.source['source_assignment']}" if r.source else None,
                score=r.score,
            )
            for m, r in zip(matches, labelled, strict=True)
        ],
    )
