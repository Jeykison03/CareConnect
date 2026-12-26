"""Check-ins, vital signs, alerts, follow-up and AI summaries."""

from datetime import date
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Query, Request
from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from app.core.clock import now, start_of_day, today
from app.core.config import get_settings
from app.core.deps import (
    DB,
    ClinicalUser,
    Paging,
    PatientUser,
    RecordUser,
    assigned_patient_ids,
    authorize_patient,
    own_patient,
    paged,
)
from app.core.errors import AppError, conflict, not_found
from app.models import (
    Adherence,
    AISummary,
    Alert,
    AlertStatus,
    CheckIn,
    CheckInCorrection,
    Condition,
    ContactAttempt,
    ContactMethod,
    ContactOutcome,
    FollowUpTask,
    Medication,
    Metric,
    Patient,
    Role,
    Severity,
    Symptom,
    SymptomCode,
    TaskStatus,
    User,
    VitalSign,
)
from app.schemas import Input, LongText, OptionalText, Short
from app.services import ai, audit, monitoring, notify, rules, trends, views
from app.services.readings import patient_readings

check_ins = APIRouter(prefix="/check-ins", tags=["Check-ins"])
vitals = APIRouter(prefix="/vitals", tags=["Vital signs"])
alerts = APIRouter(prefix="/alerts", tags=["Alerts and follow-up"])
ai_routes = APIRouter(prefix="/ai", tags=["AI assistance"])


def measurement(metric: Metric):
    low, high = rules.PLAUSIBLE[metric]
    return Field(None, ge=low, le=high)


class VitalsIn(Input):
    temperature: float | None = measurement(Metric.TEMPERATURE)
    systolic: int | None = measurement(Metric.SYSTOLIC)
    diastolic: int | None = measurement(Metric.DIASTOLIC)
    heart_rate: int | None = measurement(Metric.HEART_RATE)
    oxygen_saturation: int | None = measurement(Metric.OXYGEN)

    @model_validator(mode="after")
    def blood_pressure_pair(self):
        if (self.systolic is None) != (self.diastolic is None):
            raise ValueError("Enter both blood pressure numbers, or neither.")
        if self.systolic is not None and self.systolic <= self.diastolic:
            raise ValueError("The first blood pressure number must be higher than the second.")
        return self


class SymptomIn(Input):
    code: SymptomCode
    note: str | None = Field(None, max_length=300)


class CheckInIn(Input):
    condition: Condition
    pain_level: int | None = Field(None, ge=0, le=10)
    vitals: VitalsIn = VitalsIn()
    symptoms: list[SymptomIn] = Field(default_factory=list, max_length=7)
    adherence: Adherence
    comments: OptionalText = None
    contact_requested: bool = False

    @model_validator(mode="after")
    def unique_symptoms(self):
        if len({s.code for s in self.symptoms}) != len(self.symptoms):
            raise ValueError("Each symptom can only be chosen once.")
        return self


class CorrectionIn(Input):
    field: Metric
    value: float
    reason: Short


def urgent_guidance(findings: list[rules.Finding] | list[str]) -> str | None:
    if not findings:
        return None
    number = get_settings().emergency_number
    return (
        f"What you reported may need urgent attention. Call {number} or go to the nearest emergency "
        "department now if you feel seriously unwell. Do not wait for a reply in CareConnect."
    )


# ---------- check-ins ----------
@check_ins.get("/form")
def form(db: DB, user: PatientUser):
    """Which measurements the doctor asked this patient for."""
    patient = own_patient(db, user)
    episode = monitoring.active_episode(db, patient.id)
    if not episode:
        return {"active": False, "measurements": [], "has_medication": False}
    plan = monitoring.current_plan(db, episode.id)
    has_medication = (
        db.scalar(
            select(Medication.id).where(Medication.episode_id == episode.id, Medication.stopped_at.is_(None)).limit(1)
        )
        is not None
    )
    return {
        "active": True,
        "has_medication": has_medication,
        "emergency_number": get_settings().emergency_number,
        "measurements": [
            {
                "metric": r.metric,
                "label": rules.LABELS[r.metric][0],
                "unit": rules.LABELS[r.metric][1],
                "required": r.required,
                "min": rules.PLAUSIBLE[r.metric][0],
                "max": rules.PLAUSIBLE[r.metric][1],
            }
            for r in (plan.rules if plan else [])
        ],
    }


