"""Course discovery and self-enrollment for students.

Every rule is checked here on the server: only students reach these routes, a course must have enrollment
open, and the enrollment code is verified against its Argon2id hash. Codes and hashes are never returned.
"""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import require_student
from app.core.security import verify_password
from app.core.time import utcnow
from app.models import Assignment, Course, CourseEnrollment, EnrollmentAttempt, EnrollmentStatus, User
from app.schemas.common import Message
from app.services.lms import activate_enrollment, end_enrollment
from app.schemas.assignment import StudentAssignmentOut
from app.schemas.course import CatalogCourse, Instructor, SelfEnrollIn
from app.routers.student import _build, _visible_query

router = APIRouter(prefix="/api/student/courses", tags=["student: courses"], dependencies=[Depends(require_student)])
settings = get_settings()


def _cards(db: Session, student: User, courses: list[Course]) -> list[CatalogCourse]:
    ids = [c.id for c in courses] or [-1]
    counts = dict(
        db.execute(
            select(CourseEnrollment.course_id, func.count())
            .where(CourseEnrollment.course_id.in_(ids), CourseEnrollment.active())
            .group_by(CourseEnrollment.course_id)
        ).all()
    )
    published = dict(
        db.execute(
            select(Assignment.course_id, func.count())
            .where(Assignment.course_id.in_(ids), Assignment.is_published.is_(True))
            .group_by(Assignment.course_id)
        ).all()
    )
    mine = dict(
        db.execute(
            select(CourseEnrollment.course_id, CourseEnrollment.created_at).where(
                CourseEnrollment.student_id == student.id, CourseEnrollment.course_id.in_(ids), CourseEnrollment.active()
            )
        ).all()
    )
    return [
        CatalogCourse(
            id=c.id, code=c.code, name=c.name, description=c.description,
            instructor=Instructor(full_name=c.teacher.full_name, department=c.teacher.department),
            student_count=counts.get(c.id, 0), assignment_count=published.get(c.id, 0),
            enrollment_open=c.enrollment_open, requires_code=c.enrollment_code_hash is not None,
            is_enrolled=c.id in mine, enrolled_at=mine.get(c.id), created_at=c.created_at,
        )
        for c in courses
    ]


def _base():
    return select(Course).options(selectinload(Course.teacher)).join(User, User.id == Course.teacher_id).where(User.is_active.is_(True))


def _enrolled(db: Session, student: User, course_id: int) -> bool:
    return db.scalar(
        select(CourseEnrollment.id).where(CourseEnrollment.course_id == course_id, CourseEnrollment.student_id == student.id, CourseEnrollment.active())
    ) is not None


@router.get("", response_model=list[CatalogCourse])
def explore(
    q: str | None = Query(None, max_length=100),
    student: User = Depends(require_student),
    db: Session = Depends(get_db),
):
    """Courses open for enrollment, searchable by course name, code or instructor."""
    stmt = _base().where(Course.enrollment_open.is_(True))
    if q and q.strip():
        like = f"%{q.strip().lower()}%"
        stmt = stmt.where(or_(func.lower(Course.name).like(like), func.lower(Course.code).like(like), func.lower(User.full_name).like(like)))
    return _cards(db, student, list(db.scalars(stmt.order_by(Course.name, Course.code).limit(200))))


@router.get("/mine", response_model=list[CatalogCourse])
def my_courses(student: User = Depends(require_student), db: Session = Depends(get_db)):
    stmt = _base().join(CourseEnrollment, CourseEnrollment.course_id == Course.id).where(
        CourseEnrollment.student_id == student.id, CourseEnrollment.active()
    )
    cards = _cards(db, student, list(db.scalars(stmt.order_by(Course.name))))
    # How much is still to do in each course
    work = _build(db, student, list(db.scalars(_visible_query(db, student))))
    todo: dict[int, int] = {}
    for a in work:
        if a.state not in ("submitted", "late", "graded") and a.can_submit:
            todo[a.course.id] = todo.get(a.course.id, 0) + 1
    for c in cards:
        c.open_assignments = todo.get(c.id, 0)
    return cards


def _visible_course(db: Session, student: User, course_id: int) -> Course:
    """A student may open a course they're enrolled in, or one that is open for enrollment."""
    c = db.scalar(_base().where(Course.id == course_id))
    if c is None or not (c.enrollment_open or _enrolled(db, student, course_id)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found.")
    return c


@router.get("/{course_id}", response_model=CatalogCourse)
def course_detail(course_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    return _cards(db, student, [_visible_course(db, student, course_id)])[0]


@router.get("/{course_id}/assignments", response_model=list[StudentAssignmentOut])
def course_assignments(course_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    """Published assignments in this course. Enrolled students only."""
    if not _enrolled(db, student, course_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Enroll in this course to see its assignments.")
    return _build(db, student, list(db.scalars(_visible_query(db, student).where(Assignment.course_id == course_id).order_by(Assignment.deadline))))


@router.post("/{course_id}/enroll", response_model=CatalogCourse, status_code=status.HTTP_201_CREATED)
def enroll(course_id: int, body: SelfEnrollIn, student: User = Depends(require_student), db: Session = Depends(get_db)):
    c = db.scalar(_base().where(Course.id == course_id))
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found.")
    if _enrolled(db, student, course_id):
        raise HTTPException(status.HTTP_409_CONFLICT, "You're already enrolled in this course.")
    if not c.enrollment_open:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Enrollment for this course is closed. Ask your instructor to add you.")

    if c.enrollment_code_hash is not None:
        window_start = utcnow() - timedelta(minutes=settings.enroll_code_window_minutes)
        wrong = db.scalar(
            select(func.count(EnrollmentAttempt.id)).where(
                EnrollmentAttempt.course_id == c.id, EnrollmentAttempt.student_id == student.id, EnrollmentAttempt.created_at >= window_start
            )
        )
        if wrong >= settings.enroll_code_max_attempts:
            raise HTTPException(
                status.HTTP_429_TOO_MANY_REQUESTS,
                f"Too many incorrect codes. Please wait {settings.enroll_code_window_minutes} minutes and try again.",
            )
        if not body.code:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "This course needs an enrollment code. Ask your instructor for it.")
        if not verify_password(body.code, c.enrollment_code_hash):
            db.add(EnrollmentAttempt(course_id=c.id, student_id=student.id))
            db.commit()
            left = settings.enroll_code_max_attempts - wrong - 1
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                "That enrollment code isn't correct." + (f" {left} {'try' if left == 1 else 'tries'} left." if left <= 2 else ""),
            )
        db.execute(delete(EnrollmentAttempt).where(EnrollmentAttempt.course_id == c.id, EnrollmentAttempt.student_id == student.id))

    activate_enrollment(db, c.id, student.id)
    try:
        db.commit()
    except IntegrityError:  # two clicks at once
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You're already enrolled in this course.")
    return _cards(db, student, [c])[0]


@router.delete("/{course_id}/enroll", response_model=Message)
def unenroll(course_id: int, student: User = Depends(require_student), db: Session = Depends(get_db)):
    """Leave a course. Only ever touches the signed-in student's own enrollment.

    Submissions, grades and feedback are kept. Enrolling again later (if the course is still open)
    reactivates the same record and brings them back into view.
    """
    c = db.get(Course, course_id)
    if c is None or not end_enrollment(db, course_id, student.id, EnrollmentStatus.left):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "You're not enrolled in this course.")
    db.commit()
    return Message(message=f"You've left {c.code}. Your submissions and grades are kept.")
