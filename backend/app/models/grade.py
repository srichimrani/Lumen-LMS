from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, Float, ForeignKey, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.time import utcnow
from app.models.enums import GradeStatus


class Grade(Base):
    """A teacher's mark and feedback for one student on one assignment.

    Grades belong to the student's work on the assignment (not to one file attempt);
    `submission_id` records which attempt was reviewed. Students only see grades whose
    status is `graded` (released)."""

    __tablename__ = "grades"
    __table_args__ = (
        UniqueConstraint("assignment_id", "student_id", name="uq_grade_student_assignment"),
        CheckConstraint("marks IS NULL OR marks >= 0", name="ck_grades_marks"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("assignments.id", ondelete="CASCADE"), index=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    submission_id: Mapped[int | None] = mapped_column(ForeignKey("submissions.id", ondelete="SET NULL"))
    marks: Mapped[float | None] = mapped_column(Float)
    feedback: Mapped[str | None] = mapped_column(Text)
    status: Mapped[GradeStatus] = mapped_column(
        Enum(GradeStatus, name="grade_status", native_enum=False, validate_strings=True)
    )
    graded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    graded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    released_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    assignment = relationship("Assignment", back_populates="grades")
    student = relationship("User", foreign_keys=[student_id])
    submission = relationship("Submission")
