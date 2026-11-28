from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.core.time import utcnow
from app.models.enums import SubmissionStatus


class Submission(Base):
    """One uploaded file for one assignment attempt.

    Students may resubmit before the deadline; each attempt is a new row so the full
    history is kept. The newest attempt is the one that counts. Rows are intentionally
    self-contained (file path, hash, type) so a future analysis service can process them
    without depending on the upload request.
    """

    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("student_id", "assignment_id", "attempt", name="uq_submission_attempt"),
        CheckConstraint("file_size > 0", name="ck_submissions_file_size"),
        CheckConstraint("attempt >= 1", name="ck_submissions_attempt"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    assignment_id: Mapped[int] = mapped_column(
        ForeignKey("assignments.id", ondelete="CASCADE"), index=True
    )
    attempt: Mapped[int] = mapped_column(Integer, default=1)
    file_name: Mapped[str] = mapped_column(String(255))  # original name, display only
    file_path: Mapped[str] = mapped_column(String(500), unique=True)  # relative to UPLOAD_DIR
    file_size: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(120))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    status: Mapped[SubmissionStatus] = mapped_column(
        Enum(SubmissionStatus, name="submission_status", native_enum=False, validate_strings=True)
    )
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    student = relationship("User", back_populates="submissions")
    assignment = relationship("Assignment", back_populates="submissions")
