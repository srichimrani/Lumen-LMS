from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.time import utcnow


class Assignment(Base):
    @property
    def allowed_types(self) -> list[str]:
        return [t for t in self.allowed_file_types.split(",") if t]

    __tablename__ = "assignments"
    __table_args__ = (
        CheckConstraint("length(title) >= 3", name="ck_assignments_title_len"),
        CheckConstraint("max_marks >= 1 AND max_marks <= 1000", name="ck_assignments_max_marks"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)  # short summary shown in lists
    instructions: Mapped[str | None] = mapped_column(Text)  # detailed brief
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id", ondelete="RESTRICT"), index=True)
    max_marks: Mapped[int] = mapped_column(Integer, default=100, server_default="100")
    # Comma-separated extensions without dots, a subset of the globally allowed types.
    allowed_file_types: Mapped[str] = mapped_column(String(50), default="pdf,docx", server_default="pdf,docx")
    is_published: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0", index=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    deadline: Mapped[datetime] = mapped_column(DateTime, index=True)
    allow_late_submissions: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    teacher_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    teacher = relationship("User", back_populates="assignments")
    course = relationship("Course", back_populates="assignments")
    attachments = relationship(
        "AssignmentAttachment", back_populates="assignment", cascade="all, delete-orphan",
        passive_deletes=True, order_by="AssignmentAttachment.id",
    )
    grades = relationship("Grade", back_populates="assignment", cascade="all, delete-orphan", passive_deletes=True)
    submissions = relationship(
        "Submission", back_populates="assignment", cascade="all, delete-orphan", passive_deletes=True
    )
