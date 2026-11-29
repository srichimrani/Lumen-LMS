from __future__ import annotations

import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from .config import LEXICAL_NGRAM_RANGE

_WS = re.compile(r"\s+")


def normalize_text(text: str) -> str:
    return _WS.sub(" ", text.lower()).strip()


def _vectorizer(use_idf: bool) -> TfidfVectorizer:
    return TfidfVectorizer(
        analyzer="char_wb",
        ngram_range=LEXICAL_NGRAM_RANGE,
        lowercase=True,
        sublinear_tf=True,
        use_idf=use_idf,
        norm="l2",
        dtype=np.float32,
    )


class LexicalScorer:
    def __init__(self) -> None:
        self._vec: TfidfVectorizer | None = None

    @property
    def fitted(self) -> bool:
        return self._vec is not None

    def fit(self, texts: list[str]) -> "LexicalScorer":
        vec = _vectorizer(True)
        try:
            vec.fit([normalize_text(t) for t in texts])
        except ValueError:
            self._vec = None
            return self
        self._vec = vec
        return self

    def _transform(self, a: list[str], b: list[str]):
        na = [normalize_text(t) for t in a]
        nb = [normalize_text(t) for t in b]
        if self._vec is not None:
            return self._vec.transform(na), self._vec.transform(nb)
        vec = _vectorizer(False)
        try:
            vec.fit(na + nb)
        except ValueError:
            return None
        return vec.transform(na), vec.transform(nb)

    def score_pairs(self, a: list[str], b: list[str]) -> np.ndarray:
        if len(a) != len(b):
            raise ValueError("score_pairs needs two lists of the same length")
        if not a:
            return np.zeros(0, dtype=np.float32)
        mats = self._transform(a, b)
        if mats is None:
            return np.zeros(len(a), dtype=np.float32)
        xa, xb = mats
        scores = np.asarray(xa.multiply(xb).sum(axis=1)).ravel()
        return np.clip(scores, 0.0, 1.0)

    def score_matrix(self, a: list[str], b: list[str]) -> np.ndarray:
        if not a or not b:
            return np.zeros((len(a), len(b)), dtype=np.float32)
        mats = self._transform(a, b)
        if mats is None:
            return np.zeros((len(a), len(b)), dtype=np.float32)
        xa, xb = mats
        return np.clip((xa @ xb.T).toarray(), 0.0, 1.0)

    def score(self, a: str, b: str) -> float:
        return float(self.score_pairs([a], [b])[0])

    def top_match(self, queries: list[str], corpus: list[str]) -> tuple[np.ndarray, np.ndarray]:
        matrix = self.score_matrix(queries, corpus)
        if matrix.shape[1] == 0:
            return np.full(len(queries), -1, dtype=int), np.zeros(len(queries), dtype=np.float32)
        idx = matrix.argmax(axis=1)
        return idx, matrix[np.arange(len(queries)), idx]
