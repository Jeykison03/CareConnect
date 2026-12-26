"""Creating accounts, one-time codes, invitations and sessions."""

import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import BackgroundTasks, Response
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core import email
from app.core.clock import now
from app.core.config import get_settings
from app.core.errors import AppError, conflict
from app.core.security import create_access_token, hash_secret, new_code, new_token, secrets_match
from app.models import (
    CareTeamMember,
    CodePurpose,
    EmailCode,
    Invitation,
    Patient,
    RefreshToken,
    Role,
    User,
)

COOKIE = "careconnect_refresh"
MAX_CODE_ATTEMPTS = 5
RESEND_SECONDS = 45


def create_user(db: Session, address: str, name: str, role: Role, password_hash: str | None = None) -> User:
    if db.scalar(select(User.id).where(User.email == address)):
        raise conflict("An account with this email address already exists.")
    user = User(email=address, full_name=name, role=role, password_hash=password_hash)
    db.add(user)
    db.flush()
    return user


def new_record_number(db: Session) -> str:
    while True:
        number = f"CC-{secrets.randbelow(10**8):08d}"
        if not db.scalar(select(Patient.id).where(Patient.record_number == number)):
            return number


def invite(db: Session, user: User, created_by: UUID | None, tasks: BackgroundTasks) -> None:
    db.execute(
        update(Invitation).where(Invitation.user_id == user.id, Invitation.used_at.is_(None)).values(used_at=now())
    )
    token = new_token()
    db.add(
        Invitation(
            user_id=user.id,
            token_hash=hash_secret(token),
            created_by=created_by,
            expires_at=now() + timedelta(hours=get_settings().invitation_hours),
        )
    )
    tasks.add_task(email.send_invitation, user.email, user.full_name, token)


def find_invitation(db: Session, token: str) -> Invitation:
    invitation = db.scalar(select(Invitation).where(Invitation.token_hash == hash_secret(token)))
    if not invitation or invitation.used_at or invitation.expires_at < now():
        raise AppError(
            400,
            "invalid_invitation",
            "This activation link is no longer valid. Ask your care organisation for a new one.",
        )
    return invitation


def issue_code(db: Session, user: User, purpose: CodePurpose, tasks: BackgroundTasks) -> bool:
    """Send a fresh code unless one went out moments ago. Older codes stop working."""
    newest = db.scalar(
        select(func.max(EmailCode.created_at)).where(EmailCode.user_id == user.id, EmailCode.purpose == purpose)
    )
    if newest and newest > now() - timedelta(seconds=RESEND_SECONDS):
        return False
    db.execute(
        update(EmailCode)
        .where(EmailCode.user_id == user.id, EmailCode.purpose == purpose, EmailCode.used_at.is_(None))
        .values(used_at=now())
    )
    code = new_code()
    db.add(
        EmailCode(
            user_id=user.id,
            purpose=purpose,
            code_hash=hash_secret(code),
            created_at=now(),
            expires_at=now() + timedelta(minutes=get_settings().email_code_minutes),
        )
    )
    tasks.add_task(email.send_code, user.email, code, purpose.value)
    return True


def redeem_code(db: Session, user: User | None, purpose: CodePurpose, code: str) -> None:
    error = AppError(400, "invalid_code", "That code is not correct or has expired. Request a new one.")
    if not user:
        raise error
    record = db.scalar(
        select(EmailCode)
        .where(
            EmailCode.user_id == user.id,
            EmailCode.purpose == purpose,
            EmailCode.used_at.is_(None),
            EmailCode.expires_at > now(),
        )
        .order_by(EmailCode.created_at.desc())
        .limit(1)
        .with_for_update()
    )
    if not record or record.attempts >= MAX_CODE_ATTEMPTS:
        raise error
    record.attempts += 1
    if not secrets_match(code, record.code_hash):
        db.commit()
        raise error
    record.used_at = now()


def start_session(db: Session, response: Response, user: User, family: UUID | None = None) -> str:
    settings = get_settings()
    token = new_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            family=family or uuid4(),
            token_hash=hash_secret(token),
            expires_at=now() + timedelta(days=settings.refresh_token_days),
        )
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=settings.refresh_token_days * 86400,
        path="/api/auth",
        httponly=True,
        samesite="strict",
        secure=settings.is_deployed,
    )
    return create_access_token(user.id, user.role.value, user.token_version)


def end_all_sessions(db: Session, user: User) -> None:
    user.token_version += 1
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now())
    )


def assign(db: Session, patient: Patient, staff: User, assigned_by: UUID | None) -> bool:
    """Add staff to a care team. Returns False when already assigned."""
    profile = staff.doctor or staff.nurse
    if not staff.is_active or profile is None:
        raise AppError(400, "invalid_staff", "Choose an active doctor or nurse.")
    if patient.hospital_id is None:
        patient.hospital_id = profile.hospital_id
    if profile.hospital_id != patient.hospital_id:
        raise AppError(400, "wrong_hospital", "Staff must belong to the patient's hospital.")
    if db.scalar(
        select(CareTeamMember.id).where(
            CareTeamMember.patient_id == patient.id,
            CareTeamMember.user_id == staff.id,
            CareTeamMember.ended_at.is_(None),
        )
    ):
        return False
    db.add(CareTeamMember(patient_id=patient.id, user_id=staff.id, assigned_by=assigned_by))
    return True
