from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import require_student
from app.core.time import utcnow
from app.models import Assignment, AssignmentAttachment, Grade, GradeStatus, Submission, User
from app.routers.files import serve
from app.schemas.assignment import GradeOut, LatestSubmission, StudentAssignmentOut
from app.schemas.dashboard import StudentDashboard, StudentGradeRow
from app.schemas.submission import SubmissionOut
from app.services.lms import attempt_counts, enrolled_course_ids, grades_for, latest_submissions, work_state
from app.services.submissions import can_submit, create_submission, latest_submission_ids

router = APIRouter(prefix="/api/student", tags=["student"], dependencies=[Depends(require_student)])

# Students see only *published* assignments from courses they are enrolled in.


def _visible_query(db: Session, student: User):
    return (
        select(Assignment)
        .options(selectinload(Assignment.teacher), selectinload(Assignment.course), selectinload(Assignment.attachments))
        .where(Assignment.is_published.is_(True), Assignment.course_id.in_(enrolled_course_ids(db, student.id) or [-1]))
    )


def _build(db: Session, student: User, assignments: list[Assignment]) -> list[StudentAssignmentOut]:
    ids = [a.id for a in assignments]
    active = set(enrolled_course_ids(db, student.id))
    latest = latest_submissions(db, ids, student.id)
    attempts = attempt_counts(db, ids, student.id)
    grades = grades_for(db, ids, student.id)
    out = []
    for a in assignments:
        key = (a.id, student.id)
        sub, g, n = latest.get(key), grades.get(key), attempts.get(key, 0)
        released = g if g is not None and g.status == GradeStatus.graded else None
        data = StudentAssignmentOut.model_validate(
            {
                **{k: getattr(a, k) for k in AssignmentFields},
                "latest_submission": LatestSubmission.model_validate(sub) if sub else None,
                "attempts": n,
                "can_submit": a.course_id in active and can_submit(a, n, g),
                "course_enrolled": a.course_id in active,
                "state": work_state(a, sub, g),
                "grade": GradeOut.model_validate(released) if released else None,
            }
        )
        out.append(data)
    return out


AssignmentFields = (
    "id", "title", "description", "instructions", "deadline", "max_marks", "allowed_file_types",
    "allow_late_submissions", "is_published", "published_at", "course", "teacher", "attachments",
    "created_at", "updated_at",
)


def _get_visible(db: Session, student: User, assignment_id: int, history: bool = True) -> Assignment:
    """An assignment the student may open.

    Active enrollment gives full access. After leaving a course, a student can still open (read-only)
    the assignments they submitted to or were graded on, so their own records stay reachable.
    """
    a = db.scalar(_visible_query(db, student).where(Assignment.id == assignment_id))
    if a is None and history:
        own_work = or_(
            exists().where(Submission.assignment_id == Assignment.id, Submission.student_id == student.id),
            exists().where(Grade.assignment_id == Assignment.id, Grade.student_id == student.id, Grade.status == GradeStatus.graded),
        )
        a = db.scalar(
            select(Assignment)
            .options(selectinload(Assignment.teacher), selectinload(Assignment.course), selectinload(Assignment.attachments))
            .where(Assignment.id == assignment_id, Assignment.is_published.is_(True), own_work)
        )
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignment not found.")
    return a


def _submission_out(s: Submission, latest_ids: set[int]) -> SubmissionOut:
    out = SubmissionOut.model_validate(s)
    out.is_latest = s.id in latest_ids
    return out


def _released_grades(db: Session, student: User, limit: int | None = None) -> list[StudentGradeRow]:
    q = (
        select(Grade)
        .options(selectinload(Grade.assignment).selectinload(Assignment.course))
        .join(Assignment)
        .where(
            Grade.student_id == student.id,
            Grade.status == GradeStatus.graded,
            # Released grades stay visible after leaving a course: they're the student's record.
            Assignment.is_published.is_(True),
        )
        .order_by(Grade.released_at.desc())
    )
    if limit:
        q = q.limit(limit)
    return [
        StudentGradeRow(
            assignment_id=g.assignment_id,
            title=g.assignment.title,
            course=g.assignment.course,
            max_marks=g.assignment.max_marks,
            marks=g.marks,
            feedback=g.feedback,
            released_at=g.released_at,
        )
        for g in db.scalars(q)
    ]


