"""Submission domain logic. Intentionally free of any analysis or scoring: a future
processing service can subscribe to new submissions (see `on_submission_created`) without
changing how submissions are accepted or stored."""

from fastapi import HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.models import Assignment, Grade, GradeStatus, Submission, SubmissionStatus, User
from app.services import storage

MAX_ATTEMPTS = 5


def latest_submission_ids(db: Session, student_id: int | None = None) -> set[int]:
    q = select(func.max(Submission.id)).group_by(Submission.student_id, Submission.assignment_id)
    if student_id is not None:
        q = q.where(Submission.student_id == student_id)
    return set(db.scalars(q))


def deadline_open(assignment: Assignment) -> bool:
    return assignment.allow_late_submissions or utcnow() <= assignment.deadline


def can_submit(assignment: Assignment, attempts: int = 0, grade: Grade | None = None) -> bool:
    return (
        assignment.is_published
        and deadline_open(assignment)
        and attempts < MAX_ATTEMPTS
        and not (grade is not None and grade.status == GradeStatus.graded)
    )


def on_submission_created(submission: Submission) -> None:
    """Extension point for future processing (e.g. queueing analysis). Does nothing today."""
    return None


async def create_submission(
    db: Session, student: User, assignment: Assignment, upload: UploadFile
) -> Submission:
    if not deadline_open(assignment):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The deadline for this assignment has passed.")
    grade = db.scalar(select(Grade).where(Grade.assignment_id == assignment.id, Grade.student_id == student.id))
    if grade is not None and grade.status == GradeStatus.graded:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This assignment has already been graded, so it can't be resubmitted.")
    attempts = db.scalar(
        select(func.count(Submission.id)).where(
            Submission.student_id == student.id, Submission.assignment_id == assignment.id
        )
    )
    if attempts >= MAX_ATTEMPTS:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"You've reached the limit of {MAX_ATTEMPTS} submissions for this assignment.",
        )

    stored = await storage.save_submission_file(upload, assignment.id, assignment.allowed_types)
    now = utcnow()
    submission = Submission(
        student_id=student.id,
        assignment_id=assignment.id,
        attempt=attempts + 1,
        file_name=stored.original_name,
        file_path=stored.relative_path,
        file_size=stored.size,
        content_type=stored.content_type,
        sha256=stored.sha256,
        status=SubmissionStatus.submitted if now <= assignment.deadline else SubmissionStatus.late,
        submitted_at=now,
    )
    db.add(submission)
    try:
        db.commit()
    except Exception:
        db.rollback()
        storage.delete_file(stored.relative_path)
        raise
    db.refresh(submission)
    on_submission_created(submission)
    return submission
