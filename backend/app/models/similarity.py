from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.core.time import utcnow


class SimilarityCheck(Base):
    """The latest similarity check of one submission. Checking again replaces it.

    This is a snapshot, so it doesn't include work submitted after `checked_at`. It quotes
    students' work, so protect it like the submissions themselves.
    """

    __tablename__ = "similarity_checks"

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id", ondelete="CASCADE"), unique=True)
    # Assignments whose text is quoted in `matches`, so the check can be deleted along with them.
    source_assignment_ids: Mapped[list[int]] = mapped_column(JSON)
    matches: Mapped[list[dict]] = mapped_column(JSON)  # Module B's list[SentenceMatches]
    # Module C's Report. Empty (NULL) until Module C is connected.
    report: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    model_revision: Mapped[str] = mapped_column(String(64))
    checked_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
