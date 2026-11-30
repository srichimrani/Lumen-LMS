from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.database import get_db
from app.core.deps import require_teacher
from app.core.time import utcnow
from app.models import (
    Assignment, AssignmentAttachment, Course, CourseEnrollment, Grade, GradeStatus, Submission, User, UserRole,
)
from app.routers.courses import own_course
from app.routers.files import serve
from app.schemas.assignment import (
    AssignmentIn, AssignmentStats, AttachmentOut, GradeIn, GradeOut, LatestSubmission, RosterRow, RosterStudent,
    TeacherAssignmentOut,
)
from app.schemas.common import Message
from app.schemas.dashboard import StudentPerformance, StudentPerformanceRow, TeacherDashboard
from app.schemas.submission import TeacherSubmissionOut
from app.schemas.user import CourseTag, StudentListItem
from app.services import similarity, storage
from app.services.lms import (
    assignment_stats, attempt_counts, course_students, grades_for, latest_submissions, related_student_ids, teacher_course_ids, work_state,
)
from app.services.submissions import latest_submission_ids

router = APIRouter(prefix="/api/teacher", tags=["teacher"], dependencies=[Depends(require_teacher)])

# Teachers manage only their own courses and assignments, and see submissions/grades for those only.

MAX_ATTACHMENTS = 5
FIELDS = (
    "id", "title", "description", "instructions", "deadline", "max_marks", "allowed_file_types",
    "allow_late_submissions", "is_published", "published_at", "course", "teacher", "attachments",
    "created_at", "updated_at",
)


def _assignments_out(db: Session, rows: list[Assignment]) -> list[TeacherAssignmentOut]:
    stats = assignment_stats(db, rows)
    return [
        TeacherAssignmentOut.model_validate(
            {
                **{k: getattr(a, k) for k in FIELDS},
                "submission_count": stats[a.id].submitted,
                "stats": AssignmentStats(**vars(stats[a.id])),
            }
        )
        for a in rows
    ]


def _own_assignment(db: Session, teacher: User, assignment_id: int) -> Assignment:
    a = db.get(Assignment, assignment_id)
    if a is None or a.teacher_id != teacher.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Assignment not found.")
    return a


def _q_assignments():
    return select(Assignment).options(
        selectinload(Assignment.teacher), selectinload(Assignment.course), selectinload(Assignment.attachments)
    )


def _submissions_out(db: Session, subs: list[Submission]) -> list[TeacherSubmissionOut]:
    latest_ids = latest_submission_ids(db)
    grades = grades_for(db, list({s.assignment_id for s in subs}))
    out = []
    for s in subs:
        o = TeacherSubmissionOut.model_validate(s)
        o.is_latest = s.id in latest_ids
        g = grades.get((s.assignment_id, s.student_id))
        o.grade = GradeOut.model_validate(g) if g else None
        out.append(o)
    return out


# ---------- Dashboard ----------

@router.get("/dashboard", response_model=TeacherDashboard)
def dashboard(teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    mine = list(db.scalars(_q_assignments().where(Assignment.teacher_id == teacher.id)))
    own_ids = [a.id for a in mine]
    stats = assignment_stats(db, mine)
    upcoming = sorted((a for a in mine if a.is_published and a.deadline >= utcnow()), key=lambda a: a.deadline)[:5]
    recent = db.scalars(
        select(Submission)
        .options(selectinload(Submission.assignment), selectinload(Submission.student))
        .where(Submission.assignment_id.in_(own_ids or [-1]))
        .order_by(Submission.submitted_at.desc())
        .limit(6)
    ).all()
    course_ids = teacher_course_ids(db, teacher.id)
    enrolled = db.scalar(
        select(func.count(func.distinct(CourseEnrollment.student_id))).where(CourseEnrollment.course_id.in_(course_ids or [-1]), CourseEnrollment.active())
    )
    return TeacherDashboard(
        total_students=enrolled or 0,
        total_assignments=len(mine),
        total_submissions=db.scalar(select(func.count(Submission.id)).where(Submission.assignment_id.in_(own_ids or [-1]))) or 0,
        needs_grading=sum(s.needs_grading for s in stats.values()),
        course_count=len(course_ids),
        draft_count=sum(1 for a in mine if not a.is_published),
        upcoming=_assignments_out(db, upcoming),
        recent_submissions=_submissions_out(db, list(recent)),
    )


# ---------- Assignments ----------

@router.get("/assignments", response_model=list[TeacherAssignmentOut])
def list_assignments(
    course_id: int | None = None, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)
):
    q = _q_assignments().where(Assignment.teacher_id == teacher.id).order_by(Assignment.deadline.desc())
    if course_id is not None:
        q = q.where(Assignment.course_id == course_id)
    return _assignments_out(db, list(db.scalars(q)))