@check_ins.post("", status_code=201)
def submit(body: CheckInIn, db: DB, user: PatientUser, tasks: BackgroundTasks, request: Request):
    patient = own_patient(db, user)
    episode = monitoring.active_episode(db, patient.id)
    if not episode:
        raise conflict("You have no active monitoring plan at the moment.")
    moment = now()
    check_in = CheckIn(
        id=uuid4(),
        patient_id=patient.id,
        episode_id=episode.id,
        submitted_at=moment,
        **body.model_dump(include={"condition", "pain_level", "adherence", "comments", "contact_requested"}),
        vitals=[
            VitalSign(patient_id=patient.id, metric=Metric(k), value=v, recorded_at=moment)
            for k, v in body.vitals.model_dump(exclude_none=True).items()
        ],
        symptoms=[Symptom(patient_id=patient.id, **s.model_dump()) for s in body.symptoms],
    )
    db.add(check_in)
    db.flush()
    findings = monitoring.analyze_check_in(db, check_in, patient)
    audit.record(db, user, "create", "check_in", check_in.id, patient.id, request=request)
    db.commit()
    tasks.add_task(monitoring.summarize_in_background, patient.id, check_in.id)
    severity = rules.overall(findings)
    return {
        "id": check_in.id,
        "submitted_at": moment,
        "team_notified": severity in (Severity.WARNING, Severity.URGENT),
        "urgent_guidance": urgent_guidance([f for f in findings if f.severity is Severity.URGENT]),
    }


@check_ins.get("")
def history(patient_id: UUID, db: DB, user: RecordUser, page: Paging, request: Request):
    authorize_patient(db, user, patient_id, "view_check_ins", request)
    rows, total = page.run(
        db,
        select(CheckIn)
        .where(CheckIn.patient_id == patient_id)
        .options(selectinload(CheckIn.vitals), selectinload(CheckIn.symptoms), selectinload(CheckIn.corrections))
        .order_by(CheckIn.submitted_at.desc(), CheckIn.id),
    )
    staff = user.role is not Role.PATIENT
    return paged([views.check_in_out(c, staff) for (c,) in rows], total, page)


@check_ins.post("/{check_in_id}/corrections", status_code=201)
def correct(check_in_id: UUID, body: CorrectionIn, db: DB, user: PatientUser, request: Request):
    """Fix a typing mistake. The old value, new value and reason are kept, and the rules run again."""
    patient = own_patient(db, user)
    check_in = db.scalar(select(CheckIn).where(CheckIn.id == check_in_id, CheckIn.patient_id == patient.id))
    if not check_in:
        raise not_found("Check-in")
    episode = monitoring.active_episode(db, patient.id)
    if not episode or episode.id != check_in.episode_id:
        raise conflict("Completed records can no longer be corrected here. Contact your care team.")
    low, high = rules.PLAUSIBLE[body.field]
    if not low <= body.value <= high:
        raise AppError(422, "invalid_value", f"Enter a value between {low} and {high}.")
    if body.field is not Metric.TEMPERATURE and body.value != int(body.value):
        raise AppError(422, "invalid_value", "Enter a whole number.")
    values = {v.metric: v for v in check_in.vitals}
    if body.field is Metric.PAIN:
        old, check_in.pain_level = check_in.pain_level, int(body.value)
    elif body.field in values:
        pressure = {m: float(values[m].value) for m in (Metric.SYSTOLIC, Metric.DIASTOLIC) if m in values}
        pressure |= {body.field: body.value} if body.field in pressure else {}
        if len(pressure) == 2 and pressure[Metric.SYSTOLIC] <= pressure[Metric.DIASTOLIC]:
            raise AppError(422, "invalid_value", "The first blood pressure number must be higher than the second.")
        old, values[body.field].value = values[body.field].value, body.value
    else:
        raise AppError(422, "invalid_value", "This measurement was not part of the check-in.")
    db.add(
        CheckInCorrection(
            check_in_id=check_in.id,
            corrected_by=user.id,
            field=body.field.value,
            old_value=None if old is None else rules.show(float(old)),
            new_value=rules.show(body.value),
            reason=body.reason,
        )
    )
    monitoring.analyze_check_in(db, check_in, patient)
    audit.record(db, user, "correct", "check_in", check_in.id, patient.id, request=request)
    db.commit()
    db.refresh(check_in)
    return views.check_in_out(check_in, staff=False)


