from datetime import date, timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Request
from pydantic import field_validator
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import joinedload, selectinload

from app.core.clock import local_date, now, start_of_day, today
from app.core.deps import (
    DB,
    ClinicalUser,
    DoctorUser,
    Paging,
    PatientUser,
    RecordUser,
    assigned_patient_ids,
    authorize_patient,
    own_patient,
    paged,
    require,
)
from app.core.errors import AppError, conflict, forbidden
from app.models import (
    Alert,
    AlertSource,
    AlertStatus,
    Appointment,
    CheckIn,
    ClinicalNote,
    ConsentKind,
    ConsentRecord,
    Episode,
    EpisodeStatus,
    FollowUpTask,
    Hospital,
    Medication,
    Message,
    NoteKind,
    Patient,
    Role,
    Severity,
    Sex,
    TaskStatus,
    User,
)
from app.schemas import Email, Input, LongText, Name, Phone
from app.services import accounts, audit, monitoring, views

router = APIRouter(prefix="/patients", tags=["Patients"])
dashboards = APIRouter(tags=["Dashboards"])


class PatientIn(Input):
    email: Email
    full_name: Name
    date_of_birth: date
    sex: Sex
    phone: Phone | None = None
    emergency_contact_name: Name | None = None
    emergency_contact_phone: Phone | None = None
    hospital_id: UUID | None = None
    doctor_id: UUID | None = None
    nurse_id: UUID | None = None

    @field_validator("date_of_birth")
    @classmethod
    def plausible_birth_date(cls, value: date) -> date:
        if not date(1900, 1, 1) <= value <= today():
            raise ValueError("Enter a valid date of birth.")
        return value


class TeamIn(Input):
    nurse_id: UUID


class NoteIn(Input):
    content: LongText
    kind: NoteKind | None = None


class ConsentIn(Input):
    ai_analysis: bool


@router.post("", status_code=201)
def create_patient(
    body: PatientIn,
    db: DB,
    tasks: BackgroundTasks,
    request: Request,
    user: User = Depends(require(Role.ADMIN, Role.DOCTOR)),
):
    if user.role is Role.DOCTOR:
        if not user.doctor.can_register_patients:
            raise forbidden("Your account is not authorised to register patients.")
        if body.hospital_id not in (None, user.doctor.hospital_id) or body.doctor_id not in (None, user.id):
            raise forbidden("You can only register patients in your own hospital and under your care.")
        hospital_id, doctor_id = user.doctor.hospital_id, user.id
    else:
        hospital_id, doctor_id = body.hospital_id, body.doctor_id
    if not hospital_id or not db.get(Hospital, hospital_id):
        raise AppError(400, "hospital_required", "Choose a hospital.")
    account = accounts.create_user(db, body.email, body.full_name, Role.PATIENT)
    patient = Patient(
        user_id=account.id,
        hospital_id=hospital_id,
        record_number=accounts.new_record_number(db),
        **body.model_dump(
            include={"date_of_birth", "sex", "phone", "emergency_contact_name", "emergency_contact_phone"}
        ),
    )
    db.add(patient)
    db.flush()
    for staff_id, role in ((doctor_id, Role.DOCTOR), (body.nurse_id, Role.NURSE)):
        if staff_id:
            staff = db.get(User, staff_id)
            if not staff or staff.role is not role:
                raise AppError(400, "invalid_staff", f"Choose an active {role.value}.")
            accounts.assign(db, patient, staff, user.id)
            audit.record(db, user, "assign", "care_team", staff.id, patient.id, request=request)
    accounts.invite(db, account, user.id, tasks)
    audit.record(db, user, "create", "patient", patient.id, patient.id, request=request)
    db.commit()
    return {"id": patient.id, "record_number": patient.record_number, "full_name": account.full_name}


