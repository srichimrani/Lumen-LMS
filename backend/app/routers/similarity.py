from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_teacher
from app.models import SimilarityCheck, User
from app.routers.teacher import _own_submission
from app.schemas.similarity import CheckOut, ReportOut
from app.services.similarity import check_submission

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
            status.HTTP_409_CONFLICT, "The matches are saved, but reports aren't available until Module C is added."
        )
    return saved.report
