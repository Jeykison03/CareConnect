"""Administrator routes: people, hospitals, assignments, settings and audit. No clinical data."""

from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Query, Request
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased, joinedload

from app.core.clock import now
from app.core.deps import DB, AdminUser, CurrentUser, Paging, paged
from app.core.errors import AppError, conflict, forbidden, not_found
from app.models import (
    AppSetting,
    AuditLog,
    CareTeamMember,
    Department,
    Doctor,
    Episode,
    EpisodeStatus,
    Hospital,
    Nurse,
    Patient,
    Role,
    User,
)
from app.schemas import Email, Input, Name, Output, Phone, Short
from app.services import accounts, audit, settings_store

admin = APIRouter(prefix="/admin", tags=["Administration"])
hospitals = APIRouter(prefix="/hospitals", tags=["Hospitals"])
doctors = APIRouter(prefix="/doctors", tags=["Doctors"])
nurses = APIRouter(prefix="/nurses", tags=["Nurses"])
audit_logs = APIRouter(prefix="/audit-logs", tags=["Audit logs"])


# ---------- hospitals ----------
class HospitalIn(Input):
    name: Short
    city: Short
    phone: Phone | None = None


class HospitalPatch(Input):
    name: Short | None = None
    city: Short | None = None
    phone: Phone | None = None
    is_active: bool | None = None


class DepartmentIn(Input):
    name: Short


class DepartmentOut(Output):
    id: UUID
    name: str


class HospitalOut(Output):
    id: UUID
    name: str
    city: str
    phone: str | None
    is_active: bool
    departments: list[DepartmentOut]


@hospitals.get("", response_model=list[HospitalOut])
def list_hospitals(db: DB, user: CurrentUser):
    query = select(Hospital).options(joinedload(Hospital.departments)).order_by(Hospital.name)
    if user.role is Role.PATIENT:
        raise forbidden()
    return db.scalars(query).unique().all()


@hospitals.post("", response_model=HospitalOut, status_code=201)
def create_hospital(body: HospitalIn, db: DB, user: AdminUser, request: Request):
    if db.scalar(select(Hospital.id).where(func.lower(Hospital.name) == body.name.lower())):
        raise conflict("A hospital with this name already exists.")
    hospital = Hospital(**body.model_dump())
    db.add(hospital)
    db.flush()
    audit.record(db, user, "create", "hospital", hospital.id, request=request)
    db.commit()
    return hospital


@hospitals.patch("/{hospital_id}", response_model=HospitalOut)
def update_hospital(hospital_id: UUID, body: HospitalPatch, db: DB, user: AdminUser, request: Request):
    hospital = db.get(Hospital, hospital_id)
    if not hospital:
        raise not_found("Hospital")
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None or key == "phone":
            setattr(hospital, key, value)
    audit.record(db, user, "update", "hospital", hospital.id, request=request)
    db.commit()
    return hospital


@hospitals.post("/{hospital_id}/departments", response_model=DepartmentOut, status_code=201)
def create_department(hospital_id: UUID, body: DepartmentIn, db: DB, user: AdminUser, request: Request):
    if not db.get(Hospital, hospital_id):
        raise not_found("Hospital")
    if db.scalar(
        select(Department.id).where(
            Department.hospital_id == hospital_id, func.lower(Department.name) == body.name.lower()
        )
    ):
        raise conflict("This department already exists.")
    department = Department(hospital_id=hospital_id, name=body.name)
    db.add(department)
    db.flush()
    audit.record(db, user, "create", "department", department.id, request=request)
    db.commit()
    return department


# ---------- staff ----------
class StaffIn(Input):
    email: Email
    full_name: Name
    hospital_id: UUID
    department_id: UUID | None = None
    license_number: str | None = None


class DoctorIn(StaffIn):
    specialty: Short
    can_register_patients: bool = False


class DoctorPatch(Input):
    can_register_patients: bool


def staff_out(profile: Doctor | Nurse, patients: int = 0) -> dict:
    user = profile.user
    return {
        "id": user.id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "is_active": user.is_active,
        "activated": user.email_verified_at is not None,
        "hospital": {"id": profile.hospital.id, "name": profile.hospital.name},
        "department": profile.department.name if profile.department else None,
        "specialty": getattr(profile, "specialty", None),
        "can_register_patients": getattr(profile, "can_register_patients", None),
        "patients": patients,
    }


