import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_session, get_current_user
from app.core.security import hash_password, hash_token, needs_rehash, new_token, verify_password
from app.core.time import utcnow
from app.models import AuthSession, LoginAttempt, PasswordResetToken, RegistrationAttempt, User, UserRole
from app.schemas.common import Message
from app.schemas.user import (
    ForgotPasswordIn,
    ForgotPasswordOut,
    LoginIn,
    RegisterIn,
    TeacherRegisterIn,
    ResetPasswordIn,
    ResetPasswordOut,
    UserOut,
)
from app.services.email import (
    EmailDeliveryFailed,
    EmailNotConfigured,
    password_reset_email,
    send_email,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
settings = get_settings()
log = logging.getLogger("lms.auth")


def _client_ip(request: Request) -> str | None:
    return request.client.host if request.client else None


def _start_session(db: Session, user: User, request: Request, response: Response) -> None:
    token = new_token()
    db.add(
        AuthSession(
            user_id=user.id,
            token_hash=hash_token(token),
            user_agent=(request.headers.get("user-agent") or "")[:300],
            expires_at=utcnow() + timedelta(days=settings.session_days),
        )
    )
    db.commit()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(settings.session_cookie_name, path="/", samesite="lax")


def _create_account(
    db: Session, request: Request, response: Response, body: RegisterIn, role: UserRole, department: str | None = None
) -> User:
    """Shared by both sign-up forms. The role comes from which endpoint was called, never from the request body."""
    ip = _client_ip(request)
    window_start = utcnow() - timedelta(minutes=settings.register_window_minutes)
    recent = db.scalar(
        select(func.count(RegistrationAttempt.id)).where(
            RegistrationAttempt.ip_address == ip, RegistrationAttempt.created_at >= window_start
        )
    )
    if recent >= settings.register_max_per_ip:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Too many accounts were created from this network recently. Please try again later.",
        )
    if db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    user = User(
        full_name=body.full_name,
        email=body.email,
        password_hash=hash_password(body.password),
        role=role,
        department=department,
    )
    db.add(user)
    db.add(RegistrationAttempt(ip_address=ip))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists.")
    log.info("New %s account %s", role.value, user.id)
    _start_session(db, user, request, response)
    return user


@router.post("/register", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Student sign-up. Always creates a student account."""
    return _create_account(db, request, response, body, UserRole.student)


@router.post("/register/teacher", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def register_teacher(body: TeacherRegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    """Teacher sign-up. Always creates a teacher account."""
    return _create_account(db, request, response, body, UserRole.teacher, body.department)


@router.post("/login", response_model=UserOut)
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    window_start = utcnow() - timedelta(minutes=settings.login_window_minutes)
    recent_failures = db.scalar(
        select(func.count(LoginAttempt.id)).where(
            LoginAttempt.email == body.email, LoginAttempt.created_at >= window_start
        )
    )
    if recent_failures >= settings.login_max_attempts:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Too many failed attempts. Please wait {settings.login_window_minutes} minutes and try again.",
        )

    user = db.scalar(select(User).where(User.email == body.email))
    if not verify_password(body.password, user.password_hash if user else None) or not (
        user and user.is_active
    ):
        db.add(LoginAttempt(email=body.email, ip_address=_client_ip(request)))
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password.")

    db.execute(delete(LoginAttempt).where(LoginAttempt.email == body.email))
    if body.portal is not None and body.portal != user.role:
        db.commit()
        if user.role == UserRole.teacher:
            msg = "This is a teacher account. Please use Teacher sign in."
        else:
            msg = "This is a student account. Please use Student sign in."
        raise HTTPException(status.HTTP_403_FORBIDDEN, msg)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    _start_session(db, user, request, response)
    return user


@router.post("/logout", response_model=Message)
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    token = request.cookies.get(settings.session_cookie_name)
    if token:
        db.execute(
            update(AuthSession)
            .where(AuthSession.token_hash == hash_token(token), AuthSession.revoked_at.is_(None))
            .values(revoked_at=utcnow())
        )
        db.commit()
    _clear_cookie(response)
    return Message(message="Signed out.")


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.post("/forgot-password", response_model=ForgotPasswordOut)
def forgot_password(body: ForgotPasswordIn, db: Session = Depends(get_db)):
    if not settings.email_configured and not settings.console_reset_links:
        # Be honest: nothing can be sent. Same answer for every email, so no account enumeration.
        return ForgotPasswordOut(
            delivery="unavailable",
            message=(
                "Password reset emails are not set up on this server yet, so no email was sent. "
                "Please contact your course administrator to reset your password."
            ),
        )

    user = db.scalar(select(User).where(User.email == body.email, User.is_active.is_(True)))
    if user is not None:
        now = utcnow()
        # Invalidate any earlier unused links so only the newest one works.
        db.execute(
            update(PasswordResetToken)
            .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
            .values(used_at=now)
        )
        token = new_token()
        db.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=hash_token(token),
                expires_at=now + timedelta(minutes=settings.reset_token_minutes),
            )
        )
        db.commit()
        link = f"{settings.frontend_url.rstrip('/')}/reset-password?token={token}"
        if settings.email_configured:
            subject, text = password_reset_email(user.full_name, link, settings.reset_token_minutes)
            try:
                send_email(user.email, subject, text)
            except (EmailDeliveryFailed, EmailNotConfigured):
                raise HTTPException(
                    status.HTTP_503_SERVICE_UNAVAILABLE,
                    "We couldn't send the reset email right now. Please try again later.",
                )
        else:
            log.warning("DEV ONLY - password reset link for %s: %s", user.email, link)
            print(f"\n[DEV ONLY] Password reset link for {user.email}:\n{link}\n", flush=True)

    if settings.email_configured:
        return ForgotPasswordOut(
            delivery="email",
            message="If an account exists for that email, we've sent a link to reset the password.",
        )
    return ForgotPasswordOut(
        delivery="console",
        message=(
            "Email delivery isn't configured. Development mode is on, so if an account exists "
            "the reset link was printed in the backend server console instead of being emailed."
        ),
    )


def _valid_reset_token(db: Session, token: str) -> PasswordResetToken:
    record = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_token(token)))
    if record is None or record.used_at is not None or record.expires_at <= utcnow():
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "This reset link is invalid or has expired. Please request a new one.",
        )
    return record


@router.get("/reset-password/validate", response_model=Message)
def validate_reset_token(token: str, db: Session = Depends(get_db)):
    _valid_reset_token(db, token)
    return Message(message="Token is valid.")


@router.post("/reset-password", response_model=ResetPasswordOut)
def reset_password(body: ResetPasswordIn, db: Session = Depends(get_db)):
    record = _valid_reset_token(db, body.token)
    now = utcnow()
    record.used_at = now
    record.user.password_hash = hash_password(body.new_password)
    # Sign out everywhere: whoever had the old password loses access.
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == record.user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == record.user.email))
    db.commit()
    return ResetPasswordOut(message="Your password has been reset. You can now sign in.", role=record.user.role)


# Re-exported for the users router.
__all__ = ["router", "get_current_session"]
