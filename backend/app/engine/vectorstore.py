"""Stores sentence vectors in a local ChromaDB database and finds similar sentences.

Only one submission is kept for each student and assignment: the one saved last.
Use one server process, because a local ChromaDB folder shouldn't be shared between processes.
ChromaDB is imported when it's first needed, so importing this module is quick.
"""
from __future__ import annotations

import logging
import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import NamedTuple

import numpy as np

from .config import CHROMA_COLLECTION, CHROMA_DIR, EMBEDDING_DIM, EXACT_SEARCH_LIMIT, TOP_K
from .contracts import Candidate, Sentence

logger = logging.getLogger(__name__)

QUERY_BATCH_SIZE = 100
# Settings for ChromaDB's approximate search, which is only used above the exact search limit.
# They missed far fewer matches than the defaults (16, 100, 100) in our tests, but no settings
# guarantee finding every match, especially when many sentences are identical.
# They only apply when a database is created.
HNSW_SETTINGS = {"space": "cosine", "max_neighbors": 32, "ef_construction": 200, "ef_search": 500}
INSTALL_HINT = "Run `pip install -r requirements-engine.txt`."


class VectorStoreError(Exception):
    """A vector database operation failed."""


class VectorStoreUnavailableError(VectorStoreError):
    """The vector database can't be opened."""


class IndexedSubmission(NamedTuple):
    submission_id: str
    fingerprint: str


def normalize_id(value: str | int) -> str:
    """Return an ID as a string. ChromaDB filters treat 5 and "5" as different values, so a
    mismatch would let a student's own work through the filter."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise TypeError("IDs must be strings or whole numbers")
    text = str(value).strip()
    if not text or ":" in text:  # ":" separates the parts of a stored sentence's ID
        raise ValueError("IDs can't be blank or contain ':'")
    return text


def _check_vectors(vectors: np.ndarray) -> np.ndarray:
    array = np.asarray(vectors, dtype=np.float32)
    if array.ndim != 2 or array.shape[1] != EMBEDDING_DIM:
        raise ValueError(f"vectors must have shape (n, {EMBEDDING_DIM}), not {array.shape}")
    if not np.isfinite(array).all() or not np.any(array, axis=1).all():
        raise ValueError("vectors can't be all zeros or contain invalid numbers")
    return array


def _filter(student: str | None, assignment_id: str | None) -> dict:
    parts = []
    if student is not None:
        parts.append({"student": student})
    if assignment_id is not None:
        parts.append({"assignment_id": assignment_id})
    return parts[0] if len(parts) == 1 else {"$and": parts}


@contextmanager
def _report_errors(action: str) -> Iterator[None]:
    try:
        yield
    except VectorStoreError:
        raise
    except Exception as exc:
        raise VectorStoreError(f"Couldn't {action}: {exc}") from exc


def _candidate(text: str, meta: dict, cosine: float) -> Candidate:
    return Candidate(
        sentence=text,
        source_student=meta["student"],
        source_assignment=meta["assignment_id"],
        # Rounding can push the result slightly outside -1 to 1.
        cosine=min(1.0, max(-1.0, cosine)),
    )


class _Rows(NamedTuple):
    student: str
    assignment_id: str
    ids: list[str]
    documents: list[str]
    metadatas: list[dict]
    vectors: np.ndarray


def _prepare(
    sentences: Sequence[Sentence], vectors: np.ndarray, submission_id: str | int, fingerprint: str
) -> _Rows:
    """Check one submission's sentences and convert them to ChromaDB rows."""
    if not sentences:
        raise ValueError("There are no sentences to save. Use delete() to remove a submission.")
    array = _check_vectors(vectors)
    if len(array) != len(sentences):
        raise ValueError(f"Got {len(sentences)} sentences but {len(array)} vectors")
    owners = {(normalize_id(s["student"]), normalize_id(s["assignment_id"])) for s in sentences}
    if len(owners) != 1:
        raise ValueError("All sentences must be from the same student and assignment")
    student, assignment_id = owners.pop()
    ids = [f"{student}:{assignment_id}:{int(s['sent_idx'])}" for s in sentences]
    if len(set(ids)) != len(ids):
        raise ValueError("Each sentence needs a different sent_idx")
    if not fingerprint:
        raise ValueError("fingerprint can't be blank")
    shared = {
        "student": student,
        "assignment_id": assignment_id,
        "submission_id": normalize_id(submission_id),
        "fingerprint": fingerprint,
        # Lets indexed() spot a save that stopped partway through.
        "sentence_count": len(sentences),
    }
    return _Rows(
        student,
        assignment_id,
        ids,
        [s["text"] for s in sentences],
        [{**shared, "sent_idx": int(s["sent_idx"])} for s in sentences],
        array,
    )