@router.get("")
def list_patients(
    db: DB,
    user: ClinicalUser,
    page: Paging,
    search: str | None = Query(None, max_length=80),
    status: Literal["monitoring", "completed", "needs_review"] | None = None,
):
    """Assigned patients only, most urgent first."""
    alerts = views.open_alerts().subquery()
    active = select(Episode.patient_id).where(Episode.status == EpisodeStatus.ACTIVE)
    query = (
        select(Patient)
        .join(User, User.id == Patient.user_id)
        .outerjoin(alerts, alerts.c.patient_id == Patient.id)
        .options(joinedload(Patient.user))
        .where(Patient.id.in_(assigned_patient_ids(user)))
        .order_by(
            func.coalesce(alerts.c.rank, 0).desc(),
            case((Patient.id.in_(active), 0), else_=1),
            User.full_name,
            Patient.id,
        )
    )
    if search:
        query = query.where(
            or_(
                User.full_name.icontains(search, autoescape=True),
                Patient.record_number.icontains(search, autoescape=True),
            )
        )
    if status == "monitoring":
        query = query.where(Patient.id.in_(active))
    elif status == "completed":
        query = query.where(Patient.id.not_in(active), Patient.id.in_(select(Episode.patient_id)))
    elif status == "needs_review":
        query = query.where(alerts.c.rank >= 2)
    rows, total = page.run(db, query)
    return paged(views.patient_rows(db, [r[0] for r in rows]), total, page)


# ---------- the patient's own pages ----------
@router.get("/me")
def my_profile(db: DB, user: PatientUser):
    patient = own_patient(db, user)
    consents = {}
    for record in db.scalars(
        select(ConsentRecord).where(ConsentRecord.patient_id == patient.id).order_by(ConsentRecord.created_at)
    ):
        consents[record.kind.value] = {"granted": record.granted, "recorded_at": record.created_at}
    return views.header(patient) | {"consents": consents, "team": views.team(db, patient.id)}


@router.put("/me/consent")
def update_consent(body: ConsentIn, db: DB, user: PatientUser, request: Request):
    patient = own_patient(db, user)
    db.add(
        ConsentRecord(
            patient_id=patient.id, kind=ConsentKind.AI_ANALYSIS, granted=body.ai_analysis, notice_version="2026-12"
        )
    )
    audit.record(db, user, "update", "consent", patient_id=patient.id, request=request)
    db.commit()
    return {"ai_analysis": body.ai_analysis}


@router.post("/me/assistance", status_code=201)
def request_assistance(db: DB, user: PatientUser, request: Request):
    patient = own_patient(db, user)
    if not views.team(db, patient.id):
        raise AppError(409, "no_care_team", "You do not have a care team yet. Contact your hospital directly.")
    recent = db.scalar(
        select(Alert.id)
        .where(
            Alert.patient_id == patient.id,
            Alert.source == AlertSource.ASSISTANCE,
            Alert.status == AlertStatus.OPEN,
            Alert.created_at > now() - timedelta(hours=1),
        )
        .limit(1)
    )
    if not recent:
        monitoring.raise_alert(
            db,
            patient,
            AlertSource.ASSISTANCE,
            Severity.WARNING,
            "Assistance requested",
            [{"code": "assistance", "severity": "warning", "text": "Patient asked the care team to contact them."}],
        )
        audit.record(db, user, "create", "assistance_request", patient_id=patient.id, request=request)
        db.commit()
    return {"message": "Your care team has been asked to contact you."}


@router.get("/me/dashboard")
def my_dashboard(db: DB, user: PatientUser):
    patient = own_patient(db, user)
    episode = views.latest_episode(db, patient.id)
    plan = monitoring.current_plan(db, episode.id) if episode else None
    check_ins = list(
        db.scalars(
            select(CheckIn)
            .where(CheckIn.patient_id == patient.id)
            .options(selectinload(CheckIn.vitals), selectinload(CheckIn.symptoms), selectinload(CheckIn.corrections))
            .order_by(CheckIn.submitted_at.desc())
            .limit(60)
        )
    )
    days_done = set()
    if episode:
        days_done = {
            (local_date(c.submitted_at) - episode.starts_on).days + 1 for c in check_ins if c.episode_id == episode.id
        }
    medications = (
        db.scalars(
            select(Medication).where(
                Medication.patient_id == patient.id,
                Medication.stopped_at.is_(None),
                Medication.starts_on <= today(),
                or_(Medication.ends_on.is_(None), Medication.ends_on >= today()),
            )
        )
        if episode
        else []
    )
    return {
        "patient": {"id": patient.id, "full_name": user.full_name},
        "episode": views.episode_out(episode),
        "plan": {"title": plan.title, "goals": plan.goals} if plan else None,
        "checked_in_today": any(c.submitted_at >= start_of_day(today()) for c in check_ins),
        "days_done": sorted(d for d in days_done if d > 0),
        "latest": views.check_in_out(check_ins[0], staff=False) if check_ins else None,
        "pain": [{"at": c.submitted_at, "value": c.pain_level} for c in check_ins[::-1] if c.pain_level is not None],
        "medications": [
            {"id": m.id, "name": m.name, "dosage": m.dosage, "times": m.times, "instructions": m.instructions}
            for m in medications
        ],
        "appointments": views.upcoming(db, Appointment.patient_id == patient.id, limit=3),
        "team": views.team(db, patient.id),
        "unread_messages": db.scalar(
            select(func.count())
            .select_from(Message)
            .where(Message.patient_id == patient.id, Message.sender_id != user.id, Message.read_at.is_(None))
        ),
    }


