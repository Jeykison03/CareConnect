"""Appointments, messages and notifications."""

from datetime import datetime, timedelta
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import joinedload

from app.api.monitoring import urgent_guidance
from app.core.clock import now
from app.core.deps import (
    DB,
    ClinicalUser,
    CurrentUser,
    DoctorUser,
    Paging,
    RecordUser,
    authorize_patient,
    paged,
    visible_patient_ids,
)
from app.core.errors import AppError, conflict, not_found
from app.models import (
    AlertSource,
    Appointment,
    AppointmentKind,
    AppointmentStatus,
    Message,
    Notification,
    Patient,
    Role,
    Severity,
    User,
)
from app.schemas import Input, LongText, Short
from app.services import ai, audit, monitoring, notify, rules, views

appointments = APIRouter(prefix="/appointments", tags=["Appointments"])
messages = APIRouter(prefix="/messages", tags=["Messages"])
notifications = APIRouter(prefix="/notifications", tags=["Notifications"])


class AppointmentIn(Input):
    patient_id: UUID
    starts_at: datetime
    minutes: int = Field(30, ge=5, le=240)
    kind: AppointmentKind
    location: str | None = Field(None, max_length=200)
    reason: Short


class AppointmentPatch(Input):
    status: AppointmentStatus


class MessageIn(Input):
    patient_id: UUID
    body: LongText


@appointments.get("")
def list_appointments(db: DB, user: RecordUser, page: Paging, patient_id: UUID | None = None, upcoming: bool = False):
    query = (
        select(Appointment)
        .options(joinedload(Appointment.patient).joinedload(Patient.user), joinedload(Appointment.clinician))
        .where(Appointment.patient_id.in_(visible_patient_ids(db, user)))
    )
    if patient_id:
        query = query.where(Appointment.patient_id == patient_id)
    if upcoming:
        query = query.where(Appointment.starts_at >= now(), Appointment.status == AppointmentStatus.SCHEDULED)
        query = query.order_by(Appointment.starts_at, Appointment.id)
    else:
        query = query.order_by(Appointment.starts_at.desc(), Appointment.id)
    rows, total = page.run(db, query)
    return paged([views.appointment_out(a) for (a,) in rows], total, page)


@appointments.post("", status_code=201)
def create_appointment(body: AppointmentIn, db: DB, user: DoctorUser, request: Request):
    patient = authorize_patient(db, user, body.patient_id, "create_appointment", request)
    if body.starts_at.tzinfo is None:
        raise AppError(422, "invalid_date", "Include a time zone with the appointment time.")
    if body.starts_at <= now():
        raise AppError(422, "invalid_date", "Choose a time in the future.")
    ends = body.starts_at + timedelta(minutes=body.minutes)
    clash = db.scalar(
        select(Appointment.id)
        .where(
            Appointment.clinician_id == user.id,
            Appointment.status == AppointmentStatus.SCHEDULED,
            Appointment.starts_at < ends,
            Appointment.starts_at + func.make_interval(0, 0, 0, 0, 0, Appointment.minutes) > body.starts_at,
        )
        .limit(1)
    )
    if clash:
        raise conflict("You already have an appointment at that time.")
    appointment = Appointment(clinician_id=user.id, **body.model_dump())
    db.add(appointment)
    db.flush()
    notify.send(
        db,
        [patient.user_id],
        "New appointment",
        f"{user.full_name} scheduled an appointment with you.",
        "/appointments",
    )
    audit.record(db, user, "create", "appointment", appointment.id, patient.id, request=request)
    db.commit()
    return views.appointment_out(appointment)


@appointments.patch("/{appointment_id}")
def update_appointment(appointment_id: UUID, body: AppointmentPatch, db: DB, user: DoctorUser, request: Request):
    appointment = db.scalar(
        select(Appointment).where(
            Appointment.id == appointment_id, Appointment.patient_id.in_(visible_patient_ids(db, user))
        )
    )
    if not appointment:
        raise not_found("Appointment")
    if appointment.status is not AppointmentStatus.SCHEDULED:
        raise conflict("Only scheduled appointments can be changed.")
    appointment.status = body.status
    if body.status is AppointmentStatus.CANCELLED:
        notify.send(
            db,
            [appointment.patient.user_id],
            "Appointment cancelled",
            "An appointment was cancelled. Contact your care team if you have questions.",
            "/appointments",
        )
    audit.record(
        db,
        user,
        f"appointment_{body.status.value}",
        "appointment",
        appointment.id,
        appointment.patient_id,
        request=request,
    )
    db.commit()
    return views.appointment_out(appointment)


# ---------- messages ----------
def message_out(m: Message, staff: bool) -> dict:
    data = {
        "id": m.id,
        "body": m.body,
        "created_at": m.created_at,
        "sender": views.person(m.sender),
        "read_at": m.read_at,
    }
    if staff and m.sender.role is Role.PATIENT:
        data["analysis"] = {
            "category": m.category,
            "concern": m.concern,
            "summary": m.summary,
            "urgent": m.urgent,
            "analyzed_by": m.analyzed_by,
        }
    return data


