from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.time import utcnow


class Course(Base):
    """A class taught by one teacher. Students see assignments only from courses they're enrolled in."""

    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("teacher_id", "code", name="uq_course_teacher_code"),
        CheckConstraint("length(code) >= 2", name="ck_courses_code_len"),
        CheckConstraint("length(name) >= 3", name="ck_courses_name_len"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    # Self-enrollment. When open, the course is listed in Explore Courses and students can join it.
    enrollment_open: Mapped[bool] = mapped_column(Boolean, default=True, server_default="0")
    # Argon2id hash of the optional enrollment code. The code itself is never stored or returned.
    enrollment_code_hash: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    teacher = relationship("User")
    enrollments = relationship("CourseEnrollment", back_populates="course", cascade="all, delete-orphan", passive_deletes=True)
    assignments = relationship("Assignment", back_populates="course", passive_deletes=True)


class EnrollmentStatus:
    active = "active"
    left = "left"  # the student unenrolled themselves
    removed = "removed"  # the teacher removed them


class CourseEnrollment(Base):
    """One row per student per course, kept after they leave so the history stays.

    Unenrolling only changes `status`; submissions, grades and feedback are never touched.
    Enrolling again reactivates the same row, so there is never more than one record per student and course.
    """

    __tablename__ = "course_enrollments"
    __table_args__ = (
        UniqueConstraint("course_id", "student_id", name="uq_enrollment"),
        CheckConstraint("status in ('active', 'left', 'removed')", name="ck_enrollment_status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(10), default=EnrollmentStatus.active, server_default="active", index=True)
    # When the current (or last) enrollment started, and when it ended.
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime)

    @classmethod
    def active(cls):
        return cls.status == EnrollmentStatus.active

    course = relationship("Course", back_populates="enrollments")
    student = relationship("User")


class EnrollmentAttempt(Base):
    """A wrong enrollment code, used to stop students from guessing codes."""

    __tablename__ = "enrollment_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
