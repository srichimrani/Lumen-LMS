"""Runs similarity checks on submissions and saves the results.

The engine packages are optional (requirements-engine.txt), so `app.engine` is only imported
inside functions. Without them, the rest of the LMS still works and checks return 503.
Use one server process, because the lock below and ChromaDB only work within one.
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.time import utcnow
from app.models import Assignment, SimilarityCheck, Submission
from app.schemas.similarity import ReportOut
from app.services import storage
from app.services.lms import latest_submissions

if TYPE_CHECKING:
    from app.engine.contracts import Report, SentenceMatches
    from app.engine.embedder import Embedder
    from app.engine.vectorstore import VectorStore

logger = logging.getLogger(__name__)

# Increase this after changing how Module A extracts, cleans or splits text, so that saved
# submissions are indexed again.
INDEX_VERSION = 1

_lock = threading.Lock()


@contextmanager
def exclusive_access() -> Iterator[None]:
    """Only one check or assignment deletion can run at a time. Others get 409 instead of waiting.

    SQLite can reuse a deleted row's ID, possibly for another student and teacher. Deleting an
    assignment is the only way submissions are deleted, so while this is held, the IDs a check
    uses can't be deleted or reused. Check access after entering, using freshly loaded rows.
    """
    if not _lock.acquire(blocking=False):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A similarity check or assignment deletion is in progress. Please try again shortly.",
        )
    try:
        yield
    finally:
        _lock.release()


class InvalidReportError(Exception):
    """The report couldn't be created, or isn't valid, so nothing was saved."""


def build_report(matches: list[SentenceMatches]) -> Report:
    """Create Module C's report from Module B's matches, using the provisional thresholds."""
    from app.engine.aggregate import create_report
    from app.engine.similarity import Thresholds

    settings = get_settings()
    thresholds = Thresholds(settings.similarity_exact_threshold, settings.similarity_paraphrase_threshold)
    return create_report(matches, thresholds)


def _valid_report(matches: list[SentenceMatches]) -> dict | None:
    """Create a report and check it before it's saved.

    Returns a copy that only contains normal Python values. Extra fields are left out, except in
    `by_source` entries. Raises InvalidReportError if anything is wrong. Returns None only if
    build_report() does, which means there's no report.
    """
    try:
        report = build_report(matches)
        if report is None:
            return None
        # Going through JSON rejects NaN, infinity and most NumPy values. NumPy's float64 becomes a
        # normal float.
        plain = json.loads(json.dumps(report, allow_nan=False))
        checked = ReportOut.model_validate(plain, strict=True)  # strict: don't turn "0.9" into 0.9
    except (TypeError, ValueError) as exc:  # includes Pydantic's ValidationError
        raise InvalidReportError(str(exc)) from exc
    if [s.text for s in checked.sentences] != [m["sentence"]["text"] for m in matches]:
        raise InvalidReportError("The report's sentences don't match the checked sentences")
    return checked.model_dump()


def get_engine() -> tuple[Embedder, VectorStore]:
    """The shared embedder and vector store. Raises ImportError if the engine packages are missing."""
    from app.engine.embedder import get_embedder
    from app.engine.vectorstore import get_vector_store

    return get_embedder(), get_vector_store()


# ---------- Startup ----------

def _load_model() -> None:
    try:
        embedder, _ = get_engine()
        embedder.load()
    except Exception as exc:  # the LMS must keep working whatever goes wrong here
        logger.warning("Similarity checks are unavailable, but the rest of the LMS works: %s", exc)


def start_loading_model() -> threading.Thread:
    """Load the model in the background, because it can take several seconds and the LMS doesn't
    need it. A check that arrives early waits for it. If loading fails, the next check tries again."""
    thread = threading.Thread(target=_load_model, name="load-embedding-model", daemon=True)
    thread.start()
    return thread


# ---------- Checking ----------

@dataclass(frozen=True)
class _Work:
    """What a check needs to know about one submission, without keeping the database session open."""

    submission_id: int
    student_id: int
    assignment_id: int
    file_path: str
    content_type: str
    sha256: str
    question: str

    def fingerprint(self) -> str:
        """Changes whenever this submission needs to be indexed again."""
        from app.engine.config import EMBEDDING_MODEL, EMBEDDING_REVISION
        from app.engine.preprocess import CleaningOptions

        parts = [
            INDEX_VERSION, self.sha256, self.question, asdict(CleaningOptions()),
            EMBEDDING_MODEL, EMBEDDING_REVISION,
        ]
        return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()

    def engine_args(self) -> tuple:
        """The first five arguments of run_check() and index_submission()."""
        from app.engine.extractor import ExtractionError

        try:
            path = storage.abs_path(self.file_path)
        except HTTPException as exc:
            raise ExtractionError("Invalid file path.") from exc
        return path, self.student_id, self.assignment_id, self.question, self.content_type


def _find_work(db: Session, submission_id: int, teacher_id: int) -> tuple[_Work, list[_Work], list[int]]:
    """Return the submission to check, the latest submissions to index, and the assignments to search.

    Raises 404 unless the submission is to one of this teacher's assignments. The search covers
    all of the teacher's assignments, including this one, but never another teacher's.
    """
    from app.engine.pipeline import question_text_from_assignment

    submission = db.get(Submission, submission_id)
    if submission is None or submission.assignment.teacher_id != teacher_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found.")
    assignments = {a.id: a for a in db.scalars(select(Assignment).where(Assignment.teacher_id == teacher_id))}

    def work(s: Submission) -> _Work:
        a = assignments[s.assignment_id]  # each submission is cleaned with its own question
        question = question_text_from_assignment(a.description, a.instructions)
        return _Work(s.id, s.student_id, s.assignment_id, s.file_path, s.content_type, s.sha256, question)

    latest = [work(s) for s in latest_submissions(db, list(assignments)).values()]
    return work(submission), latest, list(assignments)


def _update_index(latest: list[_Work], assignment_ids: list[int], embedder: Embedder, store: VectorStore) -> None:
    """Make the index match the latest submissions, whatever order they were uploaded or checked in."""
    from app.engine.extractor import ExtractionError
    from app.engine.retrieval import index_submission
    from app.engine.vectorstore import IndexedSubmission, normalize_id

    wanted = {(normalize_id(w.student_id), normalize_id(w.assignment_id)): w for w in latest}
    indexed = store.indexed(assignment_ids)
    # For example, SQLite can reuse a deleted assignment's ID, so old vectors could match a new one.
    for student, assignment in indexed.keys() - wanted.keys():
        store.delete(student=student, assignment_id=assignment)

    for key, w in wanted.items():
        fingerprint = w.fingerprint()
        if indexed.get(key) == IndexedSubmission(normalize_id(w.submission_id), fingerprint):
            continue
        try:
            index_submission(*w.engine_args(), w.submission_id, fingerprint, embedder, store)
        except (ExtractionError, OSError) as exc:
            logger.warning("Submission %s can't be read, so it isn't compared: %s", w.submission_id, exc)
            # An older attempt must not be used in place of the latest one.
            store.delete(student=key[0], assignment_id=key[1])


def _save(db: Session, submission_id: int, matches: list[SentenceMatches]) -> SimilarityCheck:
    from app.engine.config import EMBEDDING_REVISION

    sources = sorted({int(c["source_assignment"]) for m in matches for c in m["candidates"]})
    report = _valid_report(matches)  # before changing the database, so an error keeps the earlier check
    check = db.scalar(select(SimilarityCheck).where(SimilarityCheck.submission_id == submission_id))
    if check is None:
        check = SimilarityCheck(submission_id=submission_id)
        db.add(check)
    check.source_assignment_ids = sources
    check.matches = matches
    check.report = report
    check.model_revision = EMBEDDING_REVISION
    check.checked_at = utcnow()
    db.commit()
    return check


def _unavailable(exc: Exception) -> HTTPException:
    logger.error("Similarity checks are unavailable: %s", exc)
    return HTTPException(
        status.HTTP_503_SERVICE_UNAVAILABLE,
        "Similarity checking isn't available right now. Please contact the administrator.",
    )


def check_submission(db: Session, submission_id: int, teacher_id: int) -> SimilarityCheck:
    """Check a submission to one of this teacher's assignments and save the result."""
    try:
        from app.engine.embedder import EmbeddingError, ModelUnavailableError
        from app.engine.extractor import ExtractionError
        from app.engine.retrieval import run_check
        from app.engine.vectorstore import VectorStoreError, VectorStoreUnavailableError
    except ImportError as exc:
        raise _unavailable(exc) from exc

    # Forget rows loaded before this point, so _find_work() checks access using current data.
    db.close()
    try:
        with exclusive_access():
            embedder, store = get_engine()
            work, latest, assignment_ids = _find_work(db, submission_id, teacher_id)
            db.close()  # a check can be slow, so release the database connection while it works
            _update_index(latest, assignment_ids, embedder, store)
            matches = run_check(*work.engine_args(), assignment_ids, embedder, store)
            return _save(db, submission_id, matches)
    except (ImportError, ModelUnavailableError, VectorStoreUnavailableError) as exc:
        raise _unavailable(exc) from exc
    except (ExtractionError, OSError) as exc:
        logger.warning("Submission %s can't be read: %s", submission_id, exc)
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "This submission can't be read. The file may be damaged, scanned or have too little text.",
        ) from exc
    except (EmbeddingError, VectorStoreError) as exc:
        logger.exception("The similarity check of submission %s failed", submission_id)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "The similarity check failed. Please try again."
        ) from exc
    except InvalidReportError as exc:
        logger.exception("Couldn't create a valid similarity report for submission %s", submission_id)
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "The similarity report couldn't be created, so nothing was saved. Please try again.",
        ) from exc