@messages.get("/threads")
def threads(db: DB, user: ClinicalUser, page: Paging):
    newest = (
        select(Message.patient_id, func.max(Message.created_at).label("at"))
        .where(Message.patient_id.in_(visible_patient_ids(db, user)))
        .group_by(Message.patient_id)
        .subquery()
    )
    query = (
        select(Message, Patient)
        .join(newest, (newest.c.patient_id == Message.patient_id) & (newest.c.at == Message.created_at))
        .join(Patient, Patient.id == Message.patient_id)
        .options(joinedload(Patient.user))
        .order_by(Message.created_at.desc(), Message.id)
    )
    rows, total = page.run(db, query)
    unread = dict(
        db.execute(
            select(Message.patient_id, func.count())
            .join(User, User.id == Message.sender_id)
            .where(
                Message.patient_id.in_([p.id for _, p in rows]), Message.read_at.is_(None), User.role == Role.PATIENT
            )
            .group_by(Message.patient_id)
        )
        .tuples()
        .all()
    )
    return paged(
        [
            {
                "patient": {"id": p.id, "full_name": p.user.full_name, "record_number": p.record_number},
                "last_message": m.body[:140],
                "at": m.created_at,
                "urgent": m.urgent,
                "unread": unread.get(p.id, 0),
            }
            for m, p in rows
        ],
        total,
        page,
    )


@messages.get("")
def conversation(patient_id: UUID, db: DB, user: RecordUser, page: Paging, request: Request):
    authorize_patient(db, user, patient_id, "view_messages", request)
    rows, total = page.run(
        db,
        select(Message)
        .options(joinedload(Message.sender))
        .where(Message.patient_id == patient_id)
        .order_by(Message.created_at.desc(), Message.id),
    )
    result = paged([message_out(m, user.role is not Role.PATIENT) for (m,) in rows][::-1], total, page)
    patient_user = select(Patient.user_id).where(Patient.id == patient_id).scalar_subquery()
    incoming = Message.sender_id != user.id if user.role is Role.PATIENT else Message.sender_id == patient_user
    db.execute(
        update(Message)
        .where(Message.patient_id == patient_id, Message.read_at.is_(None), incoming)
        .values(read_at=now())
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return result


@messages.post("", status_code=201)
def send_message(body: MessageIn, db: DB, user: RecordUser, request: Request):
    patient = authorize_patient(db, user, body.patient_id, "send_message", request)
    team = notify.team(db, patient.id)
    if user.role is Role.PATIENT and not team:
        raise AppError(409, "no_care_team", "You do not have a care team yet. Contact your hospital directly.")
    message = Message(patient_id=patient.id, sender_id=user.id, body=body.body, created_at=now())
    guidance = None
    if user.role is Role.PATIENT:
        # Fixed rules run first and decide urgency. The AI only sorts and shortens.
        concerns = rules.urgent_concerns(body.body)
        message.urgent = bool(concerns)
        ai.analyze_message(db, message, patient)
        db.add(message)
        db.flush()
        if concerns:
            guidance = urgent_guidance(concerns)
            monitoring.raise_alert(
                db,
                patient,
                AlertSource.MESSAGE,
                Severity.URGENT,
                "Urgent message",
                [{"code": "urgent_message", "severity": "urgent", "text": f"Message mentions {', '.join(concerns)}."}],
                message_id=message.id,
            )
        else:
            notify.send(
                db, team, "New patient message", f"{user.full_name} sent a message.", f"/messages?patient={patient.id}"
            )
    else:
        db.add(message)
        db.flush()
        notify.send(db, [patient.user_id], "New message", f"{user.full_name} sent you a message.", "/messages")
    audit.record(db, user, "create", "message", message.id, patient.id, request=request)
    db.commit()
    db.refresh(message)
    return message_out(message, user.role is not Role.PATIENT) | {"urgent_guidance": guidance}


# ---------- notifications ----------
@notifications.get("")
def list_notifications(db: DB, user: CurrentUser, page: Paging, unread_only: bool = Query(False)):
    query = (
        select(Notification)
        .where(Notification.user_id == user.id)
        .order_by(Notification.created_at.desc(), Notification.id)
    )
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    rows, total = page.run(db, query)
    unread = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user.id, Notification.read_at.is_(None))
    )
    return paged(
        [
            {
                "id": n.id,
                "title": n.title,
                "body": n.body,
                "link": n.link,
                "severity": n.severity,
                "created_at": n.created_at,
                "read_at": n.read_at,
            }
            for (n,) in rows
        ],
        total,
        page,
    ) | {"unread": unread}


@notifications.post("/read", status_code=204)
def mark_read(db: DB, user: CurrentUser, notification_id: UUID | None = None):
    query = update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
    if notification_id:
        query = query.where(Notification.id == notification_id)
    db.execute(query.values(read_at=now()).execution_options(synchronize_session=False))
    db.commit()