# ---------- vitals ----------
@vitals.get("/series")
def series(patient_id: UUID, db: DB, user: RecordUser, request: Request, days: int = Query(30, ge=1, le=365)):
    authorize_patient(db, user, patient_id, "view_vitals", request)
    since = start_of_day(date.fromordinal(today().toordinal() - days + 1))
    points: dict[Metric, list] = {}
    for metric, at, value in patient_readings(db, patient_id, since=since):
        points.setdefault(metric, []).append({"at": at, "value": value})
    episode = views.latest_episode(db, patient_id)
    plan = monitoring.current_plan(db, episode.id) if episode else None
    limits = {r.metric: r for r in plan.rules} if plan else {}
    staff = user.role is not Role.PATIENT
    return [
        {
            "metric": m,
            "label": rules.LABELS[m][0],
            "unit": rules.LABELS[m][1],
            "points": points[m],
            "low": limits[m].low if staff and m in limits else None,
            "high": limits[m].high if staff and m in limits else None,
        }
        for m in Metric
        if m in points
    ]


# ---------- alerts ----------
class ActionNote(Input):
    note: LongText


class TaskIn(Input):
    patient_id: UUID
    title: Short
    details: OptionalText = None
    due_on: date
    alert_id: UUID | None = None
    assignee_id: UUID | None = None


class TaskPatch(Input):
    status: TaskStatus


class ContactIn(Input):
    patient_id: UUID
    alert_id: UUID | None = None
    method: ContactMethod
    outcome: ContactOutcome
    notes: OptionalText = None


@alerts.get("")
def list_alerts(
    db: DB,
    user: ClinicalUser,
    page: Paging,
    request: Request,
    patient_id: UUID | None = None,
    severity: Severity | None = None,
    status: AlertStatus | Literal["unresolved"] | None = None,
):
    query = (
        views.alert_query()
        .where(Alert.patient_id.in_(assigned_patient_ids(user)))
        .order_by(
            (Alert.status == AlertStatus.RESOLVED), views.SEVERITY_ORDER.desc(), Alert.created_at.desc(), Alert.id
        )
    )
    if patient_id:
        authorize_patient(db, user, patient_id, "view_alerts", request)
        query = query.where(Alert.patient_id == patient_id)
    if severity:
        query = query.where(Alert.severity == severity)
    if status:
        query = query.where(views.UNRESOLVED if status == "unresolved" else Alert.status == status)
    rows, total = page.run(db, query)
    return paged(views.alert_rows(db, [a for (a,) in rows]), total, page)


def open_alert(db: DB, user: User, alert_id: UUID) -> Alert:
    alert = db.scalar(
        select(Alert).where(Alert.id == alert_id, Alert.patient_id.in_(assigned_patient_ids(user))).with_for_update()
    )
    if not alert:
        raise not_found("Alert")
    if alert.status is AlertStatus.RESOLVED:
        raise conflict("This alert is already resolved.")
    return alert


def saved(db: DB, user: User, alert: Alert, action: str, request: Request) -> dict:
    audit.record(db, user, action, "alert", alert.id, alert.patient_id, request=request)
    db.commit()
    return views.alert_rows(db, [alert])[0]


@alerts.post("/{alert_id}/acknowledge")
def acknowledge(alert_id: UUID, db: DB, user: ClinicalUser, request: Request):
    alert = open_alert(db, user, alert_id)
    if alert.status is not AlertStatus.OPEN:
        raise conflict("Someone is already working on this alert.")
    alert.status, alert.acknowledged_by, alert.acknowledged_at = AlertStatus.ACKNOWLEDGED, user.id, now()
    return saved(db, user, alert, "acknowledge", request)


@alerts.post("/{alert_id}/escalate")
def escalate(alert_id: UUID, body: ActionNote, db: DB, user: ClinicalUser, request: Request):
    alert = open_alert(db, user, alert_id)
    if alert.status is AlertStatus.ESCALATED:
        raise conflict("This alert was already escalated.")
    doctors = notify.team(db, alert.patient_id, Role.DOCTOR)
    if not doctors:
        raise conflict("No doctor is assigned to this patient. Contact an administrator.")
    alert.status, alert.escalated_by, alert.escalated_at = AlertStatus.ESCALATED, user.id, now()
    alert.escalation_note = body.note
    notify.send(
        db,
        [d for d in doctors if d.id != user.id],
        "Case escalated to you",
        f"{alert.patient.user.full_name} was escalated by {user.full_name}.",
        f"/patients/{alert.patient_id}?tab=alerts",
        alert.severity.value,
    )
    return saved(db, user, alert, "escalate", request)


