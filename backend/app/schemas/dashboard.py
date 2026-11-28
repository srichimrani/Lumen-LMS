from pydantic import BaseModel

from app.schemas.assignment import CourseRef, GradeOut, RosterRow, StudentAssignmentOut, TeacherAssignmentOut, WorkState
from app.schemas.common import UTCDateTime
from app.schemas.submission import SubmissionOut, TeacherSubmissionOut
from app.schemas.user import StudentListItem


class StudentGradeRow(BaseModel):
    assignment_id: int
    title: str
    course: CourseRef
    max_marks: int
    marks: float | None
    feedback: str | None
    released_at: UTCDateTime | None


class StudentDashboard(BaseModel):
    total_assignments: int
    pending: int
    submitted: int
    overdue: int
    course_count: int
    upcoming: list[StudentAssignmentOut]
    recent_submissions: list[SubmissionOut]
    recent_grades: list[StudentGradeRow]


class TeacherDashboard(BaseModel):
    total_students: int
    total_assignments: int
    total_submissions: int
    needs_grading: int
    course_count: int
    draft_count: int
    upcoming: list[TeacherAssignmentOut]
    recent_submissions: list[TeacherSubmissionOut]


class StudentPerformanceRow(BaseModel):
    assignment_id: int
    title: str
    course: CourseRef
    deadline: UTCDateTime
    max_marks: int
    state: WorkState
    attempts: int
    grade: GradeOut | None


class StudentPerformance(BaseModel):
    student: StudentListItem
    rows: list[StudentPerformanceRow]
    average_percentage: float | None
    completed: int
    total: int


__all__ = ["RosterRow", "StudentGradeRow", "StudentDashboard", "TeacherDashboard", "StudentPerformance"]
