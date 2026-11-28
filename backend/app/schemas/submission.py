from app.models.enums import SubmissionStatus
from app.schemas.assignment import GradeOut
from app.schemas.common import ORMModel, UTCDateTime


class AssignmentRef(ORMModel):
    id: int
    title: str
    deadline: UTCDateTime
    max_marks: int


class StudentRef(ORMModel):
    id: int
    full_name: str
    email: str


class SubmissionOut(ORMModel):
    id: int
    attempt: int
    file_name: str
    file_size: int
    content_type: str
    status: SubmissionStatus
    submitted_at: UTCDateTime
    assignment: AssignmentRef
    is_latest: bool = True


class TeacherSubmissionOut(SubmissionOut):
    student: StudentRef
    sha256: str
    grade: GradeOut | None = None
