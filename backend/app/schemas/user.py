from pydantic import BaseModel, EmailStr, field_validator, model_validator

from app.models.enums import UserRole
from app.schemas.common import FullName, ORMModel, Password, UTCDateTime


class UserOut(ORMModel):
    id: int
    full_name: str
    email: str
    role: UserRole
    department: str | None = None
    created_at: UTCDateTime
    updated_at: UTCDateTime


class RegisterIn(BaseModel):
    full_name: FullName
    email: EmailStr
    password: Password
    confirm_password: str

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()

    @model_validator(mode="after")
    def _match(self) -> "RegisterIn":
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


def _clean_department(v: str | None) -> str | None:
    if v is None:
        return None
    v = " ".join(v.split())
    if len(v) > 120:
        raise ValueError("Department must be 120 characters or fewer.")
    return v or None


class TeacherRegisterIn(RegisterIn):
    department: str | None = None

    @field_validator("department")
    @classmethod
    def _dept(cls, v: str | None) -> str | None:
        return _clean_department(v)


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    # Which sign-in portal the request came from. Only used to reject a mismatch;
    # the role that is granted always comes from the database.
    portal: UserRole | None = None

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class ProfileUpdateIn(BaseModel):
    """Only these fields can be changed. Anything else in the request, such as `role`, is ignored."""

    full_name: FullName
    email: EmailStr
    department: str | None = None

    @field_validator("department")
    @classmethod
    def _dept(cls, v: str | None) -> str | None:
        return _clean_department(v)

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class ChangePasswordIn(BaseModel):
    current_password: str
    new_password: Password
    confirm_password: str

    @model_validator(mode="after")
    def _match(self) -> "ChangePasswordIn":
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        if self.new_password == self.current_password:
            raise ValueError("New password must be different from the current password.")
        return self


class ForgotPasswordIn(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def _lower(cls, v: str) -> str:
        return v.lower()


class ForgotPasswordOut(BaseModel):
    # "email": a message was sent if the account exists.
    # "console": development fallback, link printed in the server console.
    # "unavailable": email delivery is not configured; nothing was sent.
    delivery: str
    message: str


class ResetPasswordIn(BaseModel):
    token: str
    new_password: Password
    confirm_password: str

    @model_validator(mode="after")
    def _match(self) -> "ResetPasswordIn":
        if self.new_password != self.confirm_password:
            raise ValueError("Passwords do not match.")
        return self


class CourseTag(ORMModel):
    id: int
    code: str
    name: str


class StudentListItem(ORMModel):
    id: int
    full_name: str
    email: str
    created_at: UTCDateTime
    submission_count: int
    last_submission_at: UTCDateTime | None
    courses: list[CourseTag] = []


class ResetPasswordOut(BaseModel):
    message: str
    # Lets the page send the user to the right sign-in portal afterwards.
    role: UserRole