def _apply(a: Assignment, body: AssignmentIn) -> None:
    data = body.model_dump()
    data["allowed_file_types"] = ",".join(data["allowed_file_types"])
    publish = data.pop("is_published")
    for k, v in data.items():
        setattr(a, k, v)
    _set_published(a, publish)


def _set_published(a: Assignment, publish: bool) -> None:
    if publish and not a.is_published:
        a.published_at = utcnow()
    a.is_published = publish


@router.post("/assignments", response_model=TeacherAssignmentOut, status_code=status.HTTP_201_CREATED)
def create_assignment(body: AssignmentIn, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    own_course(db, teacher, body.course_id)
    a = Assignment(teacher_id=teacher.id)
    _apply(a, body)
    db.add(a)
    db.commit()
    return _assignments_out(db, [db.scalar(_q_assignments().where(Assignment.id == a.id))])[0]


@router.get("/assignments/{assignment_id}", response_model=TeacherAssignmentOut)
def get_assignment(assignment_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    _own_assignment(db, teacher, assignment_id)
    return _assignments_out(db, [db.scalar(_q_assignments().where(Assignment.id == assignment_id))])[0]


@router.put("/assignments/{assignment_id}", response_model=TeacherAssignmentOut)
def update_assignment(
    assignment_id: int, body: AssignmentIn, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)
):
    a = _own_assignment(db, teacher, assignment_id)
    own_course(db, teacher, body.course_id)
    if body.max_marks < a.max_marks:
        top = db.scalar(select(func.max(Grade.marks)).where(Grade.assignment_id == a.id))
        if top is not None and top > body.max_marks:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Some grades are above {body.max_marks} marks. Lower those first.")
    _apply(a, body)
    db.commit()
    return get_assignment(assignment_id, teacher, db)


@router.post("/assignments/{assignment_id}/publish", response_model=TeacherAssignmentOut)
def publish(assignment_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    _set_published(_own_assignment(db, teacher, assignment_id), True)
    db.commit()
    return get_assignment(assignment_id, teacher, db)


@router.post("/assignments/{assignment_id}/unpublish", response_model=TeacherAssignmentOut)
def unpublish(assignment_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    _set_published(_own_assignment(db, teacher, assignment_id), False)
    db.commit()
    return get_assignment(assignment_id, teacher, db)


@router.delete("/assignments/{assignment_id}", response_model=Message)
def delete_assignment(assignment_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    with similarity.exclusive_access():
        a = _own_assignment(db, teacher, assignment_id)
        paths = [s.file_path for s in a.submissions] + [f.file_path for f in a.attachments]
        similarity.delete_checks_quoting(db, a)
        db.delete(a)
        db.commit()
        for p in paths:
            storage.delete_file(p)
        similarity.remove_assignment_vectors(assignment_id)
    return Message(message="Assignment deleted.")


# ---------- Reference attachments ----------

@router.post("/assignments/{assignment_id}/attachments", response_model=AttachmentOut, status_code=status.HTTP_201_CREATED)
async def add_attachment(
    assignment_id: int, file: UploadFile = File(...),
    teacher: User = Depends(require_teacher), db: Session = Depends(get_db),
):
    a = _own_assignment(db, teacher, assignment_id)
    if len(a.attachments) >= MAX_ATTACHMENTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"An assignment can have at most {MAX_ATTACHMENTS} reference files.")
    stored = await storage.save_attachment_file(file, a.id)
    att = AssignmentAttachment(
        assignment_id=a.id, file_name=stored.original_name, file_path=stored.relative_path,
        file_size=stored.size, content_type=stored.content_type,
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    return att


def _own_attachment(db: Session, teacher: User, assignment_id: int, attachment_id: int) -> AssignmentAttachment:
    _own_assignment(db, teacher, assignment_id)
    att = db.get(AssignmentAttachment, attachment_id)
    if att is None or att.assignment_id != assignment_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Attachment not found.")
    return att


@router.get("/assignments/{assignment_id}/attachments/{attachment_id}")
def download_attachment(
    assignment_id: int, attachment_id: int, inline: bool = False,
    teacher: User = Depends(require_teacher), db: Session = Depends(get_db),
):
    att = _own_attachment(db, teacher, assignment_id, attachment_id)
    return serve(att.file_path, att.content_type, att.file_name, inline)


@router.delete("/assignments/{assignment_id}/attachments/{attachment_id}", response_model=Message)
def delete_attachment(
    assignment_id: int, attachment_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)
):
    att = _own_attachment(db, teacher, assignment_id, attachment_id)
    path = att.file_path
    db.delete(att)
    db.commit()
    storage.delete_file(path)
    return Message(message="Attachment removed.")


# ---------- Roster and grading ----------

@router.get("/assignments/{assignment_id}/roster", response_model=list[RosterRow])
def roster(assignment_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    a = _own_assignment(db, teacher, assignment_id)
    enrolled = course_students(db, [a.course_id])[a.course_id]
    latest = latest_submissions(db, [a.id])
    attempts = attempt_counts(db, [a.id])
    grades = grades_for(db, [a.id])
    ids = enrolled | {sid for (_, sid) in latest} | {sid for (_, sid) in grades}
    students = db.scalars(select(User).where(User.id.in_(ids or [-1])).order_by(User.full_name)).all()
    rows = []
    for u in students:
        sub, g = latest.get((a.id, u.id)), grades.get((a.id, u.id))
        rows.append(
            RosterRow(
                student=RosterStudent.model_validate(u),
                state=work_state(a, sub, g),
                attempts=attempts.get((a.id, u.id), 0),
                latest_submission=LatestSubmission.model_validate(sub) if sub else None,
                grade=GradeOut.model_validate(g) if g else None,
                enrolled=u.id in enrolled,
            )
        )
    return rows


@router.put("/assignments/{assignment_id}/grades/{student_id}", response_model=GradeOut)
def set_grade(
    assignment_id: int, student_id: int, body: GradeIn,
    teacher: User = Depends(require_teacher), db: Session = Depends(get_db),
):
    a = _own_assignment(db, teacher, assignment_id)
    student = db.get(User, student_id)
    if student is None or student.role != UserRole.student:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found.")
    enrolled = db.scalar(
        select(CourseEnrollment.id).where(CourseEnrollment.course_id == a.course_id, CourseEnrollment.student_id == student_id, CourseEnrollment.active())
    )
    latest = latest_submissions(db, [a.id], student_id).get((a.id, student_id))
    if not enrolled and latest is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "This student isn't enrolled in the course.")
    if body.status == GradeStatus.graded and body.marks is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Enter marks before releasing the grade.")
    if body.marks is not None and body.marks > a.max_marks:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Marks can't be more than {a.max_marks}.")

    g = db.scalar(select(Grade).where(Grade.assignment_id == a.id, Grade.student_id == student_id))
    now = utcnow()
    if g is None:
        g = Grade(assignment_id=a.id, student_id=student_id, graded_by_id=teacher.id, status=body.status)
        db.add(g)
    g.marks = round(body.marks, 2) if body.marks is not None else None
    g.feedback = body.feedback
    g.submission_id = latest.id if latest else None
    g.graded_by_id = teacher.id
    g.graded_at = now
    if body.status == GradeStatus.graded and (g.status != GradeStatus.graded or g.released_at is None):
        g.released_at = now
    if body.status == GradeStatus.in_review:
        g.released_at = None
    g.status = body.status
    db.commit()
    db.refresh(g)
    return g


# ---------- Submissions ----------

@router.get("/submissions", response_model=list[TeacherSubmissionOut])
def list_submissions(
    assignment_id: int | None = Query(default=None),
    student_id: int | None = Query(default=None),
    latest_only: bool = Query(default=False),
    teacher: User = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    q = (
        select(Submission)
        .join(Assignment)
        .options(selectinload(Submission.assignment), selectinload(Submission.student))
        .where(Assignment.teacher_id == teacher.id)
        .order_by(Submission.submitted_at.desc())
    )
    if assignment_id is not None:
        _own_assignment(db, teacher, assignment_id)
        q = q.where(Submission.assignment_id == assignment_id)
    if student_id is not None:
        q = q.where(Submission.student_id == student_id)
    if latest_only:
        q = q.where(Submission.id.in_(latest_submission_ids(db) or {-1}))
    return _submissions_out(db, list(db.scalars(q)))


def _own_submission(db: Session, teacher: User, submission_id: int) -> Submission:
    s = db.get(Submission, submission_id)
    if s is None or s.assignment.teacher_id != teacher.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Submission not found.")
    return s


@router.get("/submissions/{submission_id}", response_model=TeacherSubmissionOut)
def get_submission(submission_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return _submissions_out(db, [_own_submission(db, teacher, submission_id)])[0]


@router.get("/submissions/{submission_id}/file")
def download_submission(
    submission_id: int, inline: bool = False,
    teacher: User = Depends(require_teacher), db: Session = Depends(get_db),
):
    s = _own_submission(db, teacher, submission_id)
    return serve(s.file_path, s.content_type, s.file_name, inline)


# ---------- Students ----------

def _student_items(db: Session, teacher: User, students: list[User]) -> list[StudentListItem]:
    ids = [u.id for u in students]
    stats = dict(
        (sid, (cnt, last))
        for sid, cnt, last in db.execute(
            select(Submission.student_id, func.count(Submission.id), func.max(Submission.submitted_at))
            .join(Assignment)
            .where(Assignment.teacher_id == teacher.id, Submission.student_id.in_(ids or [-1]))
            .group_by(Submission.student_id)
        )
    )
    tags: dict[int, list[CourseTag]] = {i: [] for i in ids}
    for sid, c in db.execute(
        select(CourseEnrollment.student_id, Course)
        .join(Course, Course.id == CourseEnrollment.course_id)
        .where(Course.teacher_id == teacher.id, CourseEnrollment.student_id.in_(ids or [-1]), CourseEnrollment.active())
        .order_by(Course.code)
    ):
        tags[sid].append(CourseTag.model_validate(c))
    return [
        StudentListItem(
            id=u.id, full_name=u.full_name, email=u.email, created_at=u.created_at,
            submission_count=stats.get(u.id, (0, None))[0], last_submission_at=stats.get(u.id, (0, None))[1],
            courses=tags[u.id],
        )
        for u in students
    ]


@router.get("/students", response_model=list[StudentListItem])
def list_students(teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    """Students in this teacher's courses or who submitted to them, with course tags. Never the whole directory."""
    ids = related_student_ids(db, teacher.id)
    students = list(db.scalars(select(User).where(User.id.in_(ids or [-1]), User.role == UserRole.student).order_by(User.full_name)))
    return _student_items(db, teacher, students)


@router.get("/students/{student_id}", response_model=StudentPerformance)
def student_detail(student_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    u = db.get(User, student_id)
    if u is None or u.role != UserRole.student or student_id not in related_student_ids(db, teacher.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found.")
    item = _student_items(db, teacher, [u])[0]
    course_ids = [c.id for c in item.courses]
    assignments = list(
        db.scalars(
            _q_assignments()
            .where(Assignment.teacher_id == teacher.id, Assignment.is_published.is_(True), Assignment.course_id.in_(course_ids or [-1]))
            .order_by(Assignment.deadline.desc())
        )
    )
    ids = [a.id for a in assignments]
    latest, attempts, grades = latest_submissions(db, ids, u.id), attempt_counts(db, ids, u.id), grades_for(db, ids, u.id)
    rows, pcts = [], []
    for a in assignments:
        key = (a.id, u.id)
        g = grades.get(key)
        state = work_state(a, latest.get(key), g)
        if state == "graded" and g and g.marks is not None:
            pcts.append(g.marks / a.max_marks * 100)
        rows.append(
            StudentPerformanceRow(
                assignment_id=a.id, title=a.title, course=a.course, deadline=a.deadline, max_marks=a.max_marks,
                state=state, attempts=attempts.get(key, 0), grade=GradeOut.model_validate(g) if g else None,
            )
        )
    return StudentPerformance(
        student=item,
        rows=rows,
        average_percentage=round(sum(pcts) / len(pcts), 1) if pcts else None,
        completed=sum(1 for r in rows if r.state in ("submitted", "late", "graded")),
        total=len(rows),
    )
