"""Turns submitted data into findings, alerts and notifications."""

import logging
from collections import defaultdict
from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.clock import local_date, now, start_of_day, today
from app.core.database import SessionLocal
from app.models import (
    Alert,
    AlertSource,
    AlertStatus,
    CarePlan,
    CheckIn,
    Episode,
    EpisodeStatus,
    Metric,
    Patient,
    Role,
    Severity,
)
from app.services import ai, notify, rules, settings_store
from app.services.readings import patient_readings

log = logging.getLogger("careconnect.monitoring")


def active_episode(db: Session, patient_id: UUID) -> Episode | None:
    return db.scalar(select(Episode).where(Episode.patient_id == patient_id, Episode.status == EpisodeStatus.ACTIVE))


def current_plan(db: Session, episode_id: UUID) -> CarePlan | None:
    return db.scalar(
        select(CarePlan).where(CarePlan.episode_id == episode_id).order_by(CarePlan.version.desc()).limit(1)
    )


def raise_alert(
    db: Session,
    patient: Patient,
    source: AlertSource,
    severity: Severity,
    title: str,
    findings: list[dict],
    check_in_id: UUID | None = None,
    message_id: UUID | None = None,
) -> Alert:
    """One alert per event, carrying every reason, instead of one alert per reason."""
    alert = Alert(
        patient_id=patient.id,
        source=source,
        severity=severity,
        title=title,
        findings=findings,
        check_in_id=check_in_id,
        message_id=message_id,
        created_at=now(),
    )
    db.add(alert)
    db.flush()
    nurses = notify.team(db, patient.id, Role.NURSE)
    # Nurses look first. Doctors are told directly only when it is urgent or nobody else is assigned.
    recipients = nurses if nurses and severity is not Severity.URGENT else notify.team(db, patient.id)
    notify.send(
        db,
        recipients,
        title,
        f"{patient.user.full_name} needs a review.",
        f"/patients/{patient.id}?tab=alerts",
        severity.value,
    )
    return alert


def analyze_check_in(db: Session, check_in: CheckIn, patient: Patient) -> list[rules.Finding]:
    plan = current_plan(db, check_in.episode_id)
    history: dict[Metric, list[float]] = defaultdict(list)
    for metric, _, value in patient_readings(db, patient.id, before=check_in.submitted_at):
        history[metric].append(value)
    values = {v.metric: float(v.value) for v in check_in.vitals}
    if check_in.pain_level is not None:
        values[Metric.PAIN] = float(check_in.pain_level)
    findings = rules.evaluate(
        rules=[
            rules.Rule(r.metric, r.required, r.low, r.high, r.critical_low, r.critical_high, r.trend_change)
            for r in (plan.rules if plan else [])
        ],
        values=values,
        history=history,
        symptoms=[s.code.value for s in check_in.symptoms],
        condition=check_in.condition,
        adherence=check_in.adherence,
        contact_requested=check_in.contact_requested,
        symptom_severity=settings_store.get_all(db)["symptom_severity"],
    )
    # Comments are free text, so they get the same fixed urgent-phrase check as messages.
    if concerns := rules.urgent_concerns(check_in.comments or ""):
        findings.insert(0, rules.Finding("urgent_comment", Severity.URGENT, f"Comment mentions {', '.join(concerns)}."))
    check_in.findings = [f.as_dict() for f in findings]
    severity = rules.overall(findings)
    if severity in (Severity.WARNING, Severity.URGENT):
        reasons = [f for f in findings if f.severity is not Severity.INFO]
        title = "Urgent check-in" if severity is Severity.URGENT else "Check-in needs review"
        existing = db.scalar(
            select(Alert).where(Alert.check_in_id == check_in.id, Alert.status != AlertStatus.RESOLVED)
        )
        if existing:  # a correction changed the picture: keep the alert, refresh its reasons
            if rules.RANK[severity] > rules.RANK[existing.severity]:
                existing.severity, existing.title = severity, title
                notify.send(
                    db,
                    notify.team(db, patient.id),
                    title,
                    f"{patient.user.full_name} corrected a check-in.",
                    f"/patients/{patient.id}?tab=alerts",
                    severity.value,
                )
            existing.findings = [f.as_dict() for f in reasons]
        else:
            raise_alert(
                db,
                patient,
                AlertSource.CHECK_IN,
                severity,
                title,
                [f.as_dict() for f in reasons],
                check_in_id=check_in.id,
            )
    return findings


def summarize_in_background(patient_id: UUID, check_in_id: UUID) -> None:
    """Runs after the response is sent. A failure here never affects the check-in or its alerts."""
    try:
        with SessionLocal() as db:
            ai.create_summary(db, patient_id, check_in_id)
            db.commit()
    except Exception as error:
        log.error("Background summary failed: %s", type(error).__name__)


def scan_missed_check_ins(db: Session) -> int:
    """Raise one alert per gap for patients who have stopped checking in."""
    # Only one server process does this at a time.
    if not db.scalar(text("SELECT pg_try_advisory_xact_lock(724301)")):
        return 0
    limit = settings_store.get_all(db)["missed_check_in_days"]
    last = (
        select(CheckIn.episode_id, func.max(CheckIn.submitted_at).label("at")).group_by(CheckIn.episode_id).subquery()
    )
    rows = db.execute(
        select(Episode, last.c.at)
        .outerjoin(last, last.c.episode_id == Episode.id)
        .where(Episode.status == EpisodeStatus.ACTIVE, Episode.starts_on <= today())
    ).all()
    raised = 0
    for episode, last_at in rows:
        since = local_date(last_at) if last_at else episode.starts_on - timedelta(days=1)
        days = (today() - since).days - 1  # full days without a check-in, not counting today
        if days < limit or today() > episode.ends_on:
            continue
        already = db.scalar(
            select(Alert.id)
            .where(
                Alert.patient_id == episode.patient_id,
                Alert.source == AlertSource.MISSED_CHECK_IN,
                Alert.created_at >= start_of_day(since + timedelta(days=1)),
            )
            .limit(1)
        )
        if already:
            continue
        raise_alert(
            db,
            episode.patient,
            AlertSource.MISSED_CHECK_IN,
            Severity.WARNING,
            "Missed check-ins",
            [{"code": "missed_check_in", "severity": "warning", "text": f"No check-in received for {days} days."}],
        )
        notify.send(
            db,
            [episode.patient.user_id],
            "We have not heard from you",
            "Please complete a check-in so your care team can follow your recovery.",
            "/check-in",
        )
        raised += 1
    db.commit()
    return raised