def create_staff(
    db: DB, body: StaffIn, model: type, role: Role, user: User, tasks: BackgroundTasks, request: Request
) -> dict:
    if not db.get(Hospital, body.hospital_id):
        raise not_found("Hospital")
    if body.department_id:
        department = db.get(Department, body.department_id)
        if not department or department.hospital_id != body.hospital_id:
            raise AppError(400, "wrong_department", "Choose a department of the selected hospital.")
    account = accounts.create_user(db, body.email, body.full_name, role)
    profile = model(user_id=account.id, **body.model_dump(exclude={"email", "full_name"}))
    db.add(profile)
    accounts.invite(db, account, user.id, tasks)
    audit.record(db, user, "create", role.value, account.id, request=request)
    db.commit()
    db.refresh(profile)
    return staff_out(profile)


def list_staff(db: DB, model: type, page: Paging, search: str | None, hospital_id: UUID | None) -> dict:
    count = (
        select(func.count())
        .select_from(CareTeamMember)
        .where(CareTeamMember.user_id == model.user_id, CareTeamMember.ended_at.is_(None))
        .correlate(model)
        .scalar_subquery()
    )
    query = (
        select(model, count)
        .join(User, User.id == model.user_id)
        .options(joinedload(model.user), joinedload(model.hospital), joinedload(model.department))
        .order_by(User.full_name)
    )
    if search:
        query = query.where(
            or_(User.full_name.icontains(search, autoescape=True), User.email.icontains(search, autoescape=True))
        )
    if hospital_id:
        query = query.where(model.hospital_id == hospital_id)
    rows, total = page.run(db, query)
    return paged([staff_out(profile, n) for profile, n in rows], total, page)


def staff_visible_to(user: User, hospital_id: UUID | None) -> UUID | None:
    """Clinicians only see colleagues in their own hospital."""
    if user.role is Role.ADMIN:
        return hospital_id
    if user.role is Role.PATIENT:
        raise forbidden()
    return (user.doctor or user.nurse).hospital_id


@doctors.get("")
def get_doctors(
    db: DB,
    user: CurrentUser,
    page: Paging,
    search: str | None = Query(None, max_length=80),
    hospital_id: UUID | None = None,
):
    return list_staff(db, Doctor, page, search, staff_visible_to(user, hospital_id))


@doctors.post("", status_code=201)
def create_doctor(body: DoctorIn, db: DB, user: AdminUser, tasks: BackgroundTasks, request: Request):
    return create_staff(db, body, Doctor, Role.DOCTOR, user, tasks, request)


@doctors.patch("/{user_id}")
def update_doctor(user_id: UUID, body: DoctorPatch, db: DB, user: AdminUser, request: Request):
    profile = db.scalar(select(Doctor).where(Doctor.user_id == user_id))
    if not profile:
        raise not_found("Doctor")
    profile.can_register_patients = body.can_register_patients
    audit.record(db, user, "update_permissions", "doctor", user_id, request=request)
    db.commit()
    return staff_out(profile)


@nurses.get("")
def get_nurses(
    db: DB,
    user: CurrentUser,
    page: Paging,
    search: str | None = Query(None, max_length=80),
    hospital_id: UUID | None = None,
):
    return list_staff(db, Nurse, page, search, staff_visible_to(user, hospital_id))


@nurses.post("", status_code=201)
def create_nurse(body: StaffIn, db: DB, user: AdminUser, tasks: BackgroundTasks, request: Request):
    return create_staff(db, body, Nurse, Role.NURSE, user, tasks, request)


# ---------- accounts and assignments ----------
class StatusIn(Input):
    is_active: bool


class AssignIn(Input):
    patient_id: UUID
    user_id: UUID


class SettingIn(Input):
    value: dict | int


