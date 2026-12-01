import logging

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_teacher
from app.models import SimilarityCheck, Submission, User
from app.routers.teacher import _own_assignment, _own_submission
from app.schemas.similarity import CheckOut, ReportOut, SimilaritySummaryOut
from app.services.similarity import check_submission

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["similarity"], dependencies=[Depends(require_teacher)])

# Teachers can only check and read reports for submissions to their own assignments.


# Not async: a check is slow, so FastAPI runs it in a worker thread and other requests keep working.
@router.post("/check/{submission_id}", response_model=CheckOut)
def check(submission_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    _own_submission(db, teacher, submission_id)
    saved = check_submission(db, submission_id, teacher.id)
    return CheckOut(
        submission_id=saved.submission_id,
        checked_at=saved.checked_at,
        sentence_count=len(saved.matches),
        report_status="pending_module_c" if saved.report is None else "ready",
    )


@router.get("/report/{submission_id}", response_model=ReportOut)
def report(submission_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    _own_submission(db, teacher, submission_id)
    saved = db.scalar(select(SimilarityCheck).where(SimilarityCheck.submission_id == submission_id))
    if saved is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This submission hasn't been checked yet.")
    if saved.report is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This check doesn't have a report. Check the submission again to create one."
        )
    try:
        return ReportOut.model_validate(saved.report)
    except ValidationError as exc:
        logger.error("The saved similarity report for submission %s isn't valid: %s", submission_id, exc)
        raise HTTPException(
            status.HTTP_409_CONFLICT, "The saved report can't be used. Check the submission again to replace it."
        ) from exc


@router.get("/teacher/assignments/{assignment_id}/similarity", response_model=list[SimilaritySummaryOut])
def assignment_summaries(
    assignment_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)
):
    """Summaries of the saved checks for this assignment, including earlier attempts.

    Submissions that haven't been checked aren't included. This only reads the numbers it needs,
    because the matches and reports contain a lot of text.
    """
    _own_assignment(db, teacher, assignment_id)
    rows = db.execute(
        select(
            SimilarityCheck.submission_id,
            SimilarityCheck.checked_at,
            func.json_array_length(SimilarityCheck.matches),
            SimilarityCheck.source_assignment_ids,
            SimilarityCheck.report["similar_pct"].as_float(),
            SimilarityCheck.report["new_pct"].as_float(),
        )
        .join(Submission, Submission.id == SimilarityCheck.submission_id)
        .where(Submission.assignment_id == assignment_id)
        .order_by(SimilarityCheck.submission_id)
    )
    return [
        SimilaritySummaryOut(
            submission_id=submission_id,
            checked_at=checked_at,
            report_status="pending_module_c" if similar_pct is None else "ready",  # 0% is still a report
            sentence_count=sentence_count,
            has_comparisons=bool(sources),
            similar_pct=similar_pct,
            new_pct=new_pct,
        )
        for submission_id, checked_at, sentence_count, sources, similar_pct, new_pct in rows
    ]
