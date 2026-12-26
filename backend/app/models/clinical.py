"""Admissions, discharge, care plans, monitoring and follow-up."""

import uuid
from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, Text, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, Record, choice
from app.models.enums import (
    Adherence,
    AlertSource,
    AlertStatus,
    AppointmentKind,
    AppointmentStatus,
    Condition,
    ContactMethod,
    ContactOutcome,
    EpisodeStatus,
    MessageCategory,
    Metric,
    NoteKind,
    Severity,
    SymptomCode,
    TaskStatus,
)
from app.models.identity import Department, Patient, User


def patient_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("patients.id"), index=True)


def user_fk() -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("users.id"), index=True)


def number() -> Mapped[float | None]:
    return mapped_column(Numeric(6, 2, asdecimal=False))


class Admission(Record, Base):
    __tablename__ = "hospital_admissions"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    hospital_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospitals.id"), index=True)
    department_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("departments.id"), index=True)
    admitted_on: Mapped[date]
    discharged_on: Mapped[date | None]
    reason: Mapped[str] = mapped_column(Text)
    department: Mapped[Department | None] = relationship()
    __table_args__ = (CheckConstraint("discharged_on IS NULL OR discharged_on >= admitted_on", name="dates_in_order"),)


class DischargeRecord(Record, Base):
    __tablename__ = "discharge_records"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    admission_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hospital_admissions.id"), unique=True)
    doctor_id: Mapped[uuid.UUID] = user_fk()
    nurse_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"), index=True)
    diagnosis: Mapped[str] = mapped_column(Text)
    instructions: Mapped[str] = mapped_column(Text)
    medication_instructions: Mapped[str | None] = mapped_column(Text)
    recommendations: Mapped[str | None] = mapped_column(Text)
    monitoring_requirements: Mapped[str | None] = mapped_column(Text)
    follow_up_on: Mapped[date | None]
    admission: Mapped[Admission] = relationship()
    doctor: Mapped[User] = relationship(foreign_keys=[doctor_id])
    nurse: Mapped[User | None] = relationship(foreign_keys=[nurse_id])


class Episode(Record, Base):
    __tablename__ = "monitoring_episodes"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    discharge_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("discharge_records.id"), unique=True)
    status: Mapped[EpisodeStatus] = mapped_column(choice(EpisodeStatus), default=EpisodeStatus.ACTIVE)
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    closed_at: Mapped[datetime | None]
    closed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    outcome: Mapped[str | None] = mapped_column(Text)
    patient: Mapped[Patient] = relationship()
    __table_args__ = (
        CheckConstraint("ends_on >= starts_on", name="dates_in_order"),
        Index("uq_episode_active", "patient_id", unique=True, postgresql_where=text("status = 'active'")),
    )


class CarePlan(Record, Base):
    """A new version is a new row, so earlier plans stay readable."""

    __tablename__ = "care_plans"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitoring_episodes.id"), index=True)
    version: Mapped[int] = mapped_column(default=1)
    title: Mapped[str] = mapped_column(String(160))
    goals: Mapped[list[str]] = mapped_column(JSONB, default=list)
    instructions: Mapped[str] = mapped_column(Text)
    change_reason: Mapped[str | None] = mapped_column(Text)
    author_id: Mapped[uuid.UUID] = user_fk()
    author: Mapped[User] = relationship()
    rules: Mapped[list["MonitoringRule"]] = relationship(order_by="MonitoringRule.created_at")
    __table_args__ = (UniqueConstraint("episode_id", "version"),)


class MonitoringRule(Record, Base):
    __tablename__ = "monitoring_rules"
    care_plan_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("care_plans.id"), index=True)
    metric: Mapped[Metric] = mapped_column(choice(Metric))
    required: Mapped[bool] = mapped_column(default=True)
    low: Mapped[float | None] = number()
    high: Mapped[float | None] = number()
    critical_low: Mapped[float | None] = number()
    critical_high: Mapped[float | None] = number()
    trend_change: Mapped[float | None] = number()
    __table_args__ = (UniqueConstraint("care_plan_id", "metric"),)


class Medication(Record, Base):
    __tablename__ = "medications"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitoring_episodes.id"), index=True)
    prescriber_id: Mapped[uuid.UUID] = user_fk()
    name: Mapped[str] = mapped_column(String(160))
    dosage: Mapped[str] = mapped_column(String(80))
    times: Mapped[list[str]] = mapped_column(JSONB, default=list)
    instructions: Mapped[str | None] = mapped_column(Text)
    starts_on: Mapped[date]
    ends_on: Mapped[date | None]
    stopped_at: Mapped[datetime | None]
    stop_reason: Mapped[str | None] = mapped_column(Text)


class CheckIn(Record, Base):
    __tablename__ = "check_ins"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    episode_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("monitoring_episodes.id"), index=True)
    submitted_at: Mapped[datetime] = mapped_column(index=True)
    condition: Mapped[Condition] = mapped_column(choice(Condition))
    pain_level: Mapped[int | None]
    adherence: Mapped[Adherence] = mapped_column(choice(Adherence))
    comments: Mapped[str | None] = mapped_column(Text)
    contact_requested: Mapped[bool] = mapped_column(default=False)
    findings: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    vitals: Mapped[list["VitalSign"]] = relationship(order_by="VitalSign.metric")
    symptoms: Mapped[list["Symptom"]] = relationship()
    corrections: Mapped[list["CheckInCorrection"]] = relationship(order_by="CheckInCorrection.created_at")
    __table_args__ = (
        CheckConstraint("pain_level BETWEEN 0 AND 10", name="pain_range"),
        Index("ix_check_ins_patient_time", "patient_id", "submitted_at"),
    )


