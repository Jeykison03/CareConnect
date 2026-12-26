"""Read models shared by the patient record and the dashboards."""

from collections import defaultdict
from datetime import timedelta
from uuid import UUID

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session, joinedload

from app.core.clock import now, today
from app.models import (
    Alert,
    AlertStatus,
    Appointment,
    AppointmentStatus,
    CheckIn,
    Episode,
    EpisodeStatus,
    Patient,
    Role,
    Severity,
    User,
)
from app.services import notify

UNRESOLVED = Alert.status != AlertStatus.RESOLVED
SEVERITY_ORDER = case((Alert.severity == Severity.URGENT, 3), (Alert.severity == Severity.WARNING, 2), else_=1)
RANKS = {3: "urgent", 2: "warning", 1: "info"}


def header(patient: Patient) -> dict:
    return {
        "id": patient.id,
        "full_name": patient.user.full_name,
        "record_number": patient.record_number,
        "date_of_birth": patient.date_of_birth,
        "sex": patient.sex,
        "phone": patient.phone,
        "emergency_contact_name": patient.emergency_contact_name,
        "emergency_contact_phone": patient.emergency_contact_phone,
        "is_synthetic": patient.is_synthetic,
        "hospital": {"id": patient.hospital.id, "name": patient.hospital.name} if patient.hospital else None,
    }


def person(user: User | None) -> dict | None:
    return {"id": user.id, "full_name": user.full_name, "role": user.role} if user else None


def team(db: Session, patient_id: UUID) -> list[dict]:
    members = notify.team(db, patient_id, Role.DOCTOR, Role.NURSE)
    return [
        person(m) | {"specialty": m.doctor.specialty if m.doctor else None}
        for m in sorted(members, key=lambda m: (m.role, m.full_name))
    ]


def episode_out(episode: Episode | None) -> dict | None:
    if not episode:
        return None
    total = (episode.ends_on - episode.starts_on).days + 1
    return {
        "id": episode.id,
        "status": episode.status,
        "starts_on": episode.starts_on,
        "ends_on": episode.ends_on,
        "day": max(1, min((today() - episode.starts_on).days + 1, total)),
        "total_days": total,
        "outcome": episode.outcome,
        "closed_at": episode.closed_at,
        "overdue_for_review": episode.status is EpisodeStatus.ACTIVE and today() > episode.ends_on,
    }


def latest_episode(db: Session, patient_id: UUID) -> Episode | None:
    return db.scalar(
        select(Episode).where(Episode.patient_id == patient_id).order_by(Episode.created_at.desc()).limit(1)
    )


def open_alerts() -> Select:
    """Per patient: how many alerts are unresolved and how serious the worst one is."""
    return (
        select(Alert.patient_id, func.count().label("n"), func.max(SEVERITY_ORDER).label("rank"))
        .where(UNRESOLVED)
        .group_by(Alert.patient_id)
    )


def patient_rows(db: Session, patients: list[Patient]) -> list[dict]:
    """Table rows for clinicians, loaded with a fixed number of queries."""
    ids = [p.id for p in patients]
    episodes: dict[UUID, Episode] = {}
    for episode in db.scalars(select(Episode).where(Episode.patient_id.in_(ids)).order_by(Episode.created_at)):
        episodes[episode.patient_id] = episode
    alerts = {pid: (n, rank) for pid, n, rank in db.execute(open_alerts().where(Alert.patient_id.in_(ids)))}
    recent: dict[UUID, list[CheckIn]] = defaultdict(list)
    for check_in in db.scalars(
        select(CheckIn)
        .where(CheckIn.patient_id.in_(ids), CheckIn.submitted_at > now() - timedelta(days=60))
        .order_by(CheckIn.submitted_at)
    ):
        recent[check_in.patient_id].append(check_in)
    rows = []
    for patient in patients:
        count, rank = alerts.get(patient.id, (0, None))
        history = recent[patient.id]
        rows.append(
            {
                "id": patient.id,
                "full_name": patient.user.full_name,
                "record_number": patient.record_number,
                "date_of_birth": patient.date_of_birth,
                "sex": patient.sex,
                "episode": episode_out(episodes.get(patient.id)),
                "open_alerts": count,
                "severity": RANKS.get(rank),
                "last_check_in_at": history[-1].submitted_at if history else None,
                "condition": history[-1].condition if history else None,
                "pain_history": [c.pain_level for c in history if c.pain_level is not None][-10:],
            }
        )
    return rows


def check_in_out(check_in: CheckIn, staff: bool = True) -> dict:
    data = {
        "id": check_in.id,
        "patient_id": check_in.patient_id,
        "submitted_at": check_in.submitted_at,
        "condition": check_in.condition,
        "pain_level": check_in.pain_level,
        "adherence": check_in.adherence,
        "comments": check_in.comments,
        "contact_requested": check_in.contact_requested,
        "vitals": {v.metric.value: v.value for v in check_in.vitals},
        "symptoms": [{"code": s.code, "note": s.note} for s in check_in.symptoms],
        "corrections": [
            {
                "field": c.field,
                "old_value": c.old_value,
                "new_value": c.new_value,
                "reason": c.reason,
                "created_at": c.created_at,
            }
            for c in check_in.corrections
        ],
    }
    return data | {"findings": check_in.findings} if staff else data


def alert_query() -> Select:
    return select(Alert).options(joinedload(Alert.patient).joinedload(Patient.user))


def alert_rows(db: Session, alerts: list[Alert]) -> list[dict]:
    ids = {i for a in alerts for i in (a.acknowledged_by, a.escalated_by, a.resolved_by) if i}
    names = dict(db.execute(select(User.id, User.full_name).where(User.id.in_(ids))).tuples().all())
    return [
        {
            "id": a.id,
            "patient": {
                "id": a.patient_id,
                "full_name": a.patient.user.full_name,
                "record_number": a.patient.record_number,
            },
            "source": a.source,
            "severity": a.severity,
            "status": a.status,
            "title": a.title,
            "findings": a.findings,
            "created_at": a.created_at,
            "check_in_id": a.check_in_id,
            "acknowledged_by": names.get(a.acknowledged_by),
            "acknowledged_at": a.acknowledged_at,
            "escalated_by": names.get(a.escalated_by),
            "escalated_at": a.escalated_at,
            "escalation_note": a.escalation_note,
            "resolved_by": names.get(a.resolved_by),
            "resolved_at": a.resolved_at,
            "resolution_note": a.resolution_note,
        }
        for a in alerts
    ]


def appointment_out(a: Appointment) -> dict:
    return {
        "id": a.id,
        "patient": {"id": a.patient_id, "full_name": a.patient.user.full_name},
        "clinician": person(a.clinician),
        "starts_at": a.starts_at,
        "minutes": a.minutes,
        "kind": a.kind,
        "location": a.location,
        "reason": a.reason,
        "status": a.status,
    }


def upcoming(db: Session, *where, limit: int = 5) -> list[dict]:
    return [
        appointment_out(a)
        for a in db.scalars(
            select(Appointment)
            .options(joinedload(Appointment.patient).joinedload(Patient.user), joinedload(Appointment.clinician))
            .where(Appointment.starts_at >= now(), Appointment.status == AppointmentStatus.SCHEDULED, *where)
            .order_by(Appointment.starts_at)
            .limit(limit)
        )
    ]
