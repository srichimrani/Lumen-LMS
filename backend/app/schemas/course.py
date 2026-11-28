import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import ORMModel, UTCDateTime


CODE_RE = re.compile(r"[A-Z0-9_-]{4,32}")


def clean_enrollment_code(v: str | None) -> str | None:
    """Codes are case-insensitive: stored and compared upper-case, without surrounding spaces."""
    if v is None:
        return None
    v = v.strip().upper()
    return v or None


class CourseIn(BaseModel):
    code: str
    name: str
    description: str | None = None
    # Enrollment settings
    enrollment_open: bool = True
    require_code: bool = False
    # Only sent when setting or changing the code. Blank on edit keeps the current code.
    enrollment_code: str | None = None

    @field_validator("enrollment_code")
    @classmethod
    def _enroll_code(cls, v: str | None) -> str | None:
        v = clean_enrollment_code(v)
        if v is not None and not CODE_RE.fullmatch(v):
            raise ValueError("Use 4 to 32 letters, numbers, dashes or underscores, e.g. DSA2026.")
        return v

    @field_validator("code")
    @classmethod
    def _code(cls, v: str) -> str:
        v = v.strip().upper()
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9 _-]{1,19}", v):
            raise ValueError("Use 2 to 20 letters, numbers, spaces or dashes, e.g. CS-471.")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.split())
        if not 3 <= len(v) <= 150:
            raise ValueError("Course name must be between 3 and 150 characters.")
        return v

    @field_validator("description")
    @classmethod
    def _desc(cls, v: str | None) -> str | None:
        v = (v or "").strip()
        if len(v) > 2000:
            raise ValueError("Description must be at most 2,000 characters.")
        return v or None


class CourseOut(ORMModel):
    id: int
    code: str
    name: str
    description: str | None
    student_count: int
    assignment_count: int
    enrollment_open: bool
    # Whether a code is needed. The code itself is never returned, not even to the teacher.
    requires_code: bool
    created_at: UTCDateTime


class EnrollIn(BaseModel):
    """Add students by email (any registered student) or by id (students already in one of your classes)."""

    emails: list[str] = Field(default_factory=list, max_length=200)
    student_ids: list[int] = Field(default_factory=list, max_length=500)

    @field_validator("emails")
    @classmethod
    def _emails(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for e in v:
            e = e.strip().lower()
            if e and e not in out:
                out.append(e)
        return out

    @model_validator(mode="after")
    def _some(self) -> "EnrollIn":
        if not self.emails and not self.student_ids:
            raise ValueError("Enter at least one student email.")
        return self


class EnrollOut(BaseModel):
    message: str
    enrolled: int
    not_found: list[str]


class CourseStudent(ORMModel):
    id: int
    full_name: str
    email: str
    enrolled_at: UTCDateTime
    status: Literal["active", "left", "removed"] = "active"
    # When a former student left or was removed
    ended_at: UTCDateTime | None = None


# ---------- Student side ----------

class Instructor(BaseModel):
    full_name: str
    department: str | None


class CatalogCourse(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    instructor: Instructor
    student_count: int
    assignment_count: int
    enrollment_open: bool
    requires_code: bool
    is_enrolled: bool
    enrolled_at: UTCDateTime | None = None
    open_assignments: int = 0
    created_at: UTCDateTime


class SelfEnrollIn(BaseModel):
    code: str | None = None

    @field_validator("code")
    @classmethod
    def _code(cls, v: str | None) -> str | None:
        v = clean_enrollment_code(v)
        if v is not None and len(v) > 64:
            raise ValueError("That code is too long.")
        return v