@alerts.post("/{alert_id}/resolve")
def resolve(alert_id: UUID, body: ActionNote, db: DB, user: ClinicalUser, request: Request):
    alert = open_alert(db, user, alert_id)
    if alert.status is AlertStatus.ESCALATED and user.role is not Role.DOCTOR:
        raise AppError(403, "doctor_required", "Only a doctor can resolve an escalated alert.")
    alert.status, alert.resolved_by, alert.resolved_at = AlertStatus.RESOLVED, user.id, now()
    alert.resolution_note = body.note
    return saved(db, user, alert, "resolve", request)


def check_alert(db: DB, alert_id: UUID | None, patient_id: UUID) -> None:
    if alert_id and not db.scalar(select(Alert.id).where(Alert.id == alert_id, Alert.patient_id == patient_id)):
        raise not_found("Alert")


def task_out(t: FollowUpTask) -> dict:
    return {
        "id": t.id,
        "title": t.title,
        "details": t.details,
        "due_on": t.due_on,
        "status": t.status,
        "overdue": t.due_on < today() and t.status in (TaskStatus.PENDING, TaskStatus.IN_PROGRESS),
        "completed_at": t.completed_at,
        "assignee": views.person(t.assignee),
        "alert_id": t.alert_id,
        "patient": {"id": t.patient_id, "full_name": t.patient.user.full_name},
    }


@alerts.get("/tasks")
def list_tasks(
    db: DB,
    user: ClinicalUser,
    page: Paging,
    patient_id: UUID | None = None,
    mine: bool = False,
    open_only: bool = False,
):
    query = (
        select(FollowUpTask)
        .options(joinedload(FollowUpTask.patient).joinedload(Patient.user), joinedload(FollowUpTask.assignee))
        .where(FollowUpTask.patient_id.in_(assigned_patient_ids(user)))
        .order_by(FollowUpTask.completed_at.desc().nulls_first(), FollowUpTask.due_on, FollowUpTask.id)
    )
    if patient_id:
        query = query.where(FollowUpTask.patient_id == patient_id)
    if mine:
        query = query.where(FollowUpTask.assignee_id == user.id)
    if open_only:
        query = query.where(FollowUpTask.status.in_([TaskStatus.PENDING, TaskStatus.IN_PROGRESS]))
    rows, total = page.run(db, query)
    return paged([task_out(t) for (t,) in rows], total, page)


@alerts.post("/tasks", status_code=201)
def create_task(body: TaskIn, db: DB, user: ClinicalUser, request: Request):
    patient = authorize_patient(db, user, body.patient_id, "create_task", request)
    check_alert(db, body.alert_id, patient.id)
    if body.due_on < today():
        raise AppError(422, "invalid_date", "The due date cannot be in the past.")
    assignee = body.assignee_id or user.id
    if assignee not in {m.id for m in notify.team(db, patient.id)}:
        raise AppError(400, "invalid_staff", "Tasks can only be given to the patient's care team.")
    task = FollowUpTask(created_by=user.id, assignee_id=assignee, **body.model_dump(exclude={"assignee_id"}))
    db.add(task)
    db.flush()
    if assignee != user.id:
        notify.send(db, [assignee], "New follow-up task", f"{user.full_name} assigned you a task.", "/tasks")
    audit.record(db, user, "create", "task", task.id, patient.id, request=request)
    db.commit()
    return task_out(task)


@alerts.patch("/tasks/{task_id}")
def update_task(task_id: UUID, body: TaskPatch, db: DB, user: ClinicalUser, request: Request):
    task = db.scalar(
        select(FollowUpTask).where(FollowUpTask.id == task_id, FollowUpTask.patient_id.in_(assigned_patient_ids(user)))
    )
    if not task:
        raise not_found("Task")
    task.status = body.status
    task.completed_at = now() if body.status in (TaskStatus.COMPLETED, TaskStatus.CANCELLED) else None
    audit.record(db, user, f"task_{body.status.value}", "task", task.id, task.patient_id, request=request)
    db.commit()
    return task_out(task)