@admin.get("/stats")
def stats(db: DB, _: AdminUser):
    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(*where)) or 0

    unassigned = select(CareTeamMember.patient_id).where(CareTeamMember.ended_at.is_(None))
    week = func.date_trunc("week", Episode.created_at).label("week")
    return {
        "hospitals": count(Hospital, Hospital.is_active.is_(True)),
        "departments": count(Department),
        "doctors": count(Doctor),
        "nurses": count(Nurse),
        "patients": count(Patient),
        "active_episodes": count(Episode, Episode.status == EpisodeStatus.ACTIVE),
        "completed_episodes": count(Episode, Episode.status == EpisodeStatus.COMPLETED),
        "pending_activation": count(User, User.email_verified_at.is_(None)),
        "inactive_accounts": count(User, User.is_active.is_(False)),
        "patients_without_team": count(Patient, Patient.id.not_in(unassigned)),
        "episodes_by_week": [
            {"week": w.date(), "count": n}
            for w, n in db.execute(select(week, func.count()).group_by(week).order_by(week.desc()).limit(8))
        ][::-1],
        "by_hospital": [
            {"name": name, "patients": n}
            for name, n in db.execute(
                select(Hospital.name, func.count(Patient.id))
                .outerjoin(Patient)
                .group_by(Hospital.id)
                .order_by(func.count(Patient.id).desc())
                .limit(8)
            )
        ],
    }


@admin.get("/users")
def list_users(
    db: DB,
    _: AdminUser,
    page: Paging,
    search: str | None = Query(None, max_length=80),
    role: Role | None = None,
    is_active: bool | None = None,
):
    query = select(User).order_by(User.created_at.desc(), User.id)
    if search:
        query = query.where(
            or_(User.full_name.icontains(search, autoescape=True), User.email.icontains(search, autoescape=True))
        )
    if role:
        query = query.where(User.role == role)
    if is_active is not None:
        query = query.where(User.is_active == is_active)
    rows, total = page.run(db, query)
    return paged(
        [
            {
                "id": u.id,
                "full_name": u.full_name,
                "email": u.email,
                "role": u.role,
                "is_active": u.is_active,
                "activated": u.email_verified_at is not None,
                "last_login_at": u.last_login_at,
                "created_at": u.created_at,
            }
            for (u,) in rows
        ],
        total,
        page,
    )


@admin.patch("/users/{user_id}/status")
def set_status(user_id: UUID, body: StatusIn, db: DB, user: AdminUser, request: Request):
    account = db.get(User, user_id)
    if not account:
        raise not_found("Account")
    if account.id == user.id:
        raise AppError(400, "own_account", "You cannot deactivate your own account.")
    account.is_active = body.is_active
    if not body.is_active:
        accounts.end_all_sessions(db, account)
    audit.record(db, user, "activate" if body.is_active else "deactivate", "user", user_id, request=request)
    db.commit()
    return {"id": account.id, "is_active": account.is_active}


@admin.post("/users/{user_id}/invite", status_code=202)
def resend_invitation(user_id: UUID, db: DB, user: AdminUser, tasks: BackgroundTasks, request: Request):
    account = db.get(User, user_id)
    if not account:
        raise not_found("Account")
    if account.email_verified_at or account.password_hash:
        raise conflict("This account does not need an invitation.")
    accounts.invite(db, account, user.id, tasks)
    audit.record(db, user, "invite", "user", user_id, request=request)
    db.commit()
    return {"message": "Invitation sent."}


