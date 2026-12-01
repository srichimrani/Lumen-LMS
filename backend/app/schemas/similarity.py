from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.schemas.common import UTCDateTime

ReportStatus = Literal["ready", "pending_module_c"]
Score = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Percent = Annotated[float, Field(ge=0, le=100, allow_inf_nan=False)]
# Percentages are rounded to one decimal place, so each one can be off by up to this much.
ROUNDING = 0.05


def _differ(a: float, b: float, allowed: float) -> bool:
    return abs(a - b) > allowed + 1e-6  # the extra allows for tiny calculation errors


class CheckOut(BaseModel):
    submission_id: int
    checked_at: UTCDateTime
    sentence_count: int
    # "pending_module_c" means this check was saved without a report. Check again to create one.
    report_status: ReportStatus


class SimilaritySummaryOut(BaseModel):
    """One saved check in the class overview. It doesn't include any of the students' text."""

    submission_id: int
    checked_at: UTCDateTime
    report_status: ReportStatus
    sentence_count: int  # 0 means there was no text to compare
    # False if no matches were found to compare, for example if there was no other work to search.
    has_comparisons: bool
    # Empty if there's no report
    similar_pct: float | None
    new_pct: float | None


class _ReportModel(BaseModel):
    # Errors are logged, and the report contains students' text, so leave the values out of errors.
    model_config = ConfigDict(hide_input_in_errors=True)


class ReportSentenceOut(_ReportModel):
    text: str
    label: Literal["Exact", "Paraphrase", "Original"]
    source: str | None  # "student_id:assignment_id", or None for Original
    score: Score

    @model_validator(mode="after")
    def _only_matches_have_a_source(self):
        if (self.label == "Original") != (self.source is None):
            raise ValueError("Exact and Paraphrase sentences need a source, and Original can't have one")
        return self


class _SourceShare(_ReportModel):
    """Only used to check each `by_source` entry. The API returns the entries unchanged."""

    student: str = Field(min_length=1)
    percent: Percent
    assignment_id: str | None = Field(default=None, min_length=1)
    sentences: int | None = Field(default=None, ge=1)


def _check_share(share: dict) -> dict:
    _SourceShare.model_validate(share, strict=True)
    return share


class ReportOut(_ReportModel):
    """The team's Report format (see app/engine/contracts.py). Module C provides the values.

    Labels show how similar sentences are. They don't show that anyone copied.
    """

    similar_pct: Percent
    new_pct: Percent
    by_source: list[Annotated[dict, AfterValidator(_check_share)]]
    sentences: list[ReportSentenceOut]

    @model_validator(mode="after")
    def _numbers_agree(self):
        if not self.sentences:
            if self.similar_pct or self.new_pct or self.by_source:
                raise ValueError("a report with no sentences can't have percentages or sources")
            return self
        similar = sum(s.label != "Original" for s in self.sentences)
        if _differ(self.similar_pct, 100 * similar / len(self.sentences), ROUNDING):
            raise ValueError("similar_pct doesn't match the labels")
        if _differ(self.similar_pct + self.new_pct, 100, 2 * ROUNDING):
            raise ValueError("similar_pct and new_pct must add up to 100")
        # Each source's percentage is rounded, and so is similar_pct.
        allowed = ROUNDING * (len(self.by_source) + 1)
        if _differ(sum(share["percent"] for share in self.by_source), self.similar_pct, allowed):
            raise ValueError("the by_source percentages don't match similar_pct")
        return self
