"""Shared queries for courses, rosters and grading state."""

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.time import utcnow
from app.models import Assignment, Course, CourseEnrollment, EnrollmentStatus, Grade, GradeStatus, Submission, SubmissionStatus


def enrolled_course_ids(db: Session, student_id: int) -> list[int]:
    """Courses the student is actively enrolled in."""
    return list(db.scalars(select(CourseEnrollment.course_id).where(CourseEnrollment.student_id == student_id, CourseEnrollment.active())))


def activate_enrollment(db: Session, course_id: int, student_id: int) -> bool:
    """Enroll, reusing an earlier record if the student left before. Returns False if already active.

    Reusing the row keeps exactly one enrollment record per student and course, and their earlier
    submissions and grades simply become visible to them again.
    """
    row = db.scalar(select(CourseEnrollment).where(CourseEnrollment.course_id == course_id, CourseEnrollment.student_id == student_id))
    if row is None:
        db.add(CourseEnrollment(course_id=course_id, student_id=student_id))
        return True
    if row.status == EnrollmentStatus.active:
        return False
    row.status, row.created_at, row.ended_at = EnrollmentStatus.active, utcnow(), None
    return True


def end_enrollment(db: Session, course_id: int, student_id: int, status: str) -> bool:
    """Mark an active enrollment as left/removed. Nothing else is deleted. Returns False if not active."""
    row = db.scalar(
        select(CourseEnrollment).where(CourseEnrollment.course_id == course_id, CourseEnrollment.student_id == student_id, CourseEnrollment.active())
    )
    if row is None:
        return False
    row.status, row.ended_at = status, utcnow()
    return True


def latest_submissions(db: Session, assignment_ids: list[int], student_id: int | None = None) -> dict[tuple[int, int], Submission]:
    """(assignment_id, student_id) -> newest submission."""
    if not assignment_ids:
        return {}
    q = (
        select(func.max(Submission.id))
        .where(Submission.assignment_id.in_(assignment_ids))
        .group_by(Submission.assignment_id, Submission.student_id)
    )
    if student_id is not None:
        q = q.where(Submission.student_id == student_id)
    ids = list(db.scalars(q))
    if not ids:
        return {}
    return {(s.assignment_id, s.student_id): s for s in db.scalars(select(Submission).where(Submission.id.in_(ids)))}


def attempt_counts(db: Session, assignment_ids: list[int], student_id: int | None = None) -> dict[tuple[int, int], int]:
    if not assignment_ids:
        return {}
    q = (
        select(Submission.assignment_id, Submission.student_id, func.count(Submission.id))
        .where(Submission.assignment_id.in_(assignment_ids))
        .group_by(Submission.assignment_id, Submission.student_id)
    )
    if student_id is not None:
        q = q.where(Submission.student_id == student_id)
    return {(a, s): n for a, s, n in db.execute(q)}


def grades_for(db: Session, assignment_ids: list[int], student_id: int | None = None) -> dict[tuple[int, int], Grade]:
    if not assignment_ids:
        return {}
    q = select(Grade).where(Grade.assignment_id.in_(assignment_ids))
    if student_id is not None:
        q = q.where(Grade.student_id == student_id)
    return {(g.assignment_id, g.student_id): g for g in db.scalars(q)}


def work_state(assignment: Assignment, latest: Submission | None, grade: Grade | None) -> str:
    if grade is not None and grade.status == GradeStatus.graded:
        return "graded"
    if latest is not None:
        return "late" if latest.status == SubmissionStatus.late else "submitted"
    return "missing" if utcnow() > assignment.deadline else "pending"


def course_students(db: Session, course_ids: list[int]) -> dict[int, set[int]]:
    out: dict[int, set[int]] = {cid: set() for cid in course_ids}
    if course_ids:
        for cid, sid in db.execute(
            select(CourseEnrollment.course_id, CourseEnrollment.student_id).where(CourseEnrollment.course_id.in_(course_ids), CourseEnrollment.active())
        ):
            out[cid].add(sid)
    return out


@dataclass
class Stats:
    enrolled: int
    submitted: int
    late: int
    missing: int
    graded: int
    needs_grading: int
    average_marks: float | None


def assignment_stats(db: Session, assignments: list[Assignment]) -> dict[int, Stats]:
    ids = [a.id for a in assignments]
    roster = course_students(db, list({a.course_id for a in assignments}))
    latest = latest_submissions(db, ids)
    grades = grades_for(db, ids)
    now = utcnow()
    out: dict[int, Stats] = {}
    for a in assignments:
        students = roster.get(a.course_id, set()) | {sid for (aid, sid) in latest if aid == a.id}
        submitted = late = missing = graded = needs = 0
        marks: list[float] = []
        for sid in students:
            sub, g = latest.get((a.id, sid)), grades.get((a.id, sid))
            active = sid in roster.get(a.course_id, set())
            # Completion is measured against current students; work from students who left still counts for grading.
            if sub and active:
                submitted += 1
                late += sub.status == SubmissionStatus.late
            elif not sub and now > a.deadline and active:
                missing += not (g and g.status == GradeStatus.graded)
            if g and g.status == GradeStatus.graded:
                graded += 1
                if g.marks is not None:
                    marks.append(g.marks)
            elif sub:
                needs += 1
        out[a.id] = Stats(
            enrolled=len(roster.get(a.course_id, set())),
            submitted=submitted,
            late=late,
            missing=missing,
            graded=graded,
            needs_grading=needs,
            average_marks=round(sum(marks) / len(marks), 2) if marks else None,
        )
    return out


def teacher_course_ids(db: Session, teacher_id: int) -> list[int]:
    return list(db.scalars(select(Course.id).where(Course.teacher_id == teacher_id)))


def related_student_ids(db: Session, teacher_id: int) -> set[int]:
    """Students a teacher may see: enrolled in one of their courses, or who submitted to one of their assignments.

    Teachers can register themselves, so the full student directory is never exposed to them.
    """
    enrolled = db.scalars(
        select(CourseEnrollment.student_id).join(Course, Course.id == CourseEnrollment.course_id).where(Course.teacher_id == teacher_id)
    )
    submitted = db.scalars(
        select(Submission.student_id).join(Assignment, Assignment.id == Submission.assignment_id).where(Assignment.teacher_id == teacher_id)
    )
    return set(enrolled) | set(submitted)
