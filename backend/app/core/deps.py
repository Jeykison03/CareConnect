"""Who is calling, and which patients may they see. Every protected route goes through this file."""

from typing import Annotated
from uuid import UUID

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.errors import AppError, forbidden, not_found
from app.core.security import decode_access_token
from app.models import CareTeamMember, Patient, Role, User
from app.services import audit

DB = Annotated[Session, Depends(get_db)]
_bearer = HTTPBearer(auto_error=False)


def current_user(db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    claims = decode_access_token(credentials.credentials) if credentials else None
    user = db.get(User, UUID(claims["sub"])) if claims else None
    # Checked on every request, so deactivating an account or changing a password takes effect at once.
    if not claims or not user or not user.is_active or user.token_version != claims["ver"]:
        raise AppError(401, "not_authenticated", "Please sign in again.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def require(*roles: Role):
    def dependency(user: CurrentUser) -> User:
        if user.role not in roles:
            raise forbidden()
        return user

    return dependency


AdminUser = Annotated[User, Depends(require(Role.ADMIN))]
DoctorUser = Annotated[User, Depends(require(Role.DOCTOR))]
PatientUser = Annotated[User, Depends(require(Role.PATIENT))]
ClinicalUser = Annotated[User, Depends(require(Role.DOCTOR, Role.NURSE))]
RecordUser = Annotated[User, Depends(require(Role.DOCTOR, Role.NURSE, Role.PATIENT))]


def assigned_patient_ids(user: User) -> Select:
    """Subquery of the patients this member of staff currently cares for."""
    return select(CareTeamMember.patient_id).where(CareTeamMember.user_id == user.id, CareTeamMember.ended_at.is_(None))


def own_patient(db: Session, user: User) -> Patient:
    patient = db.scalar(select(Patient).where(Patient.user_id == user.id))
    if not patient:
        raise not_found("Patient profile")
    return patient


def visible_patient_ids(db: Session, user: User) -> Select:
    if user.role is Role.PATIENT:
        return select(Patient.id).where(Patient.user_id == user.id)
    if user.role in (Role.DOCTOR, Role.NURSE):
        return assigned_patient_ids(user)
    raise forbidden("Administrators cannot open medical records.")


def authorize_patient(
    db: Session, user: User, patient_id: UUID, action: str, request: Request | None = None
) -> Patient:
    """Return the patient, or fail. Both allowed and refused attempts are audited.

    Refusals answer "not found", so nobody can probe which patients exist.
    """
    if user.role is Role.ADMIN:
        audit.record(db, user, action, "patient", patient_id, outcome="denied", request=request)
        db.commit()
        raise forbidden("Administrators cannot open medical records.")
    patient = db.scalar(select(Patient).where(Patient.id == patient_id, Patient.id.in_(visible_patient_ids(db, user))))
    if not patient:
        audit.record(db, user, action, "patient", patient_id, outcome="denied", request=request)
        db.commit()
        raise not_found("Patient")
    audit.record(db, user, action, "patient", patient_id, patient_id=patient.id, request=request)
    db.commit()  # reads are audited too, and nothing else would save the entry
    return patient


class Page:
    def __init__(self, page: int = Query(1, ge=1), size: int = Query(20, ge=1, le=100)):
        self.page, self.size = page, size

    def run(self, db: Session, query: Select) -> tuple[list, int]:
        total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery())) or 0
        rows = db.execute(query.limit(self.size).offset((self.page - 1) * self.size)).unique().all()
        return rows, total


Paging = Annotated[Page, Depends()]


def paged(items: list, total: int, page: Page) -> dict:
    return {"items": items, "total": total, "page": page.page, "size": page.size}