class VectorStore:
    """Sentence vectors with cosine search. Safe to share between threads."""

    def __init__(
        self,
        path: Path = CHROMA_DIR,
        collection: str = CHROMA_COLLECTION,
        exact_search_limit: int = EXACT_SEARCH_LIMIT,
    ) -> None:
        self.path = Path(path)
        self.exact_search_limit = exact_search_limit
        self.collection_name = collection
        self._collection = None
        self._batch_size = 1
        # Reads use the lock too, so they never see a half-finished update.
        self._lock = threading.RLock()

    # ---------- Opening ----------

    def open(self) -> None:
        """Open the database, creating it if needed. A failed attempt can be retried."""
        with self._lock:
            if self._collection is not None:
                return
            try:
                import chromadb
                from chromadb.config import Settings
            except ImportError as exc:
                raise VectorStoreUnavailableError(f"ChromaDB couldn't be imported ({exc}). {INSTALL_HINT}") from exc
            try:
                self.path.mkdir(parents=True, exist_ok=True)
                client = chromadb.PersistentClient(
                    path=str(self.path), settings=Settings(anonymized_telemetry=False)
                )
                collection = client.get_or_create_collection(
                    self.collection_name,
                    configuration={"hnsw": HNSW_SETTINGS},
                    embedding_function=None,  # we always supply the vectors ourselves
                )
                space = (collection.configuration_json.get("hnsw") or {}).get("space")
                batch_size = client.get_max_batch_size()
            except Exception as exc:
                raise VectorStoreUnavailableError(
                    f"Couldn't open the vector database in {self.path}: {exc}"
                ) from exc
            # An existing collection keeps its original distance setting, so check it.
            if space != "cosine":
                raise VectorStoreUnavailableError(
                    f"The vector database in {self.path} uses '{space}' distance instead of 'cosine'."
                )
            self._batch_size = batch_size
            self._collection = collection

    def _open_collection(self):
        self.open()
        return self._collection

    # ---------- Saving and deleting ----------

    def add(
        self, sentences: Sequence[Sentence], vectors: np.ndarray, submission_id: str | int, fingerprint: str
    ) -> None:
        """Save a new submission. Fails if this student already has one saved for the assignment."""
        rows = _prepare(sentences, vectors, submission_id, fingerprint)
        with self._lock, _report_errors("add the submission"):
            # ChromaDB's own add() silently ignores IDs that already exist.
            if self._ids(_filter(rows.student, rows.assignment_id)):
                raise VectorStoreError(
                    f"Student {rows.student} already has a submission saved for assignment "
                    f"{rows.assignment_id}. Use upsert() to replace it."
                )
            self._write(rows)

    def upsert(
        self, sentences: Sequence[Sentence], vectors: np.ndarray, submission_id: str | int, fingerprint: str
    ) -> None:
        """Save a submission, fully replacing this student's earlier one for the assignment."""
        rows = _prepare(sentences, vectors, submission_id, fingerprint)
        with self._lock, _report_errors("save the submission"):
            self._write(rows)
            # A shorter resubmission would otherwise leave the end of the old one behind.
            new_ids = set(rows.ids)
            self._delete_ids([i for i in self._ids(_filter(rows.student, rows.assignment_id)) if i not in new_ids])

    def delete(self, student: str | int | None = None, assignment_id: str | int | None = None) -> int:
        """Delete everything matching every given value. Returns the number of sentences deleted."""
        if student is None and assignment_id is None:
            raise ValueError("Give a student, an assignment or both, so everything isn't deleted by mistake")
        where = _filter(
            None if student is None else normalize_id(student),
            None if assignment_id is None else normalize_id(assignment_id),
        )
        with self._lock, _report_errors("delete sentences"):
            ids = self._ids(where)
            self._delete_ids(ids)
            return len(ids)

    def _ids(self, where: dict) -> list[str]:
        return self._open_collection().get(where=where, include=[])["ids"]

    def _write(self, rows: _Rows) -> None:
        collection = self._open_collection()
        for start in range(0, len(rows.ids), self._batch_size):
            part = slice(start, start + self._batch_size)
            collection.upsert(
                ids=rows.ids[part],
                embeddings=rows.vectors[part],
                documents=rows.documents[part],
                metadatas=rows.metadatas[part],
            )

    def _delete_ids(self, ids: list[str]) -> None:
        collection = self._open_collection()
        for start in range(0, len(ids), self._batch_size):
            collection.delete(ids=ids[start : start + self._batch_size])

    # ---------- Reading ----------

    def count(self) -> int:
        with self._lock, _report_errors("count sentences"):
            return self._open_collection().count()

    def indexed(self, assignments: Iterable[str | int]) -> dict[tuple[str, str], IndexedSubmission | None]:
        """List what's saved for these assignments, as {(student, assignment): submission}.

        The value is None if the saved copy is incomplete or mixed, so it needs saving again.
        """
        allowed = sorted({normalize_id(a) for a in assignments})
        if not allowed:
            return {}
        with self._lock, _report_errors("read the saved submissions"):
            metadatas = self._open_collection().get(
                where={"assignment_id": {"$in": allowed}}, include=["metadatas"]
            )["metadatas"]
        groups: dict[tuple[str, str], list[dict]] = {}
        for meta in metadatas:
            groups.setdefault((meta["student"], meta["assignment_id"]), []).append(meta)
        result: dict[tuple[str, str], IndexedSubmission | None] = {}
        for key, rows in groups.items():
            versions = {(m["submission_id"], m["fingerprint"], m["sentence_count"]) for m in rows}
            submission_id, fingerprint, expected = next(iter(versions))
            complete = len(versions) == 1 and len(rows) == expected
            result[key] = IndexedSubmission(submission_id, fingerprint) if complete else None
        return result

    def query(
        self,
        vectors: np.ndarray,
        exclude_student: str | int,
        allowed_assignments: Iterable[str | int],
        k: int = TOP_K,
    ) -> list[list[Candidate]]:
        """Find up to k matches for each vector, best first, in the same order as the vectors.

        Searches only `allowed_assignments` and skips all of `exclude_student`'s work. ChromaDB
        applies both filters first, so excluded sentences never take up one of the k places.

        Up to `exact_search_limit` allowed sentences, every one is compared, so no match is
        missed. Above that, ChromaDB's approximate search is used, which can miss some.
        """
        if k < 1:
            raise ValueError("k must be at least 1")
        array = _check_vectors(vectors)
        student = normalize_id(exclude_student)
        allowed = sorted({normalize_id(a) for a in allowed_assignments})
        if not len(array) or not allowed:  # an empty list means nothing is allowed, not everything
            return [[] for _ in array]

        where = {"$and": [{"student": {"$ne": student}}, {"assignment_id": {"$in": allowed}}]}
        with self._lock, _report_errors("search for similar sentences"):
            available = len(self._ids(where))
            if not available:
                return [[] for _ in array]
            if available <= self.exact_search_limit:
                return self._exact_search(array, where, k)

            matches = self._approximate_search(array, where, k)
            # Too few results means the search missed some. It can also miss matches and
            # still return k results, which can't be detected here.
            short = [i for i, found in enumerate(matches) if len(found) < min(k, available)]
            if short:
                logger.warning("Search missed some matches, so checking %d sentence(s) exactly", len(short))
                for i, exact in zip(short, self._exact_search(array[short], where, k)):
                    matches[i] = exact
            return matches

    def _approximate_search(self, array: np.ndarray, where: dict, k: int) -> list[list[Candidate]]:
        """Use ChromaDB's HNSW index, which checks only part of the data. Fast, but can miss matches."""
        collection = self._open_collection()
        matches: list[list[Candidate]] = []
        for start in range(0, len(array), QUERY_BATCH_SIZE):
            found = collection.query(
                query_embeddings=array[start : start + QUERY_BATCH_SIZE],
                n_results=k,
                where=where,
                include=["documents", "metadatas", "distances"],
            )
            for texts, metas, distances in zip(found["documents"], found["metadatas"], found["distances"]):
                matches.append(
                    [
                        _candidate(text, meta, 1.0 - float(distance))
                        for text, meta, distance in zip(texts, metas, distances)
                    ]
                )
        return matches

    def _exact_search(self, array: np.ndarray, where: dict, k: int) -> list[list[Candidate]]:
        """Compare with every sentence ChromaDB's filters allow, so no match is missed.

        This matters when sentences are identical: repeated copies of one sentence can stop
        the approximate search from finding other matches.
        """
        rows = self._open_collection().get(where=where, include=["documents", "metadatas", "embeddings"])
        stored = np.asarray(rows["embeddings"], dtype=np.float32)
        stored = stored / np.linalg.norm(stored, axis=1, keepdims=True)
        array = array / np.linalg.norm(array, axis=1, keepdims=True)
        results = []
        for vector in array:
            scores = stored @ vector
            best = np.argsort(-scores, kind="stable")[:k]
            results.append([_candidate(rows["documents"][i], rows["metadatas"][i], float(scores[i])) for i in best])
        return results


_shared = VectorStore()


def get_vector_store() -> VectorStore:
    """The vector store shared by the whole app."""
    return _shared
