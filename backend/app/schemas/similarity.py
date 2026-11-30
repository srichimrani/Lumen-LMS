from typing import Literal

from pydantic import BaseModel

from app.schemas.common import UTCDateTime


class CheckOut(BaseModel):
    submission_id: int
    checked_at: UTCDateTime
    sentence_count: int
    # The matches are saved either way. The report needs Module C.
    report_status: Literal["ready", "pending_module_c"]


class ReportSentenceOut(BaseModel):
    text: str
    label: str
    source: str | None
    score: float


class ReportOut(BaseModel):
    """The team's Report format (see app/engine/contracts.py). Module C provides the values."""

    similar_pct: float
    new_pct: float
    by_source: list[dict]
    sentences: list[ReportSentenceOut]