@admin.get("/patients")
def list_patient_accounts(
    db: DB, _: AdminUser, page: Paging, search: str | None = Query(None, max_length=80), unassigned: bool = False
):
    """Account details and care-team membership only. Nothing clinical."""
    active = select(CareTeamMember.patient_id).where(CareTeamMember.ended_at.is_(None))
    query = (
        select(Patient)
        .join(User, User.id == Patient.user_id)
        .options(joinedload(Patient.user), joinedload(Patient.hospital))
        .order_by(User.full_name)
    )
    if search:
        query = query.where(
            or_(
                User.full_name.icontains(search, autoescape=True),
                Patient.record_number.icontains(search, autoescape=True),
            )
        )
    if unassigned:
        query = query.where(Patient.id.not_in(active))
    rows, total = page.run(db, query)
    patients = [row[0] for row in rows]
    teams: dict[UUID, list] = {p.id: [] for p in patients}
    for member in db.scalars(
        select(CareTeamMember)
        .options(joinedload(CareTeamMember.user))
        .where(CareTeamMember.patient_id.in_(teams), CareTeamMember.ended_at.is_(None))
    ):
        teams[member.patient_id].append(
            {"id": member.user.id, "full_name": member.user.full_name, "role": member.user.role}
        )
    return paged(
        [
            {
                "id": p.id,
                "user_id": p.user_id,
                "full_name": p.user.full_name,
                "email": p.user.email,
                "record_number": p.record_number,
                "is_active": p.user.is_active,
                "activated": p.user.email_verified_at is not None,
                "hospital": {"id": p.hospital.id, "name": p.hospital.name} if p.hospital else None,
                "team": sorted(teams[p.id], key=lambda m: (m["role"], m["full_name"])),
            }
            for p in patients
        ],
        total,
        page,
    )


@admin.post("/assignments", status_code=201)
def assign_staff(body: AssignIn, db: DB, user: AdminUser, request: Request):
    patient, staff = db.get(Patient, body.patient_id), db.get(User, body.user_id)
    if not patient or not staff:
        raise not_found("Patient or staff member")
    if not accounts.assign(db, patient, staff, user.id):
        raise conflict("This person is already on the care team.")
    audit.record(db, user, "assign", "care_team", staff.id, patient_id=patient.id, request=request)
    db.commit()
    return {"message": "Assigned."}


@admin.delete("/assignments", status_code=204)
def unassign_staff(patient_id: UUID, user_id: UUID, db: DB, user: AdminUser, request: Request):
    member = db.scalar(
        select(CareTeamMember).where(
            CareTeamMember.patient_id == patient_id,
            CareTeamMember.user_id == user_id,
            CareTeamMember.ended_at.is_(None),
        )
    )
    if not member:
        raise not_found("Assignment")
    member.ended_at = now()
    audit.record(db, user, "unassign", "care_team", user_id, patient_id=patient_id, request=request)
    db.commit()


@admin.get("/settings")
def read_settings(db: DB, _: AdminUser):
    return settings_store.get_all(db)


@admin.put("/settings/{key}")
def write_setting(key: str, body: SettingIn, db: DB, user: AdminUser, request: Request):
    if problem := settings_store.validate(key, body.value):
        raise AppError(422, "invalid_setting", problem)
    row = db.scalar(select(AppSetting).where(AppSetting.key == key)) or AppSetting(key=key)
    row.value, row.updated_by = body.value, user.id
    db.add(row)
    audit.record(db, user, "update", "setting", key, request=request)
    db.commit()
    return settings_store.get_all(db)


@audit_logs.get("")
def list_audit(
    db: DB,
    _: AdminUser,
    page: Paging,
    action: str | None = Query(None, max_length=80),
    outcome: str | None = Query(None, pattern="^(success|denied)$"),
    search: str | None = Query(None, max_length=80),
    since: date | None = None,
    until: datetime | None = None,
):
    actor = aliased(User)
    query = (
        select(AuditLog, actor.full_name, Patient.record_number)
        .outerjoin(actor, actor.id == AuditLog.actor_id)
        .outerjoin(Patient, Patient.id == AuditLog.patient_id)
        .order_by(AuditLog.created_at.desc(), AuditLog.id)
    )
    if action:
        query = query.where(AuditLog.action == action)
    if outcome:
        query = query.where(AuditLog.outcome == outcome)
    if search:
        query = query.where(actor.full_name.icontains(search, autoescape=True))
    if since:
        query = query.where(AuditLog.created_at >= since)
    if until:
        query = query.where(AuditLog.created_at <= until)
    rows, total = page.run(db, query)
    return paged(
        [
            {
                "id": log.id,
                "created_at": log.created_at,
                "actor": name,
                "actor_role": log.actor_role,
                "action": log.action,
                "resource": log.resource,
                "patient_record_number": number,
                "outcome": log.outcome,
                "ip_address": log.ip_address,
            }
            for log, name, number in rows
        ],
        total,
        page,
    )