@router.get("/dashboard", response_model=StudentDashboard)
def dashboard(student: User = Depends(require_student), db: Session = Depends(get_db)):
    assignments = _build(db, student, list(db.scalars(_visible_query(db, student).order_by(Assignment.deadline))))
    now = utcnow()
    done = {"submitted", "late", "graded"}
    recent = db.scalars(
        select(Submission)
        .options(selectinload(Submission.assignment))
        .where(Submission.student_id == student.id)
        .order_by(Submission.submitted_at.desc())
        .limit(5)
    ).all()
    latest_ids = latest_submission_ids(db, student.id)
    return StudentDashboard(
        total_assignments=len(assignments),
        pending=sum(1 for a in assignments if a.state not in done and a.can_submit),
        submitted=sum(1 for a in assignments if a.state in done),
        overdue=sum(1 for a in assignments if a.state not in done and not a.can_submit),
        course_count=len(enrolled_course_ids(db, student.id)),
        upcoming=[a for a in assignments if a.deadline >= now][:5],
        recent_submissions=[_submission_out(s, latest_ids) for s in recent],
        recent_grades=_released_grades(db, student, 3),
    )


@router.get("/assignments", response_model=list[StudentAssignmentOut])
def list_assignments(student: User = Depends(require_student), db: Session = Depends(get_db)):
    return _build(db, student, list(db.scalars(_visible_query(db, student).order_by(Assignment.deadline))))


@router.get("/assignments/{assignment_id}", response_model=StudentAssignmentOut)
def get_assignment(assignment_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    return _build(db, student, [_get_visible(db, student, assignment_id)])[0]


@router.get("/assignments/{assignment_id}/attachments/{attachment_id}")
def download_attachment(
    assignment_id: int, attachment_id: int, inline: bool = False,
    student: User = Depends(require_student), db: Session = Depends(get_db),
):
    _get_visible(db, student, assignment_id)
    att = db.get(AssignmentAttachment, attachment_id)
    if att is None or att.assignment_id != assignment_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attachment not found.")
    return serve(att.file_path, att.content_type, att.file_name, inline)


@router.get("/assignments/{assignment_id}/submissions", response_model=list[SubmissionOut])
def assignment_submissions(
    assignment_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)
):
    _get_visible(db, student, assignment_id)
    rows = db.scalars(
        select(Submission)
        .options(selectinload(Submission.assignment))
        .where(Submission.student_id == student.id, Submission.assignment_id == assignment_id)
        .order_by(Submission.attempt.desc())
    ).all()
    latest_ids = latest_submission_ids(db, student.id)
    return [_submission_out(s, latest_ids) for s in rows]


@router.post(
    "/assignments/{assignment_id}/submissions",
    response_model=SubmissionOut,
    status_code=status.HTTP_201_CREATED,
)
async def submit(
    assignment_id: int,
    file: UploadFile = File(...),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    # Submitting needs an active enrollment; past work alone only gives read access.
    a = _get_visible(db, student, assignment_id, history=False)
    s = await create_submission(db, student, a, file)
    return _submission_out(s, {s.id})


@router.get("/submissions", response_model=list[SubmissionOut])
def my_submissions(student: User = Depends(require_student), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(Submission)
        .options(selectinload(Submission.assignment))
        .where(Submission.student_id == student.id)
        .order_by(Submission.submitted_at.desc())
    ).all()
    latest_ids = latest_submission_ids(db, student.id)
    return [_submission_out(s, latest_ids) for s in rows]


@router.get("/submissions/{submission_id}/file")
def download_own(
    submission_id: int, inline: bool = False,
    student: User = Depends(require_student), db: Session = Depends(get_db),
):
    s = db.get(Submission, submission_id)
    if s is None or s.student_id != student.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found.")
    return serve(s.file_path, s.content_type, s.file_name, inline)


@router.get("/grades", response_model=list[StudentGradeRow])
def my_grades(student: User = Depends(require_student), db: Session = Depends(get_db)):
    return _released_grades(db, student)