# ---------- one patient's record ----------
@router.get("/{patient_id}")
def get_patient(patient_id: UUID, db: DB, user: RecordUser, request: Request):
    patient = authorize_patient(db, user, patient_id, "view_record", request)
    episode = views.latest_episode(db, patient.id)
    return views.header(patient) | {
        "episode": views.episode_out(episode),
        "team": views.team(db, patient.id),
        "open_alerts": db.scalar(
            select(func.count()).select_from(Alert).where(Alert.patient_id == patient.id, views.UNRESOLVED)
        )
        if user.role is not Role.PATIENT
        else 0,
    }


@router.post("/{patient_id}/team", status_code=201)
def add_nurse(patient_id: UUID, body: TeamIn, db: DB, user: DoctorUser, request: Request):
    patient = authorize_patient(db, user, patient_id, "update_team", request)
    nurse = db.get(User, body.nurse_id)
    if not nurse or nurse.role is not Role.NURSE:
        raise AppError(400, "invalid_staff", "Choose an active nurse.")
    if not accounts.assign(db, patient, nurse, user.id):
        raise conflict("This nurse is already on the care team.")
    audit.record(db, user, "assign", "care_team", nurse.id, patient.id, request=request)
    db.commit()
    return views.team(db, patient.id)


@router.get("/{patient_id}/notes")
def list_notes(patient_id: UUID, db: DB, user: ClinicalUser, page: Paging, request: Request):
    authorize_patient(db, user, patient_id, "view_notes", request)
    rows, total = page.run(
        db,
        select(ClinicalNote)
        .options(joinedload(ClinicalNote.author))
        .where(ClinicalNote.patient_id == patient_id)
        .order_by(ClinicalNote.created_at.desc(), ClinicalNote.id),
    )
    return paged(
        [
            {
                "id": n.id,
                "kind": n.kind,
                "content": n.content,
                "created_at": n.created_at,
                "author": views.person(n.author),
            }
            for (n,) in rows
        ],
        total,
        page,
    )


@router.post("/{patient_id}/notes", status_code=201)
def add_note(patient_id: UUID, body: NoteIn, db: DB, user: ClinicalUser, request: Request):
    authorize_patient(db, user, patient_id, "add_note", request)
    kind = body.kind or NoteKind.CLINICAL_NOTE
    if user.role is Role.NURSE:
        kind = NoteKind.NURSING_OBSERVATION  # nurses record observations, not clinical assessments
    note = ClinicalNote(patient_id=patient_id, author_id=user.id, kind=kind, content=body.content)
    db.add(note)
    db.flush()
    audit.record(db, user, "create", "note", note.id, patient_id, request=request)
    db.commit()
    return {"id": note.id, "kind": note.kind}


