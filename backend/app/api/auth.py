from datetime import date, timedelta
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Request, Response
from pydantic import Field, field_validator
from sqlalchemy import select, update

from app.core.clock import now, today
from app.core.config import get_settings
from app.core.deps import DB, CurrentUser
from app.core.errors import AppError
from app.core.ratelimit import rate_limit
from app.core.security import hash_password, hash_secret, verify_password
from app.models import CodePurpose, ConsentKind, ConsentRecord, Patient, RefreshToken, Role, Sex, User
from app.schemas import Email, Input, Name, Output, Password
from app.services import accounts, audit

router = APIRouter(prefix="/auth", tags=["Authentication"])
NOTICE_VERSION = "2026-12"
strict = Depends(rate_limit(10, 60))


class LoginIn(Input):
    email: Email
    password: str = Field(max_length=128)


class RegisterIn(Input):
    email: Email
    full_name: Name
    password: Password
    date_of_birth: date
    sex: Sex = Sex.UNDISCLOSED
    accept_data_processing: bool
    accept_ai_analysis: bool = False

    @field_validator("date_of_birth")
    @classmethod
    def plausible_birth_date(cls, value: date) -> date:
        if not date(1900, 1, 1) <= value <= today():
            raise ValueError("Enter a valid date of birth.")
        return value


class EmailIn(Input):
    email: Email


class CodeIn(EmailIn):
    code: str = Field(pattern=r"^\d{6}$")


class ResetIn(CodeIn):
    password: Password


class TokenIn(Input):
    token: str = Field(min_length=20, max_length=100)


class ActivateIn(TokenIn):
    password: Password
    accept_data_processing: bool = False
    accept_ai_analysis: bool = False


class ChangePasswordIn(Input):
    current_password: str = Field(max_length=128)
    new_password: Password


class UserOut(Output):
    id: UUID
    email: str
    full_name: str
    role: Role


class SessionOut(Output):
    access_token: str
    user: UserOut


class DetailOut(Output):
    message: str


def session(db: DB, request: Request, response: Response, user: User, action: str) -> SessionOut:
    user.failed_logins, user.locked_until, user.last_login_at = 0, None, now()
    token = accounts.start_session(db, response, user)
    audit.record(db, user, action, "session", request=request)
    db.commit()
    return SessionOut(access_token=token, user=UserOut.model_validate(user))


def by_email(db: DB, address: str) -> User | None:
    return db.scalar(select(User).where(User.email == address))


def save_consent(db: DB, patient: Patient, data: bool, ai: bool) -> None:
    if not data:
        raise AppError(400, "consent_required", "Consent to data processing is needed to use CareConnect.")
    for kind, granted in ((ConsentKind.DATA_PROCESSING, data), (ConsentKind.AI_ANALYSIS, ai)):
        db.add(ConsentRecord(patient_id=patient.id, kind=kind, granted=granted, notice_version=NOTICE_VERSION))


@router.post("/login", response_model=SessionOut, dependencies=[strict])
def login(body: LoginIn, db: DB, request: Request, response: Response, tasks: BackgroundTasks):
    settings = get_settings()
    user = by_email(db, body.email)
    wrong = AppError(401, "invalid_credentials", "The email address or password is not correct.")
    locked = bool(user and user.locked_until and user.locked_until > now())
    valid = verify_password(body.password, user.password_hash if user else None)
    if user is None:
        raise wrong
    if locked or not valid:
        if not locked:
            user.failed_logins += 1
            if user.failed_logins >= settings.max_failed_logins:
                user.locked_until = now() + timedelta(minutes=settings.lockout_minutes)
                user.failed_logins = 0
        audit.record(db, user, "login", "session", outcome="denied", request=request)
        db.commit()
        raise wrong
    if not user.is_active:
        raise AppError(403, "account_inactive", "This account is deactivated. Contact your administrator.")
    if not user.email_verified_at:
        accounts.issue_code(db, user, CodePurpose.VERIFY_EMAIL, tasks)
        db.commit()
        raise AppError(403, "email_not_verified", "Enter the code we sent to your email address.")
    return session(db, request, response, user, "login")


@router.post("/register", response_model=DetailOut, status_code=202, dependencies=[strict])
def register(body: RegisterIn, db: DB, request: Request, tasks: BackgroundTasks):
    """Patients can sign up themselves. They see nothing clinical until an administrator links them to staff."""
    message = DetailOut(message="We sent a six-digit code to your email address.")
    hashed = hash_password(body.password)
    if by_email(db, body.email):
        return message  # same answer either way, so addresses cannot be discovered
    user = accounts.create_user(db, body.email, body.full_name, Role.PATIENT, hashed)
    patient = Patient(
        user_id=user.id, record_number=accounts.new_record_number(db), date_of_birth=body.date_of_birth, sex=body.sex
    )
    db.add(patient)
    db.flush()
    save_consent(db, patient, body.accept_data_processing, body.accept_ai_analysis)
    accounts.issue_code(db, user, CodePurpose.VERIFY_EMAIL, tasks)
    audit.record(db, user, "register", "user", user.id, request=request)
    db.commit()
    return message


