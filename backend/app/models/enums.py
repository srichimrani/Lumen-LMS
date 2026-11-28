import enum


class UserRole(str, enum.Enum):
    student = "student"
    teacher = "teacher"


class SubmissionStatus(str, enum.Enum):
    submitted = "submitted"  # received on time
    late = "late"  # received after the deadline (only when the assignment allows it)


class GradeStatus(str, enum.Enum):
    in_review = "in_review"  # draft: visible to teachers only
    graded = "graded"  # released to the student
