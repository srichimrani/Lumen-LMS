"""Labels each sentence as Exact, Paraphrase or Original.

A label only describes how similar a sentence is to other students' work. It doesn't show who
copied, or whether anyone did. The teacher reviews the matches and makes the final decision.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, NamedTuple

from .contracts import Candidate, SentenceMatches
from .lexical import LexicalScorer

Label = Literal["Exact", "Paraphrase", "Original"]


@dataclass(frozen=True)
class Thresholds:
    """The lowest scores that count as a match. There are no defaults, so the caller must choose them.

    The two scores measure different things, so their thresholds can't be compared.
    """

    exact: float  # for lexical scores (similar wording)
    paraphrase: float  # for cosine scores (similar meaning)

    def __post_init__(self) -> None:
        for name, value in (("exact", self.exact), ("paraphrase", self.paraphrase)):
            if not 0 <= value <= 1:  # this also rejects NaN
                raise ValueError(f"The {name} threshold must be from 0 to 1, not {value}")


class LabelledSentence(NamedTuple):
    label: Label
    source: Candidate | None  # the strongest match, or None for Original
    # Exact: the source's lexical score. Paraphrase: the source's cosine score.
    # Original: the highest cosine score, or 0 if there are no matches.
    score: float


class _Scored(NamedTuple):
    candidate: Candidate
    lexical: float
    cosine: float


def _clean_score(value: float) -> float:
    """Return a score as a normal Python float from 0 to 1.

    Rounding removes tiny calculation errors. Without it, identical sentences can score 0.9999996,
    which could change their label or break a tie.
    """
    score = float(value)
    if not math.isfinite(score):
        raise ValueError(f"A similarity score must be a finite number, not {score}")
    return round(min(1.0, max(0.0, score)), 6)


def _label(scored: list[_Scored], thresholds: Thresholds) -> LabelledSentence:
    if not scored:
        return LabelledSentence("Original", None, 0.0)

    # The other score breaks ties. If both are equal, max() keeps the first match.
    best = max(scored, key=lambda s: (s.lexical, s.cosine))
    if best.lexical >= thresholds.exact:
        return LabelledSentence("Exact", best.candidate, best.lexical)

    best = max(scored, key=lambda s: (s.cosine, s.lexical))
    if best.cosine >= thresholds.paraphrase:
        return LabelledSentence("Paraphrase", best.candidate, best.cosine)
    return LabelledSentence("Original", None, best.cosine)


def label_sentences(matches: Sequence[SentenceMatches], thresholds: Thresholds) -> list[LabelledSentence]:
    """Label each sentence, in the same order, using all of its matches.

    Raises ValueError if a score is NaN or infinite.
    """
    pairs = [(m["sentence"]["text"], c["sentence"]) for m in matches for c in m["candidates"]]
    # Score all pairs together, because it's much faster than scoring them one at a time.
    lexical_scores = LexicalScorer().score_pairs([text for text, _ in pairs], [match for _, match in pairs])

    remaining = iter(lexical_scores)  # in the same order as the loops below
    results = []
    for m in matches:
        scored = [_Scored(c, _clean_score(next(remaining)), _clean_score(c["cosine"])) for c in m["candidates"]]
        results.append(_label(scored, thresholds))
    return results