@router.post("/verify-email", response_model=SessionOut, dependencies=[strict])
def verify_email(body: CodeIn, db: DB, request: Request, response: Response):
    user = by_email(db, body.email)
    accounts.redeem_code(db, user if user and user.is_active else None, CodePurpose.VERIFY_EMAIL, body.code)
    user.email_verified_at = now()
    return session(db, request, response, user, "verify_email")


@router.post("/resend-code", response_model=DetailOut, status_code=202, dependencies=[strict])
def resend_code(body: EmailIn, db: DB, tasks: BackgroundTasks):
    user = by_email(db, body.email)
    if user and user.is_active and user.password_hash and not user.email_verified_at:
        accounts.issue_code(db, user, CodePurpose.VERIFY_EMAIL, tasks)
        db.commit()
    return DetailOut(message="If the address needs verification, a new code is on its way.")


@router.post("/forgot-password", response_model=DetailOut, status_code=202, dependencies=[strict])
def forgot_password(body: EmailIn, db: DB, tasks: BackgroundTasks):
    user = by_email(db, body.email)
    if user and user.is_active and user.password_hash:
        accounts.issue_code(db, user, CodePurpose.RESET_PASSWORD, tasks)
        db.commit()
    return DetailOut(message="If the address has an account, a reset code is on its way.")


@router.post("/reset-password", response_model=SessionOut, dependencies=[strict])
def reset_password(body: ResetIn, db: DB, request: Request, response: Response):
    user = by_email(db, body.email)
    accounts.redeem_code(db, user if user and user.is_active else None, CodePurpose.RESET_PASSWORD, body.code)
    user.password_hash = hash_password(body.password)
    user.email_verified_at = user.email_verified_at or now()
    accounts.end_all_sessions(db, user)
    return session(db, request, response, user, "reset_password")


@router.post("/invitation", dependencies=[strict])
def read_invitation(body: TokenIn, db: DB) -> UserOut:
    return UserOut.model_validate(db.get(User, accounts.find_invitation(db, body.token).user_id))


@router.post("/activate", response_model=SessionOut, dependencies=[strict])
def activate(body: ActivateIn, db: DB, request: Request, response: Response):
    invitation = accounts.find_invitation(db, body.token)
    user = db.get(User, invitation.user_id)
    if not user.is_active:
        raise AppError(403, "account_inactive", "This account is deactivated. Contact your administrator.")
    if user.patient:
        save_consent(db, user.patient, body.accept_data_processing, body.accept_ai_analysis)
    user.password_hash = hash_password(body.password)
    user.email_verified_at = now()  # opening the emailed link proves the address is theirs
    invitation.used_at = now()
    return session(db, request, response, user, "activate_account")


@router.post("/refresh", response_model=SessionOut)
def refresh(db: DB, response: Response, careconnect_refresh: Annotated[str | None, Cookie()] = None):
    expired = AppError(401, "not_authenticated", "Please sign in again.")
    record = careconnect_refresh and db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_secret(careconnect_refresh)).with_for_update()
    )
    if not record:
        raise expired
    user = db.get(User, record.user_id)
    if record.revoked_at:
        # A used token came back. Within a few seconds that is two browser tabs racing;
        # later it suggests theft, so the whole family is cancelled.
        if record.revoked_at < now() - timedelta(seconds=20):
            db.execute(
                update(RefreshToken)
                .where(RefreshToken.family == record.family, RefreshToken.revoked_at.is_(None))
                .values(revoked_at=now())
            )
            db.commit()
            raise expired
        if not db.scalar(
            select(RefreshToken.id)
            .where(RefreshToken.family == record.family, RefreshToken.revoked_at.is_(None))
            .limit(1)
        ):
            raise expired  # signed out
    if record.expires_at < now() or not user.is_active:
        raise expired
    record.revoked_at = record.revoked_at or now()
    token = accounts.start_session(db, response, user, record.family)
    db.commit()
    return SessionOut(access_token=token, user=UserOut.model_validate(user))


@router.post("/logout", status_code=204)
def logout(db: DB, response: Response, careconnect_refresh: Annotated[str | None, Cookie()] = None):
    if careconnect_refresh:
        family = (
            select(RefreshToken.family)
            .where(RefreshToken.token_hash == hash_secret(careconnect_refresh))
            .scalar_subquery()
        )
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.family == family, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now())
            .execution_options(synchronize_session=False)
        )
        db.commit()
    response.delete_cookie(accounts.COOKIE, path="/api/auth")


@router.get("/me", response_model=UserOut)
def me(user: CurrentUser):
    return user


@router.post("/change-password", response_model=SessionOut, dependencies=[strict])
def change_password(body: ChangePasswordIn, user: CurrentUser, db: DB, request: Request, response: Response):
    if not verify_password(body.current_password, user.password_hash):
        raise AppError(400, "invalid_credentials", "Your current password is not correct.")
    user.password_hash = hash_password(body.new_password)
    accounts.end_all_sessions(db, user)
    return session(db, request, response, user, "change_password")