# ---------- staff dashboards ----------
def _clinical_dashboard(db: DB, user: User) -> dict:
    mine = assigned_patient_ids(user)

    def count(model, *where):
        return db.scalar(select(func.count()).select_from(model).where(model.patient_id.in_(mine), *where)) or 0

    review = views.open_alerts().where(Alert.patient_id.in_(mine)).subquery()
    recent = db.scalars(
        select(CheckIn)
        .where(CheckIn.patient_id.in_(mine))
        .options(selectinload(CheckIn.vitals), selectinload(CheckIn.symptoms), selectinload(CheckIn.corrections))
        .order_by(CheckIn.submitted_at.desc())
        .limit(8)
    ).all()
    names = {
        p.id: p.user.full_name
        for p in db.scalars(
            select(Patient).options(joinedload(Patient.user)).where(Patient.id.in_({c.patient_id for c in recent}))
        )
    }
    urgent = list(
        db.scalars(
            select(Patient)
            .join(review, review.c.patient_id == Patient.id)
            .options(joinedload(Patient.user))
            .where(review.c.rank >= 2)
            .order_by(review.c.rank.desc(), review.c.n.desc(), Patient.id)
            .limit(8)
        )
    )
    alerts = db.scalars(
        views.alert_query()
        .where(Alert.patient_id.in_(mine), views.UNRESOLVED)
        .order_by(views.SEVERITY_ORDER.desc(), Alert.created_at.desc())
        .limit(6)
    ).all()
    day = func.date(func.timezone(str(start_of_day(today()).tzinfo), CheckIn.submitted_at))
    activity = dict(
        db.execute(
            select(day, func.count())
            .where(CheckIn.patient_id.in_(mine), CheckIn.submitted_at >= start_of_day(today() - timedelta(days=13)))
            .group_by(day)
        )
        .tuples()
        .all()
    )
    return {
        "counts": {
            "patients": db.scalar(select(func.count()).select_from(mine.subquery())),
            "monitoring": count(Episode, Episode.status == EpisodeStatus.ACTIVE),
            "needs_review": db.scalar(select(func.count()).select_from(review).where(review.c.rank >= 2)),
            "urgent": count(Alert, views.UNRESOLVED, Alert.severity == "urgent"),
            "escalated": count(Alert, Alert.status == AlertStatus.ESCALATED),
            "check_ins_today": count(CheckIn, CheckIn.submitted_at >= start_of_day(today())),
            "pending_tasks": db.scalar(
                select(func.count())
                .select_from(FollowUpTask)
                .where(
                    FollowUpTask.assignee_id == user.id,
                    FollowUpTask.patient_id.in_(mine),
                    FollowUpTask.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS]),
                )
            ),
            "unread_messages": db.scalar(
                select(func.count())
                .select_from(Message)
                .join(User, User.id == Message.sender_id)
                .where(Message.patient_id.in_(mine), User.role == Role.PATIENT, Message.read_at.is_(None))
            ),
        },
        "review_queue": views.patient_rows(db, urgent),
        "alerts": views.alert_rows(db, list(alerts)),
        "recent_check_ins": [views.check_in_out(c) | {"patient_name": names[c.patient_id]} for c in recent],
        "activity": [
            {"date": d, "count": activity.get(d, 0)} for d in (today() - timedelta(days=13 - i) for i in range(14))
        ],
    }


@dashboards.get("/doctors/dashboard")
def doctor_dashboard(db: DB, user: DoctorUser):
    return _clinical_dashboard(db, user) | {"appointments": views.upcoming(db, Appointment.clinician_id == user.id)}


@dashboards.get("/nurses/dashboard")
def nurse_dashboard(db: DB, user: User = Depends(require(Role.NURSE))):
    mine = assigned_patient_ids(user)
    tasks = db.scalars(
        select(FollowUpTask)
        .options(joinedload(FollowUpTask.patient).joinedload(Patient.user))
        .where(
            FollowUpTask.assignee_id == user.id,
            FollowUpTask.patient_id.in_(mine),
            FollowUpTask.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS]),
        )
        .order_by(FollowUpTask.due_on)
        .limit(6)
    )
    messages = db.scalars(
        select(Message)
        .join(User, User.id == Message.sender_id)
        .options(joinedload(Message.sender))
        .where(Message.patient_id.in_(mine), User.role == Role.PATIENT)
        .order_by(Message.created_at.desc())
        .limit(5)
    )
    return _clinical_dashboard(db, user) | {
        "tasks": [
            {
                "id": t.id,
                "title": t.title,
                "due_on": t.due_on,
                "status": t.status,
                "overdue": t.due_on < today(),
                "patient": {"id": t.patient_id, "full_name": t.patient.user.full_name},
            }
            for t in tasks
        ],
        "messages": [
            {
                "id": m.id,
                "patient_id": m.patient_id,
                "patient_name": m.sender.full_name,
                "concern": m.concern,
                "category": m.category,
                "urgent": m.urgent,
                "created_at": m.created_at,
                "unread": m.read_at is None,
            }
            for m in messages
        ],
    }