@alerts.get("/contacts")
def list_contacts(patient_id: UUID, db: DB, user: ClinicalUser, request: Request):
    authorize_patient(db, user, patient_id, "view_contacts", request)
    return [
        {
            "id": c.id,
            "method": c.method,
            "outcome": c.outcome,
            "notes": c.notes,
            "created_at": c.created_at,
            "staff": views.person(c.staff),
        }
        for c in db.scalars(
            select(ContactAttempt)
            .options(joinedload(ContactAttempt.staff))
            .where(ContactAttempt.patient_id == patient_id)
            .order_by(ContactAttempt.created_at.desc())
            .limit(50)
        )
    ]


@alerts.post("/contacts", status_code=201)
def record_contact(body: ContactIn, db: DB, user: ClinicalUser, request: Request):
    authorize_patient(db, user, body.patient_id, "record_contact", request)
    check_alert(db, body.alert_id, body.patient_id)
    attempt = ContactAttempt(staff_id=user.id, **body.model_dump())
    db.add(attempt)
    if body.alert_id:
        alert = db.get(Alert, body.alert_id)
        if alert.status is AlertStatus.OPEN:
            alert.status, alert.acknowledged_by, alert.acknowledged_at = AlertStatus.ACKNOWLEDGED, user.id, now()
    db.flush()
    audit.record(db, user, "create", "contact_attempt", attempt.id, body.patient_id, request=request)
    db.commit()
    return {"id": attempt.id}


# ---------- AI ----------
def summary_out(s: AISummary, names: dict | None = None) -> dict:
    return {
        "id": s.id,
        "content": s.content,
        "provider": s.provider,
        "model": s.model,
        "note": s.note,
        "is_demo": s.provider == "demo",
        "created_at": s.created_at,
        "check_in_id": s.check_in_id,
        "reviewed_at": s.reviewed_at,
        "reviewed_by": (names or {}).get(s.reviewed_by),
    }


@ai_routes.get("/status")
def status(_: ClinicalUser):
    settings = get_settings()
    return {
        "provider": settings.ai_provider,
        "demo_mode": settings.ai_provider == "demo",
        "free_text_shared": settings.ai_send_free_text,
    }


@ai_routes.get("/summaries")
def list_summaries(patient_id: UUID, db: DB, user: ClinicalUser, page: Paging, request: Request):
    authorize_patient(db, user, patient_id, "view_ai_summaries", request)
    rows, total = page.run(
        db,
        select(AISummary, User.full_name)
        .outerjoin(User, User.id == AISummary.reviewed_by)
        .where(AISummary.patient_id == patient_id)
        .order_by(AISummary.created_at.desc(), AISummary.id),
    )
    return paged([summary_out(s, {s.reviewed_by: name}) for s, name in rows], total, page)


@ai_routes.post("/summaries", status_code=201)
def generate_summary(patient_id: UUID, db: DB, user: ClinicalUser, request: Request):
    authorize_patient(db, user, patient_id, "generate_ai_summary", request)
    summary = ai.create_summary(db, patient_id, None)
    if not summary:
        raise conflict("There are no check-ins to summarise yet.")
    audit.record(db, user, "create", "ai_summary", summary.id, patient_id, request=request)
    db.commit()
    return summary_out(summary)


@ai_routes.post("/summaries/{summary_id}/review")
def review_summary(summary_id: UUID, db: DB, user: ClinicalUser, request: Request):
    summary = db.scalar(
        select(AISummary).where(AISummary.id == summary_id, AISummary.patient_id.in_(assigned_patient_ids(user)))
    )
    if not summary:
        raise not_found("Summary")
    summary.reviewed_by, summary.reviewed_at = user.id, now()
    audit.record(db, user, "review", "ai_summary", summary.id, summary.patient_id, request=request)
    db.commit()
    return summary_out(summary, {user.id: user.full_name})


@ai_routes.get("/trends")
def patient_trends(patient_id: UUID, db: DB, user: ClinicalUser, request: Request):
    authorize_patient(db, user, patient_id, "view_trends", request)
    return {
        "trends": trends.analyze(patient_readings(db, patient_id)),
        "notice": "Exploratory statistics. This is not a clinically validated risk prediction.",
    }