class VitalSign(Record, Base):
    __tablename__ = "vital_signs"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    check_in_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("check_ins.id"), index=True)
    metric: Mapped[Metric] = mapped_column(choice(Metric))
    value: Mapped[float] = mapped_column(Numeric(6, 2, asdecimal=False))
    recorded_at: Mapped[datetime]
    __table_args__ = (
        UniqueConstraint("check_in_id", "metric"),
        Index("ix_vitals_series", "patient_id", "metric", "recorded_at"),
    )


class Symptom(Record, Base):
    __tablename__ = "symptoms"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    check_in_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("check_ins.id"), index=True)
    code: Mapped[SymptomCode] = mapped_column(choice(SymptomCode))
    note: Mapped[str | None] = mapped_column(String(300))
    __table_args__ = (UniqueConstraint("check_in_id", "code"),)


class CheckInCorrection(Record, Base):
    __tablename__ = "check_in_corrections"
    check_in_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("check_ins.id"), index=True)
    corrected_by: Mapped[uuid.UUID] = user_fk()
    field: Mapped[str] = mapped_column(String(40))
    old_value: Mapped[str | None] = mapped_column(String(60))
    new_value: Mapped[str] = mapped_column(String(60))
    reason: Mapped[str] = mapped_column(String(400))


class AISummary(Record, Base):
    __tablename__ = "ai_summaries"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    check_in_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("check_ins.id"), index=True)
    content: Mapped[str] = mapped_column(Text)
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(80))
    note: Mapped[str | None] = mapped_column(String(200))
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    reviewed_at: Mapped[datetime | None]


class Message(Record, Base):
    __tablename__ = "messages"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    sender_id: Mapped[uuid.UUID] = user_fk()
    body: Mapped[str] = mapped_column(Text)
    read_at: Mapped[datetime | None]
    category: Mapped[MessageCategory | None] = mapped_column(choice(MessageCategory))
    concern: Mapped[str | None] = mapped_column(String(200))
    summary: Mapped[str | None] = mapped_column(Text)
    urgent: Mapped[bool] = mapped_column(default=False)
    analyzed_by: Mapped[str | None] = mapped_column(String(80))
    sender: Mapped[User] = relationship()


class Alert(Record, Base):
    __tablename__ = "alerts"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    check_in_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("check_ins.id"), index=True)
    message_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("messages.id"), index=True)
    source: Mapped[AlertSource] = mapped_column(choice(AlertSource))
    severity: Mapped[Severity] = mapped_column(choice(Severity))
    status: Mapped[AlertStatus] = mapped_column(choice(AlertStatus), default=AlertStatus.OPEN)
    title: Mapped[str] = mapped_column(String(200))
    findings: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    acknowledged_at: Mapped[datetime | None]
    escalated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    escalated_at: Mapped[datetime | None]
    escalation_note: Mapped[str | None] = mapped_column(Text)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    resolved_at: Mapped[datetime | None]
    resolution_note: Mapped[str | None] = mapped_column(Text)
    patient: Mapped[Patient] = relationship()
    __table_args__ = (Index("ix_alerts_queue", "patient_id", "status", "severity"),)


class FollowUpTask(Record, Base):
    __tablename__ = "follow_up_tasks"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    alert_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("alerts.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    details: Mapped[str | None] = mapped_column(Text)
    assignee_id: Mapped[uuid.UUID] = user_fk()
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    due_on: Mapped[date]
    status: Mapped[TaskStatus] = mapped_column(choice(TaskStatus), default=TaskStatus.PENDING)
    completed_at: Mapped[datetime | None]
    assignee: Mapped[User] = relationship(foreign_keys=[assignee_id])
    patient: Mapped[Patient] = relationship()


class ContactAttempt(Record, Base):
    __tablename__ = "contact_attempts"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    alert_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("alerts.id"), index=True)
    staff_id: Mapped[uuid.UUID] = user_fk()
    method: Mapped[ContactMethod] = mapped_column(choice(ContactMethod))
    outcome: Mapped[ContactOutcome] = mapped_column(choice(ContactOutcome))
    notes: Mapped[str | None] = mapped_column(Text)
    staff: Mapped[User] = relationship()


class ClinicalNote(Record, Base):
    __tablename__ = "clinical_notes"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    author_id: Mapped[uuid.UUID] = user_fk()
    kind: Mapped[NoteKind] = mapped_column(choice(NoteKind))
    content: Mapped[str] = mapped_column(Text)
    author: Mapped[User] = relationship()


class Appointment(Record, Base):
    __tablename__ = "appointments"
    patient_id: Mapped[uuid.UUID] = patient_fk()
    clinician_id: Mapped[uuid.UUID] = user_fk()
    starts_at: Mapped[datetime] = mapped_column(index=True)
    minutes: Mapped[int] = mapped_column(default=30)
    kind: Mapped[AppointmentKind] = mapped_column(choice(AppointmentKind))
    location: Mapped[str | None] = mapped_column(String(200))
    reason: Mapped[str] = mapped_column(String(300))
    status: Mapped[AppointmentStatus] = mapped_column(choice(AppointmentStatus), default=AppointmentStatus.SCHEDULED)
    clinician: Mapped[User] = relationship()
    patient: Mapped[Patient] = relationship()