# ---------- Cleaning up after a deleted assignment ----------

def delete_checks_quoting(db: Session, assignment: Assignment) -> None:
    """Delete saved checks that quote this assignment's submissions. The caller commits.

    Use this inside `exclusive_access()`. Checks of the assignment's own submissions are deleted
    by the database. Checks only search one teacher's work, so only that teacher's checks can
    quote it.
    """
    rows = db.execute(
        select(SimilarityCheck.id, SimilarityCheck.source_assignment_ids)
        .join(Submission, Submission.id == SimilarityCheck.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(Assignment.teacher_id == assignment.teacher_id)
    )
    quoting = [check_id for check_id, sources in rows if assignment.id in sources]
    db.execute(delete(SimilarityCheck).where(SimilarityCheck.id.in_(quoting)))


def remove_assignment_vectors(assignment_id: int) -> None:
    """Remove a deleted assignment's sentences from the index. Never raises an error, because the
    assignment is already deleted and searches only cover assignments that still exist.

    Use this inside `exclusive_access()`, so it can't remove a new assignment that reused the ID.
    """
    try:
        _, store = get_engine()
        if store.path.exists():  # don't create an index just to delete from it
            store.delete(assignment_id=assignment_id)
    except ImportError:
        logger.info("The engine packages aren't installed, so there was no index to clean up")
    except Exception:
        logger.exception("Couldn't remove deleted assignment %s from the similarity index", assignment_id)
