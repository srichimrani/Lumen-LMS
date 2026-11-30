"""Connects Module A (text), the embedder and the vector store. No web or SQL code here.

`index_submission()` saves a submission so others can be compared with it.
`run_check()` finds the closest saved sentences for each sentence in a submission.

Errors are passed on for the caller to handle: ExtractionError (unreadable file),
EmbeddingError and VectorStoreError.
"""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

import numpy as np

from .contracts import Sentence, SentenceMatches
from .embedder import Embedder
from .pipeline import extract_sentences
from .vectorstore import VectorStore, normalize_id


def _read_and_encode(
    path: str | Path,
    student: str | int,
    assignment_id: str | int,
    question_text: str | None,
    content_type: str | None,
    embedder: Embedder,
) -> tuple[list[Sentence], np.ndarray]:
    """Used for both saving and checking, so both always treat text in exactly the same way."""
    # Check the IDs first, because reading and encoding a file is slow.
    sentences = extract_sentences(
        path, normalize_id(student), normalize_id(assignment_id), question_text, content_type
    )
    return sentences, embedder.encode([s["text"] for s in sentences])


def index_submission(
    path: str | Path,
    student: str | int,
    assignment_id: str | int,
    question_text: str | None,
    content_type: str | None,
    submission_id: str | int,
    fingerprint: str,
    embedder: Embedder,
    store: VectorStore,
) -> int:
    """Save a submission for later checks and return how many sentences were saved.

    Replaces the student's earlier submission for this assignment. If no sentences are left
    after cleaning, the earlier one is removed. If an error is raised while reading or
    encoding, the earlier one is kept, so the caller must decide whether to delete it.
    """
    sentences, vectors = _read_and_encode(path, student, assignment_id, question_text, content_type, embedder)
    if sentences:
        store.upsert(sentences, vectors, submission_id, fingerprint)
    else:
        store.delete(student=student, assignment_id=assignment_id)
    return len(sentences)


def run_check(
    path: str | Path,
    student: str | int,
    assignment_id: str | int,
    question_text: str | None,
    content_type: str | None,
    allowed_assignments: Iterable[str | int],
    embedder: Embedder,
    store: VectorStore,
) -> list[SentenceMatches]:
    """Find the closest saved sentences for every sentence in a submission, in document order.

    Searches only `allowed_assignments` and skips all of this student's own work. This only
    reads from the vector store, so index the submissions to compare with first.

    Sentences with no matches are included with an empty list, because Module C counts them
    in its percentages. Module C also decides what counts as similar: these are only the
    closest sentences, however low their scores are. The result is empty if no sentences are
    left after cleaning.
    """
    sentences, vectors = _read_and_encode(path, student, assignment_id, question_text, content_type, embedder)
    matches = store.query(vectors, exclude_student=student, allowed_assignments=allowed_assignments)
    return [
        SentenceMatches(sentence=sentence, candidates=candidates)
        for sentence, candidates in zip(sentences, matches, strict=True)
    ]
