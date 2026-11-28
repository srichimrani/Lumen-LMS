from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_session
from app.core.security import hash_password, verify_password
from app.core.time import utcnow
from app.models import AuthSession, User, UserRole
from app.schemas.common import Message
from app.schemas.user import ChangePasswordIn, ProfileUpdateIn, UserOut

router = APIRouter(prefix="/api/users/me", tags=["profile"])


@router.put("", response_model=UserOut)
def update_profile(
    body: ProfileUpdateIn,
    session: AuthSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user = session.user
    if body.email != user.email and db.scalar(select(User.id).where(User.email == body.email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Another account already uses this email.")
    user.full_name = body.full_name
    user.email = body.email
    if user.role == UserRole.teacher and "department" in body.model_fields_set:
        user.department = body.department
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Another account already uses this email.")
    db.refresh(user)
    return user


@router.post("/password", response_model=Message)
def change_password(
    body: ChangePasswordIn,
    session: AuthSession = Depends(get_current_session),
    db: Session = Depends(get_db),
):
    user = session.user
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Your current password is incorrect.")
    user.password_hash = hash_password(body.new_password)
    # Keep this session, sign out all others.
    db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user.id,
            AuthSession.id != session.id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )
    db.commit()
    return Message(message="Password updated. Other devices have been signed out.")
