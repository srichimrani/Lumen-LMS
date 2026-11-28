from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.exceptions import RequestValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import require_teacher
from app.core.security import hash_password
from app.models import Assignment, Course, CourseEnrollment, EnrollmentStatus, User, UserRole
from app.schemas.common import Message
from app.schemas.course import CourseIn, CourseOut, CourseStudent, EnrollIn, EnrollOut
from app.services.lms import activate_enrollment, end_enrollment, related_student_ids

router = APIRouter(prefix="/api/teacher/courses", tags=["teacher: courses"], dependencies=[Depends(require_teacher)])


def own_course(db: Session, teacher: User, course_id: int) -> Course:
    c = db.get(Course, course_id)
    if c is None or c.teacher_id != teacher.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Course not found.")
    return c


def _out(db: Session, courses: list[Course]) -> list[CourseOut]:
    ids = [c.id for c in courses]
    students = dict(
        db.execute(
            select(CourseEnrollment.course_id, func.count())
            .where(CourseEnrollment.course_id.in_(ids), CourseEnrollment.active())
            .group_by(CourseEnrollment.course_id)
        ).all()
    ) if ids else {}
    assignments = dict(
        db.execute(select(Assignment.course_id, func.count()).where(Assignment.course_id.in_(ids)).group_by(Assignment.course_id)).all()
    ) if ids else {}
    return [
        CourseOut(
            id=c.id, code=c.code, name=c.name, description=c.description, created_at=c.created_at,
            student_count=students.get(c.id, 0), assignment_count=assignments.get(c.id, 0),
            enrollment_open=c.enrollment_open, requires_code=c.enrollment_code_hash is not None,
        )
        for c in courses
    ]


@router.get("", response_model=list[CourseOut])
def list_courses(teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return _out(db, list(db.scalars(select(Course).where(Course.teacher_id == teacher.id).order_by(Course.code))))


def _save(db: Session, course: Course) -> None:
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "You already have a course with this code.")


def _apply(c: Course, body: CourseIn) -> None:
    c.code, c.name, c.description = body.code, body.name, body.description
    c.enrollment_open = body.enrollment_open
    if not body.require_code:
        c.enrollment_code_hash = None
    elif body.enrollment_code:
        c.enrollment_code_hash = hash_password(body.enrollment_code)
    elif c.enrollment_code_hash is None:
        raise RequestValidationError(
            [{"loc": ("body", "enrollment_code"), "msg": "Enter an enrollment code, or turn off Require enrollment code.", "type": "value_error"}]
        )


@router.post("", response_model=CourseOut, status_code=status.HTTP_201_CREATED)
def create_course(body: CourseIn, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    c = Course(teacher_id=teacher.id)
    _apply(c, body)
    db.add(c)
    _save(db, c)
    return _out(db, [c])[0]


@router.get("/{course_id}", response_model=CourseOut)
def get_course(course_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    return _out(db, [own_course(db, teacher, course_id)])[0]


@router.put("/{course_id}", response_model=CourseOut)
def update_course(course_id: int, body: CourseIn, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    c = own_course(db, teacher, course_id)
    _apply(c, body)
    _save(db, c)
    return _out(db, [c])[0]


@router.delete("/{course_id}", response_model=Message)
def delete_course(course_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    c = own_course(db, teacher, course_id)
    if db.scalar(select(func.count(Assignment.id)).where(Assignment.course_id == c.id)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Delete or move this course's assignments before deleting the course.")
    db.delete(c)
    db.commit()
    return Message(message="Course deleted.")


@router.get("/{course_id}/students", response_model=list[CourseStudent])
def course_students(
    course_id: int,
    status_filter: Literal["active", "former", "all"] = Query("active", alias="status"),
    teacher: User = Depends(require_teacher),
    db: Session = Depends(get_db),
):
    """Students in the course. `status=former` lists those who left or were removed, with the date."""
    own_course(db, teacher, course_id)
    q = select(User, CourseEnrollment).join(CourseEnrollment, CourseEnrollment.student_id == User.id).where(CourseEnrollment.course_id == course_id)
    if status_filter == "active":
        q = q.where(CourseEnrollment.active())
    elif status_filter == "former":
        q = q.where(~CourseEnrollment.active())
    rows = db.execute(q.order_by(User.full_name)).all()
    return [
        CourseStudent(id=u.id, full_name=u.full_name, email=u.email, enrolled_at=e.created_at, status=e.status, ended_at=e.ended_at)
        for u, e in rows
    ]


@router.post("/{course_id}/students", response_model=EnrollOut)
def enroll(course_id: int, body: EnrollIn, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    own_course(db, teacher, course_id)
    active_student = (User.role == UserRole.student, User.is_active.is_(True))
    ids: set[int] = set()
    if body.student_ids:
        # By id only for students the teacher already teaches, so ids can't be used to look up strangers.
        allowed = related_student_ids(db, teacher.id)
        if not set(body.student_ids) <= allowed:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Student not found.")
        ids |= set(db.scalars(select(User.id).where(User.id.in_(body.student_ids), *active_student)))
    found = {e: i for e, i in db.execute(select(User.email, User.id).where(User.email.in_(body.emails or [""]), *active_student))}
    not_found = [e for e in body.emails if e not in found]
    ids |= set(found.values())
    if not ids:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "No registered student account uses " + (", ".join(not_found) if not_found else "those details") + ".",
        )
    new = {sid for sid in ids if activate_enrollment(db, course_id, sid)}
    db.commit()
    msg = f"Enrolled {len(new)} student{'s' if len(new) != 1 else ''}."
    if len(ids) > len(new):
        msg += f" {len(ids) - len(new)} already enrolled."
    if not_found:
        msg += f" No student account for {', '.join(not_found)}."
    return EnrollOut(message=msg, enrolled=len(new), not_found=not_found)


@router.delete("/{course_id}/students/{student_id}", response_model=Message)
def unenroll(course_id: int, student_id: int, teacher: User = Depends(require_teacher), db: Session = Depends(get_db)):
    own_course(db, teacher, course_id)
    if not end_enrollment(db, course_id, student_id, EnrollmentStatus.removed):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This student isn't enrolled in the course.")
    db.commit()
    return Message(message="Student removed from the course. Their submissions and grades are kept.")
