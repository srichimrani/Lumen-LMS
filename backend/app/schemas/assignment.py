from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.time import to_naive_utc
from app.models.enums import GradeStatus, SubmissionStatus
from app.schemas.common import ORMModel, UTCDateTime

FileType = Literal["pdf", "docx"]
# pending: not submitted, deadline ahead · submitted/late: awaiting grade · missing: deadline passed, nothing submitted
WorkState = Literal["pending", "submitted", "late", "missing", "graded"]


class AssignmentIn(BaseModel):
    course_id: int
    title: str
    description: str
    instructions: str | None = None
    deadline: datetime
    max_marks: int = Field(default=100, ge=1, le=1000)
    allowed_file_types: list[FileType] = Field(default_factory=lambda: ["pdf", "docx"])
    allow_late_submissions: bool = False
    is_published: bool = False

    @field_validator("title")
    @classmethod
    def _title(cls, v: str) -> str:
        v = " ".join(v.split())
        if not 3 <= len(v) <= 200:
            raise ValueError("Title must be between 3 and 200 characters.")
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str) -> str:
        v = v.strip()
        if len(v) < 10:
            raise ValueError("Description must be at least 10 characters.")
        if len(v) > 2000:
            raise ValueError("Description must be at most 2,000 characters.")
        return v

    @field_validator("instructions")
    @classmethod
    def _instr(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if len(v) > 20000:
            raise ValueError("Instructions must be at most 20,000 characters.")
        return v or None

    @field_validator("allowed_file_types")
    @classmethod
    def _types(cls, v: list[str]) -> list[str]:
        v = sorted(set(v), key=["pdf", "docx"].index)
        if not v:
            raise ValueError("Choose at least one file type.")
        return v

    @field_validator("deadline")
    @classmethod
    def _deadline(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("Deadline must include a timezone.")
        return to_naive_utc(v)


class TeacherRef(ORMModel):
    id: int
    full_name: str


class CourseRef(ORMModel):
    id: int
    code: str
    name: str


class AttachmentOut(ORMModel):
    id: int
    file_name: str
    file_size: int
    content_type: str
    uploaded_at: UTCDateTime


class LatestSubmission(ORMModel):
    id: int
    attempt: int
    file_name: str
    status: SubmissionStatus
    submitted_at: UTCDateTime


class GradeOut(ORMModel):
    marks: float | None
    feedback: str | None
    status: GradeStatus
    submission_id: int | None
    graded_at: UTCDateTime
    released_at: UTCDateTime | None


class GradeIn(BaseModel):
    marks: float | None = Field(default=None, ge=0)
    feedback: str | None = None
    status: GradeStatus

    @field_validator("feedback")
    @classmethod
    def _fb(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if len(v) > 5000:
            raise ValueError("Feedback must be at most 5,000 characters.")
        return v or None


class AssignmentOut(ORMModel):
    id: int
    title: str
    description: str
    instructions: str | None
    deadline: UTCDateTime
    max_marks: int
    allowed_file_types: list[str]
    allow_late_submissions: bool
    is_published: bool
    published_at: UTCDateTime | None
    course: CourseRef
    teacher: TeacherRef
    attachments: list[AttachmentOut]
    created_at: UTCDateTime
    updated_at: UTCDateTime

    @field_validator("allowed_file_types", mode="before")
    @classmethod
    def _split(cls, v: object) -> object:
        return [t for t in v.split(",") if t] if isinstance(v, str) else v


class StudentAssignmentOut(AssignmentOut):
    latest_submission: LatestSubmission | None
    attempts: int
    can_submit: bool
    state: WorkState
    grade: GradeOut | None  # only released grades
    # False when the student has left the course and is viewing their own past work (read-only).
    course_enrolled: bool = True


class AssignmentStats(BaseModel):
    enrolled: int
    submitted: int  # students with at least one submission
    late: int
    missing: int
    graded: int
    needs_grading: int
    average_marks: float | None


class TeacherAssignmentOut(AssignmentOut):
    submission_count: int  # distinct students who submitted
    stats: AssignmentStats
    is_owner: bool = True


class RosterStudent(ORMModel):
    id: int
    full_name: str
    email: str


class RosterRow(BaseModel):
    student: RosterStudent
    state: WorkState
    attempts: int
    latest_submission: LatestSubmission | None
    grade: GradeOut | None
    enrolled: bool
